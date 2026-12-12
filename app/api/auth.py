"""
Who calls the API, and whether they may (see api/scopes.py). Every endpoint says
what it needs with `auth=requires(RESOURCE, 'action')`:

    @router.get('/users', response=list[UserOut], auth=requires(USERS, 'view'))

Two ways in, tried in order:
- an API token: `Authorization: Bearer tok_…` (tokens are made on the account page);
- the browser's session (a frontend on the same site), with Django's CSRF check
  for anything but reads.

Then both: maintenance mode (staff only), the user's own language for tokens, and
the scope: the user's Django permission (if the resource needs one) and, with a
token, the token's scopes.
"""
from django.core.exceptions import PermissionDenied
from django.utils import translation
from django.utils.translation import gettext as _
from ninja.security import HttpBearer
from ninja.security import SessionAuth as NinjaSessionAuth

from siteconfig.models import SiteConfiguration
from utils.tokens import PersonalToken, find_token, get_surface, touch

from .errors import ApiError


class ScopedAuth:
    """Mixin: the resource and action an endpoint needs (None: it declared none, and nobody gets in)."""

    def __init__(self, resource=None, action=None, **kwargs):
        if resource is not None:
            resource.scope(action)  # Fails at import time on an action the resource lacks
        self.resource, self.action = resource, action
        super().__init__(**kwargs)

    @property
    def scope(self):
        return self.resource.scope(self.action) if self.resource else None

    def authorize(self, request, token):
        user = request.user
        if SiteConfiguration.get_solo().maintenance_mode and not user.is_staff:
            raise ApiError(503, 'maintenance', _('The site is down for maintenance. Try again later.'))
        if token is not None and user.language:
            # Sessions get it from UserLanguageMiddleware; tokens are only known here
            translation.activate(user.language)
            request.LANGUAGE_CODE = user.language
        if self.resource is None:
            raise PermissionDenied(_('This endpoint declares no scope.'))
        if not self.resource.allows(user, self.action):
            raise PermissionDenied(_('You are not allowed to do this.'))
        if token is not None and not token.has_scope(self.scope):
            raise PermissionDenied(_('This token does not allow “%(scope)s”.') % {'scope': self.scope})
        return user


class TokenAuth(ScopedAuth, HttpBearer):
    def authenticate(self, request, key):
        # Tokens of the site's one kind (utils.tokens), only those for the API
        token = find_token(key, get_surface('api'))
        if token is None:
            return None
        touch(token)
        request.user, request.api_token = token.user, PersonalToken(token)
        return self.authorize(request, request.api_token)


class SessionAuth(ScopedAuth, NinjaSessionAuth):
    def __call__(self, request):
        # Nobody signed in: not authenticated (401), before the CSRF check could answer 403
        if not request.user.is_authenticated:
            return None
        return super().__call__(request)

    def authenticate(self, request, key):
        if not request.user.is_authenticated:
            return None
        request.api_token = None
        return self.authorize(request, None)


def requires(resource, action):
    """The `auth` of an endpoint that needs `resource:action`."""
    return [TokenAuth(resource, action), SessionAuth(resource, action)]
