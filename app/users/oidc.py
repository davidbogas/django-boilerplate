"""
The site as an OAuth 2.1 provider (allauth.idp.oidc; "Tokens and OAuth" in CLAUDE.md):
programs that connect to a surface with "Sign in and allow" (an AI assistant to the
MCP server…) get a token of their own. What it may offer comes from the surfaces that
registered with oauth=True and are on (utils.tokens); this module knows none of them.

- Scopes: the surfaces' own, and nothing else (no OpenID sign in).
- Resources (RFC 8707): only the surfaces', so a token works only where it was asked for.
- Clients: any program may register itself (DCR) or identify itself with a URL on an
  allowed host (CIMD, IDP_OIDC_CIMD_ALLOWED_HOSTS), while some surface takes them.
- Nobody authorizes a program while viewing the site as someone else.
- No device flow (RFC 8628): no surface needs it, and its confirmation page would grant
  what a program asks without showing it nor letting the user choose (not_offered()).
"""
import json
from functools import wraps

from allauth.idp.oidc.adapter import DefaultOIDCAdapter
from allauth.idp.oidc.views import AuthorizationView, client_registration as _client_registration, configuration
from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from allauth.idp.oidc.models import Client
from django.contrib.auth.decorators import login_not_required
from django.http import Http404, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.utils.translation import gettext as _

from utils.tokens import oauth_surfaces, surface_for_resource

# Grant types no program may use (not_offered())
REFUSED_GRANTS = {Client.GrantType.DEVICE_CODE.value}

# The provider's machine-facing views (JSON for programs): never the maintenance page
# nor the onboarding step (siteconfig and users middlewares)
MACHINE_VIEWS = (
    'idp:oidc:configuration', 'idp:oidc:jwks', 'idp:oidc:token', 'idp:oidc:revoke', 'idp:oidc:userinfo',
    'idp:oidc:introspect', 'idp:oidc:client_registration', 'oauth_authorization_server', 'oauth_client_registration',
)


class OIDCAdapter(DefaultOIDCAdapter):
    def get_issuer(self):
        # The same URL the surfaces name as their authorization server (their metadata uses SITE_URL)
        return settings.SITE_URL.rstrip('/')

    def get_scope_choices(self):
        return [choice for surface in oauth_surfaces() for choice in surface.scopes()]

    def get_default_scopes(self, *, client, **kwargs):
        return client.get_default_scopes() or [scope for surface in oauth_surfaces() for scope in surface.default_scopes()]

    def get_dcr_default_scopes(self, *, client, **kwargs):
        return self._all_scopes()

    def get_cimd_default_scopes(self, *, client, client_metadata, **kwargs):
        return self._all_scopes()

    def _all_scopes(self):
        return [scope for scope, _label in self.get_scope_choices()]

    def is_cimd_url_allowed(self, url):
        return bool(oauth_surfaces()) and super().is_cimd_url_allowed(url)

    def populate_server_metadata(self, metadata):
        """Not offered: the device flow (not_offered())."""
        metadata.pop('device_authorization_endpoint', None)
        metadata['grant_types_supported'] = [
            grant for grant in metadata.get('grant_types_supported', []) if grant not in REFUSED_GRANTS
        ]

    def validate_resource_uris(self, *, uris, **kwargs):
        offered = {surface.key for surface in oauth_surfaces()}
        for uri in uris:
            surface = surface_for_resource(uri)
            if surface is None or surface.key not in offered:
                raise ValidationError(_('Unknown resource: %(uri)s') % {'uri': uri})


_authorization = AuthorizationView.as_view()


@wraps(_authorization)  # Keeps its csrf_exempt (it checks CSRF itself) and login_not_required
def authorization(request, *args, **kwargs):
    """allauth's consent page, refused while a superuser views the site as someone else."""
    if getattr(request.user, 'is_impersonate', False):
        raise PermissionDenied(_('Programs cannot be authorized while viewing the site as someone else.'))
    return _authorization(request, *args, **kwargs)


@wraps(_client_registration)
def client_registration(request, *args, **kwargs):
    """allauth's dynamic client registration (RFC 7591), closed while no surface takes programs."""
    if not oauth_surfaces():
        return JsonResponse({
            'error': 'access_denied',
            'error_description': _('This site takes no connections from programs right now.'),
        }, status=403)
    try:
        grants = set(json.loads(request.body or b'{}').get('grant_types') or [])
    except (ValueError, AttributeError, TypeError):
        grants = set()  # allauth answers the malformed request
    if grants & REFUSED_GRANTS:
        return JsonResponse({
            'error': 'invalid_client_metadata',
            'error_description': _('Unsupported grant type: %(grants)s') % {'grants': ', '.join(sorted(grants & REFUSED_GRANTS))},
        }, status=400)
    return _client_registration(request, *args, **kwargs)


@csrf_exempt
@login_not_required
def not_offered(request, *args, **kwargs):
    """
    allauth's device flow (its code endpoint and confirmation page) does not exist here:
    the confirmation grants the scopes the program asked for without showing them, and
    with no warning about programs that registered themselves.
    """
    raise Http404


# RFC 8414 metadata: the same document as /.well-known/openid-configuration, at the path
# OAuth clients that are not OpenID clients look for first
authorization_server_metadata = configuration
