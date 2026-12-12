from django.apps import apps
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from users import oidc

# The surfaces programs call with tokens ("Tokens and OAuth" in CLAUDE.md): each its
# own app, independent of the others, and optional
surfaces = []
if apps.is_installed('api'):
    from api.api import api

    surfaces += [
        path('api/v1/', api.urls),
        path('account/api-tokens/', include('api.urls')),
    ]
if apps.is_installed('mcp_server'):
    from mcp_server import views as mcp_views

    surfaces += [
        # The MCP server itself (/mcp) is served beside Django (mcp_server/asgi.py)
        path('account/mcp-tokens/', include('mcp_server.urls')),
        path('.well-known/oauth-protected-resource/mcp', mcp_views.protected_resource, name='mcp_protected_resource'),
    ]

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/', include('allauth.urls')),
    # OAuth 2.1 provider ("Tokens and OAuth" in CLAUDE.md): /identity/o/… and /.well-known/…
    path('identity/o/authorize', oidc.authorization, name='oauth_authorize'),  # Before allauth's: no impersonation
    path('identity/o/api/clients', oidc.client_registration, name='oauth_client_registration'),  # Closed with no surface
    path('identity/o/device', oidc.not_offered),  # No device flow
    path('identity/o/api/device/code', oidc.not_offered),
    path('.well-known/oauth-authorization-server', oidc.authorization_server_metadata, name='oauth_authorization_server'),
    path('', include('allauth.idp.urls')),
    *surfaces,
    path('', include('users.urls')),
    path('notifications/', include('notifications.urls')),
    path('impersonate/', include('impersonate.urls')),
    path('', include('home.urls')),
]

if settings.DEBUG:
    from users import email_preview

    urlpatterns += [
        path('__reload__/', include('django_browser_reload.urls')),
        # The account emails as they are sent, with sample data (staff only)
        path('__emails__/', email_preview.index, name='email_preview_index'),
        path('__emails__/<str:name>/', email_preview.preview, name='email_preview'),
    ]
    if settings.SILK:
        urlpatterns += [path('__silk__/', include('silk.urls', namespace='silk'))]
    # Uploaded files (nginx serves them in production)
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

