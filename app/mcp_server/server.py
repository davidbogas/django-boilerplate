"""
The MCP server (official SDK, Streamable HTTP at /mcp, no sessions, JSON answers) built
from the registry (registry.py). asgi.py serves it; Django never sees /mcp.

- Tokens: the site's one kind (utils.tokens), for the MCP surface only: personal MCP
  tokens or those of programs connected with OAuth. TokenVerifier turns one into the
  SDK's AccessToken (subject: the user's id); the SDK answers 401 without a valid one,
  pointing to the protected resource metadata (views.protected_resource).
- Lists show only what the token's scopes and the user's permissions allow; calls are
  checked again (registry.check).
"""
import inspect
from datetime import timezone as dt_timezone
from functools import cache

from asgiref.sync import sync_to_async
from django.conf import settings
from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver.exceptions import ResourceError, ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations

from utils.tokens import find_token, get_surface, touch

from . import registry
from .scopes import READ, effective

INSTRUCTIONS = (
    'Tools of {site}, acting as the signed-in user with their permissions. '
    'Prefer the narrowest tool; lists are paginated (limit, offset).'
)


def surface():
    return get_surface('mcp')


class TokenVerifier:
    """The SDK's token check: a valid token of the site for the MCP surface, as an AccessToken."""

    async def verify_token(self, token):
        return await sync_to_async(self._verify, thread_sensitive=True)(token)

    def _verify(self, key):
        mcp = surface()
        token = find_token(key, mcp)
        if token is None:
            return None
        touch(token)
        expires = token.expires_at
        return AccessToken(
            token=key,
            client_id=token.client_id,
            scopes=sorted(effective(token.get_scopes())),
            expires_at=int(expires.astimezone(dt_timezone.utc).timestamp()) if expires else None,
            resource=mcp.resource,  # find_token() checked it is for this surface
            subject=str(token.user_id),
        )


class Server(MCPServer):
    """Lists filtered by what the token and its user may use."""

    async def _allowed(self, kind):
        access_token = get_access_token()

        def names():
            user = registry.get_user(access_token)
            return {c.name for c in registry.REGISTRY if c.kind == kind and registry.visible(c, access_token, user)}
        return await sync_to_async(names, thread_sensitive=True)()

    async def list_tools(self):
        allowed = await self._allowed('tool')
        return [item for item in await super().list_tools() if item.name in allowed]

    async def list_resources(self):
        allowed = await self._allowed('resource')
        return [item for item in await super().list_resources() if str(item.uri) in allowed]

    async def list_resource_templates(self):
        allowed = await self._allowed('resource')
        return [item for item in await super().list_resource_templates() if item.uri_template in allowed]

    async def list_prompts(self):
        allowed = await self._allowed('prompt')
        return [item for item in await super().list_prompts() if item.name in allowed]


def wrap(capability, error_class):
    """
    An async function with the capability's signature minus `user` (the SDK builds its
    schema from it) that runs it with registry.call() in Django's sync thread.
    """
    signature = inspect.signature(capability.func, eval_str=True)

    async def wrapper(**kwargs):
        try:
            return await sync_to_async(registry.call, thread_sensitive=True)(capability, get_access_token(), kwargs)
        except registry.McpError as error:
            raise error_class(str(error)) from error

    wrapper.__name__ = capability.func.__name__
    wrapper.__doc__ = capability.func.__doc__
    parameters = list(signature.parameters.values())[1:]
    wrapper.__signature__ = signature.replace(parameters=parameters)
    # pydantic reads the type hints, not only the signature
    wrapper.__annotations__ = {p.name: p.annotation for p in parameters if p.annotation is not inspect.Parameter.empty}
    if signature.return_annotation is not inspect.Signature.empty:
        wrapper.__annotations__['return'] = signature.return_annotation
    return wrapper


def transport_security():
    """The hosts Django accepts (DNS rebinding protection); browsers' Origin only from the site."""
    hosts = list(settings.ALLOWED_HOSTS)
    if '*' in hosts:
        return TransportSecuritySettings(enable_dns_rebinding_protection=False)
    allowed = [pattern for host in hosts for pattern in (host.lstrip('.'), f'{host.lstrip(".")}:*')]
    origins = {settings.SITE_URL.rstrip('/'), *settings.CSRF_TRUSTED_ORIGINS}
    return TransportSecuritySettings(allowed_hosts=allowed, allowed_origins=sorted(origins))


@cache
def build():
    """The SDK's server with everything registered (once per process, after the apps are ready)."""
    mcp = surface()
    server = Server(
        settings.SITE_NAME,
        instructions=INSTRUCTIONS.format(site=settings.SITE_NAME),
        token_verifier=TokenVerifier(),
        auth=AuthSettings(
            issuer_url=settings.SITE_URL.rstrip('/'),  # The OAuth provider (users/oidc.py)
            resource_server_url=mcp.resource,
            required_scopes=[READ],  # WRITE brings it along (TokenVerifier)
            validate_token_resource=True,
        ),
    )
    for capability in registry.REGISTRY:
        options = capability.options
        if capability.kind == 'tool':
            read_only = capability.access == 'read'
            annotations = ToolAnnotations(
                read_only_hint=read_only,
                destructive_hint=None if read_only else options['destructive'],
                open_world_hint=False,
            )
            server.tool(name=capability.name, title=options['title'], description=options['description'],
                        annotations=annotations)(wrap(capability, ToolError))
        elif capability.kind == 'resource':
            server.resource(capability.name, name=options['name'], title=options['title'],
                            description=options['description'], mime_type=options['mime_type'])(wrap(capability, ResourceError))
        else:
            server.prompt(name=capability.name, title=options['title'], description=options['description'])(
                wrap(capability, ToolError))
    return server


@cache
def app():
    """The ASGI (Starlette) app serving /mcp."""
    return build().streamable_http_app(json_response=True, stateless_http=True, transport_security=transport_security())
