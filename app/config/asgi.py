import os
from django.apps import apps
from django.core.asgi import get_asgi_application
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.security.websocket import AllowedHostsOriginValidator

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

# Initialize Django first, then import routing
django_asgi_app = get_asgi_application()
from . import routing
from ws.middleware import websocket_auth  # The session's user, or the impersonated one

http_app = django_asgi_app
if apps.is_installed('mcp_server'):
    from mcp_server.asgi import with_mcp

    http_app = with_mcp(django_asgi_app)  # /mcp: the MCP server ("MCP" in CLAUDE.md); the rest: Django

websocket_app = AllowedHostsOriginValidator(websocket_auth(URLRouter(routing.websocket_urlpatterns)))

# Development: every request (runserver is Daphne's). Production (ws_prod): nginx sends
# it the WebSockets and /mcp only; Gunicorn serves the rest of HTTP
application = ProtocolTypeRouter({'http': http_app, 'websocket': websocket_app})
