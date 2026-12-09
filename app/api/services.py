from datetime import timedelta

from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_lazy

from .models import ApiToken
from .scopes import grantable_scopes

# Days a new token lasts (0: it never expires)
EXPIRATIONS = [
    (7, gettext_lazy('7 days')),
    (30, gettext_lazy('30 days')),
    (90, gettext_lazy('90 days')),
    (365, gettext_lazy('1 year')),
    (0, gettext_lazy('Never')),
]
DEFAULT_EXPIRATION = 30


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
    if not scopes:
        errors['scopes'] = [_('Choose at least one permission.')]
    elif not set(scopes) <= grantable_scopes(user):
        errors['scopes'] = [_('A token cannot have permissions you do not have.')]
    if errors:
        raise ValidationError(errors)

    key = ApiToken.generate_key()
    token = ApiToken(
        user=user, name=name, scopes=scopes,
        expires_at=timezone.now() + timedelta(days=expires_in_days) if expires_in_days else None,
    )
    token.set_key(key)
    token.full_clean()
    token.save()
    return token, key


def revoke_token(user, token_id):
    """Delete one of the user's tokens: it stops working at once. False if there was none."""
    deleted, _rows = user.api_tokens.filter(pk=token_id).delete()
    return bool(deleted)
