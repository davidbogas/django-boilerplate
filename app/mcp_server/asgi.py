"""
Serves /mcp beside Django in the same ASGI app (config/asgi.py; Daphne, in development
and in production's ws_prod, where nginx sends /mcp):

    application = with_mcp(django_asgi_app)

- Off in the site configuration: 503 for everyone.
- The Host must be one Django accepts (ALLOWED_HOSTS, wildcards included; 400 like
  Django) and a browser's Origin the site's own (SITE_URL, CSRF_TRUSTED_ORIGINS; 403):
  DNS rebinding protection.
- The SDK's app needs its lifespan started (its task group), which Daphne never does:
  LifespanStarter runs it once, on the first request, for the life of the process.
"""
import asyncio
import json


PATHS = ('/mcp', '/mcp/')


def with_mcp(django_app):
    return McpRouter(django_app)


class McpRouter:
    def __init__(self, django_app):
        self.django_app = django_app
        self.mcp_app = None

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope['path'] not in PATHS:
            return await self.django_app(scope, receive, send)
        from .registry import in_django

        if not await in_django(mcp_enabled)():
            return await refuse(send, 503, 'mcp_disabled', 'The MCP server is turned off.')
        headers = {name.decode('latin-1').lower(): value.decode('latin-1') for name, value in scope.get('headers', [])}
        if not allowed_host(headers.get('host', '')):
            return await refuse(send, 400, 'invalid_host', 'Invalid Host header.')
        if 'origin' in headers and not allowed_origin(headers['origin']):
            return await refuse(send, 403, 'invalid_origin', 'Invalid Origin header.')
        if self.mcp_app is None:
            from .server import app

            self.mcp_app = LifespanStarter(app())
        await self.mcp_app(scope, receive, send)


def mcp_enabled():
    from siteconfig.models import SiteConfiguration

    return SiteConfiguration.get_solo().mcp_enabled


def allowed_host(host):
    """Django's own check of the Host header (ALLOWED_HOSTS, with the test server's in tests)."""
    from django.conf import settings
    from django.http.request import split_domain_port, validate_host

    domain, _port = split_domain_port(host)
    allowed = list(settings.ALLOWED_HOSTS)
    if settings.DEBUG and not allowed:
        allowed = ['.localhost', '127.0.0.1', '[::1]']  # As Django in DEBUG
    return bool(domain) and validate_host(domain, allowed)


def allowed_origin(origin):
    """A browser's request comes from the site itself."""
    from django.conf import settings

    return origin.rstrip('/') in {settings.SITE_URL.rstrip('/'), *(o.rstrip('/') for o in settings.CSRF_TRUSTED_ORIGINS)}


async def refuse(send, status, error, description):
    body = json.dumps({'error': error, 'error_description': description}).encode()
    await send({'type': 'http.response.start', 'status': status,
                'headers': [(b'content-type', b'application/json'), (b'content-length', str(len(body)).encode())]})
    await send({'type': 'http.response.body', 'body': body})


class LifespanStarter:
    """Runs the wrapped app's ASGI lifespan startup once, on the first request (for servers without lifespan)."""

    def __init__(self, app):
        self.app = app
        self.started = None

    async def __call__(self, scope, receive, send):
        if self.started is None:
            self.started = asyncio.ensure_future(self.start())
        try:
            await self.started
        except Exception:
            self.started = None  # The next request tries again
            raise
        await self.app(scope, receive, send)

    async def start(self):
        loop = asyncio.get_running_loop()
        ready = loop.create_future()
        messages = asyncio.Queue()
        await messages.put({'type': 'lifespan.startup'})

        async def send(message):
            if message['type'] == 'lifespan.startup.complete':
                ready.set_result(None)
            elif message['type'] == 'lifespan.startup.failed':
                ready.set_exception(RuntimeError(message.get('message') or 'MCP server startup failed'))

        # Never told to shut down: it lives as long as the process (kept on self, not collected)
        self.task = loop.create_task(self.app({'type': 'lifespan', 'asgi': {'version': '3.0'}, 'state': {}}, messages.get, send))
        await ready
