"""The API's personal tokens: made and revoked by each user (utils.tokens keeps them)."""
from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _

from utils.tokens import DEFAULT_EXPIRATION, create_personal_token, get_surface, personal_tokens, revoke_personal_token

from .scopes import grantable_scopes


def surface():
    return get_surface('api')


def user_tokens(user):
    """The user's API tokens, newest first (expired ones too)."""
    return personal_tokens(user, surface())


def create_token(user, *, name, scopes, expires_in_days=DEFAULT_EXPIRATION):
    """
    Make a token for `user` with some of the scopes they can grant. Returns
    (token, key): the key is shown once and never stored, only its hash.
    """
    name = (name or '').strip()
    scopes = sorted(set(scopes))
    errors = {}
    if not name:
        errors['name'] = [_('This field is required.')]
    elif len(name) > 100:
        errors['name'] = [_('Ensure this value has at most 100 characters.')]
    if not scopes:
        errors['scopes'] = [_('Choose at least one permission.')]
    elif not set(scopes) <= grantable_scopes(user):
        errors['scopes'] = [_('A token cannot have permissions you do not have.')]
    if errors:
        raise ValidationError(errors)
    return create_personal_token(user, surface(), name=name, scopes=scopes, expires_in_days=expires_in_days)


def revoke_token(user, token_id):
    """Delete one of the user's tokens: it stops working at once. False if there was none."""
    return revoke_personal_token(user, surface(), token_id)
