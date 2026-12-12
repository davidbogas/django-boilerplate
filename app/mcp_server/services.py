"""The MCP server's tokens: personal ones made by each user, and programs connected with OAuth."""
from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _

from utils import tokens
from utils.tokens import DEFAULT_EXPIRATION, get_surface

from .scopes import READ, WRITE


def surface():
    return get_surface('mcp')


def user_tokens(user):
    """The user's personal MCP tokens, newest first (expired ones too)."""
    return tokens.personal_tokens(user, surface())


def create_token(user, *, name, write=False, expires_in_days=DEFAULT_EXPIRATION):
    """
    A personal MCP token: read only, or read and write. Returns (token, key): the
    key is shown once and never stored, only its hash.
    """
    name = (name or '').strip()
    if not name:
        raise ValidationError({'name': [_('This field is required.')]})
    if len(name) > 100:
        raise ValidationError({'name': [_('Ensure this value has at most 100 characters.')]})
    scopes = [READ, WRITE] if write else [READ]
    return tokens.create_personal_token(user, surface(), name=name, scopes=scopes, expires_in_days=expires_in_days)


def revoke_token(user, token_id):
    """Delete one of the user's tokens: it stops working at once. False if there was none."""
    return tokens.revoke_personal_token(user, surface(), token_id)


def connected_apps(user):
    """The programs connected with OAuth to the user's account for the MCP server."""
    return tokens.connected_apps(user, surface())


def disconnect_app(user, client_id):
    """Take every token from a connected program: it must be allowed again. False if it had none."""
    if not any(app.client.pk == client_id for app in connected_apps(user)):
        return False
    return tokens.disconnect(user, client_id)
