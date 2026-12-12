"""
The one kind of bearer token every surface of the site uses (see "Tokens and OAuth"
in CLAUDE.md): allauth's OAuth provider Token (allauth.idp.oidc), only its hash stored.

A surface is a part of the site that programs call with a token: the API, the MCP
server… Each one is its own app and registers itself here from its AppConfig.ready(),
with the URL it serves (its resource, RFC 8707) and its scopes:

    register_surface(Surface('mcp', _('AI assistants (MCP)'), '/mcp', scopes=..., oauth=True, enabled=...))

Its tokens come two ways, both stored as Token rows:
- personal tokens, made by the user on the surface's page (create_personal_token):
  Tokens of the surface's own internal client, for its resource only;
- OAuth (oauth=True): programs that connect with "Sign in and allow" get a Token of
  their own client, for the resource they asked for (users/oidc.py says which).

Either way a token works only on its own surface (find_token(key, surface)), and the
surfaces never import each other: this module and users/oidc.py are all they share.
"""
import secrets
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Callable
from urllib.parse import urljoin, urlsplit

from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext_lazy

# Starts every personal key, so it is recognisable (and secret scanners can spot a leaked one)
KEY_PREFIX = 'tok_'
# last_used_at is written at most this often, not on every request
LAST_USED_PRECISION = timedelta(minutes=1)
# Days a new personal token lasts (0: it never expires), the same on every surface
EXPIRATIONS = [
    (7, gettext_lazy('7 days')),
    (30, gettext_lazy('30 days')),
    (90, gettext_lazy('90 days')),
    (365, gettext_lazy('1 year')),
    (0, gettext_lazy('Never')),
]
DEFAULT_EXPIRATION = 30


@dataclass(frozen=True)
class Surface:
    key: str  # 'api', 'mcp': names its personal tokens' client
    label: str  # Shown to users (gettext_lazy)
    path: str  # What it serves, e.g. '/api/' (a prefix) or '/mcp'
    # () -> [(scope, label), ...]: every scope a token of this surface can carry
    scopes: Callable[[], list] = list
    # Offered to programs that connect with OAuth (users/oidc.py); otherwise personal tokens only
    oauth: bool = False
    # () -> bool: off, its tokens do not work and OAuth does not offer it
    enabled: Callable[[], bool] = field(default=lambda: True)
    # () -> [scope, ...]: granted to an OAuth program that asks for none
    default_scopes: Callable[[], list] = list

    @property
    def resource(self):
        """Its absolute URL (RFC 8707 resource indicator), from SITE_URL."""
        return urljoin(settings.SITE_URL, self.path)

    def scope_keys(self):
        return {scope for scope, _label in self.scopes()}


SURFACES = {}


def register_surface(surface):
    if surface.key in SURFACES:
        raise ValueError(f'Surface {surface.key!r} is already registered')
    SURFACES[surface.key] = surface
    return surface


def get_surface(key):
    return SURFACES[key]


def oauth_surfaces():
    """The surfaces offered to OAuth programs right now (registered with oauth=True and on)."""
    return [surface for surface in SURFACES.values() if surface.oauth and surface.enabled()]


def surface_for_resource(uri):
    """The registered surface whose resource is `uri`, or None."""
    return next((surface for surface in SURFACES.values() if _contains(surface.resource, uri) and _contains(uri, surface.resource)), None)


def _contains(granted, uri):
    """`uri` is `granted` or below it (same scheme and host, path under it)."""
    granted, uri = urlsplit(granted), urlsplit(uri)
    if (granted.scheme, granted.netloc) != (uri.scheme, uri.netloc):
        return False
    base = granted.path.rstrip('/')
    return uri.path.rstrip('/') == base or uri.path.startswith(base + '/')


# --- Tokens ---------------------------------------------------------------------------

def _models():
    # allauth.idp.oidc's models: imported late, so this module loads before the apps
    from allauth.idp.oidc.models import Client, Token
    return Client, Token


def personal_client(surface):
    """The internal client that owns a surface's personal tokens (made on first use)."""
    Client, _Token = _models()
    client, _created = Client.objects.get_or_create(
        id=f'personal-{surface.key}',
        defaults={
            'name': f'{settings.SITE_NAME} · {surface.key} (personal tokens)',
            'type': Client.Type.PUBLIC,
            'grant_types': '', 'response_types': '', 'redirect_uris': '', 'scopes': '',
            'data': {'personal': surface.key},
        },
    )
    return client


def covers(token, surface):
    """
    The token is for this surface. A personal token: made for it (its surface's client;
    not its stored resource, an absolute URL that changes with SITE_URL). An OAuth
    program's: its resources include the surface's, or (none named) its scopes are the
    surface's.
    """
    personal = (token.client.data or {}).get('personal') if token.client_id else None
    if personal:
        return personal == surface.key
    resources = token.get_resources()
    if resources:
        return any(_contains(resource, surface.resource) or _contains(surface.resource, resource) for resource in resources)
    return bool(set(token.get_scopes()) & surface.scope_keys())


