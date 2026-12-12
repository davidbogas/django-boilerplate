"""
Serves /mcp beside Django in the same ASGI app (config/asgi.py; Daphne, in development
and in production's ws_prod, where nginx sends /mcp):

    application = with_mcp(django_asgi_app)

- Off in the site configuration: 503 for everyone.
- The SDK's app needs its lifespan started (its task group), which Daphne never does:
  LifespanStarter runs it once, on the first request, for the life of the process.
"""
import asyncio
import json

from asgiref.sync import sync_to_async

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
        if not await sync_to_async(mcp_enabled)():
            return await disabled(send)
        if self.mcp_app is None:
            from .server import app

            self.mcp_app = LifespanStarter(app())
        await self.mcp_app(scope, receive, send)


def mcp_enabled():
    from siteconfig.models import SiteConfiguration

    return SiteConfiguration.get_solo().mcp_enabled


async def disabled(send):
    body = json.dumps({'error': 'mcp_disabled', 'error_description': 'The MCP server is turned off.'}).encode()
    await send({'type': 'http.response.start', 'status': 503,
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
        await self.started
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
