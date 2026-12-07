import os
from decouple import config
from django.core.asgi import get_asgi_application
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.security.websocket import AllowedHostsOriginValidator

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

ON_PRODUCTION = config('ON_PRODUCTION', default=False, cast=bool)

# Initialize Django first, then import routing
django_asgi_app = get_asgi_application()
from . import routing
from ws.middleware import websocket_auth  # The session's user, or the impersonated one

# For development (handles HTTP + WebSocket)
if not ON_PRODUCTION:
    application = ProtocolTypeRouter({
        "http": django_asgi_app,
        "websocket": AllowedHostsOriginValidator(
            websocket_auth(URLRouter(routing.websocket_urlpatterns))
        ),
    })
else:
    application = AllowedHostsOriginValidator(
        websocket_auth(URLRouter(routing.websocket_urlpatterns))
    )