def find_token(key, surface):
    """The valid access token with this key, of an active user, for this surface; else None."""
    _Client, Token = _models()
    if not key:
        return None
    token = (
        Token.objects.valid().by_value(key)
        .filter(type=Token.Type.ACCESS_TOKEN, user__isnull=False, user__is_active=True)
        .select_related('user', 'client').first()
    )
    # is_valid(): allauth's own check, e.g. OAuth tokens die when the user's password changes
    if token is None or not token.is_valid() or not surface.enabled() or not covers(token, surface):
        return None
    return token


def touch(token):
    """Note that it was used (at most once a minute)."""
    _Client, Token = _models()
    now = timezone.now()
    last = PersonalToken(token).last_used_at
    if last is None or now - last >= LAST_USED_PRECISION:
        data = dict(token.data or {}, last_used_at=now.isoformat())
        Token.objects.filter(pk=token.pk).update(data=data)
        token.data = data


def create_personal_token(user, surface, *, name, scopes, expires_in_days):
    """
    A personal token of `user` for `surface` (the caller checks the scopes: each surface
    has its own rules). Returns (PersonalToken, key): the key is shown once, only its
    hash is stored.
    """
    _Client, Token = _models()
    key = KEY_PREFIX + secrets.token_urlsafe(32)
    token = Token(
        type=Token.Type.ACCESS_TOKEN, user=user, client=personal_client(surface),
        expires_at=timezone.now() + timedelta(days=expires_in_days) if expires_in_days else None,
        data={'name': name, 'prefix': key[:len(KEY_PREFIX) + 4]},
    )
    token.set_value(key)
    token.set_scopes(sorted(set(scopes)))
    token.set_resources([surface.resource])
    token.save()
    return PersonalToken(token), key


def personal_tokens(user, surface):
    """The user's personal tokens for the surface, newest first (expired ones too)."""
    _Client, Token = _models()
    tokens = Token.objects.filter(user=user, client_id=f'personal-{surface.key}', type=Token.Type.ACCESS_TOKEN)
    return [PersonalToken(token) for token in tokens.order_by('-created_at', '-pk')]


def revoke_personal_token(user, surface, pk):
    """Delete one of the user's personal tokens for the surface: it stops working at once. False if there was none."""
    _Client, Token = _models()
    deleted, _rows = Token.objects.filter(
        pk=pk, user=user, client_id=f'personal-{surface.key}', type=Token.Type.ACCESS_TOKEN,
    ).delete()
    return bool(deleted)


def connected_apps(user, surface):
    """
    [ConnectedApp, ...]: the programs that hold OAuth tokens of the user for the surface
    (still valid access tokens, or refresh tokens), most recently active first.
    """
    _Client, Token = _models()
    tokens = (
        Token.objects.valid().filter(user=user, type__in=[Token.Type.ACCESS_TOKEN, Token.Type.REFRESH_TOKEN])
        .exclude(client__isnull=True).exclude(client__id__startswith='personal-')
        .select_related('client').order_by('-created_at')
    )
    apps = {}
    for token in tokens:
        if not token.is_valid() or not covers(token, surface):
            continue
        # Its newest token: programs renew theirs about every hour while in use
        app = apps.setdefault(token.client_id, ConnectedApp(token.client, set(), token.created_at))
        app.scopes.update(scope for scope in token.get_scopes() if scope in surface.scope_keys())
    return list(apps.values())


def disconnect(user, client_id):
    """Delete every token the program holds for the user (it must ask again). False if it held none."""
    _Client, Token = _models()
    deleted, _rows = Token.objects.filter(user=user, client_id=client_id).exclude(client__id__startswith='personal-').delete()
    return bool(deleted)


class PersonalToken:
    """A personal token as its page shows it."""

    def __init__(self, token):
        self.token = token

    pk = property(lambda self: self.token.pk)
    user = property(lambda self: self.token.user)
    name = property(lambda self: (self.token.data or {}).get('name', ''))
    key_prefix = property(lambda self: (self.token.data or {}).get('prefix', ''))
    created_at = property(lambda self: self.token.created_at)
    expires_at = property(lambda self: self.token.expires_at)

    @property
    def scopes(self):
        return self.token.get_scopes()

    @property
    def last_used_at(self):
        value = (self.token.data or {}).get('last_used_at')
        return parse_datetime(value) if value else None

    @property
    def is_expired(self):
        return self.expires_at is not None and self.expires_at <= timezone.now()

    def has_scope(self, scope):
        return scope in self.scopes


@dataclass
class ConnectedApp:
    client: object
    scopes: set
    last_active_at: object  # When it last got a token

    @property
    def verified(self):
        """Made by staff in the admin, not registered by the program itself (DCR) or identified by its URL (CIMD)."""
        data = self.client.data or {}
        return not (data.get('dcr') or data.get('cimd'))
