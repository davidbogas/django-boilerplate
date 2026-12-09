import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

# Starts every key, so it is recognisable (and secret scanners can spot a leaked one)
KEY_PREFIX = 'tok_'
# last_used_at is written at most this often, not on every request
LAST_USED_PRECISION = timedelta(minutes=1)


def hash_key(key):
    # The keys are long and random: a fast hash is enough (no password-style stretching)
    return hashlib.sha256(key.encode()).hexdigest()


class ApiTokenQuerySet(models.QuerySet):
    def active(self):
        """Not expired, of an active user."""
        return self.filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()), user__is_active=True)

    def from_key(self, key):
        """The active token with this key, or None."""
        if not key or not key.startswith(KEY_PREFIX):
            return None
        return self.active().select_related('user').filter(key_hash=hash_key(key)).first()


class ApiToken(models.Model):
    """
    A personal key to the API (see api/scopes.py). Only its hash is stored: the key
    is shown once, when it is made (api.services.create_token).
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='api_tokens', verbose_name=_('User'))
    name = models.CharField(_('Name'), max_length=100)
    # The start of the key, to tell tokens apart in lists
    key_prefix = models.CharField(_('Key'), max_length=16, editable=False)
    key_hash = models.CharField(max_length=64, unique=True, editable=False)
    scopes = models.JSONField(_('Scopes'), default=list)
    created_at = models.DateTimeField(_('Created'), default=timezone.now)
    expires_at = models.DateTimeField(_('Expires'), null=True, blank=True)  # Never when empty
    last_used_at = models.DateTimeField(_('Last used'), null=True, blank=True)

    objects = ApiTokenQuerySet.as_manager()

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = _('API token')
        verbose_name_plural = _('API tokens')

    def __str__(self):
        return f'{self.user} · {self.name}'

    @staticmethod
    def generate_key():
        return KEY_PREFIX + secrets.token_urlsafe(32)

    def set_key(self, key):
        self.key_hash = hash_key(key)
        self.key_prefix = key[:len(KEY_PREFIX) + 4]

    @property
    def is_expired(self):
        return self.expires_at is not None and self.expires_at <= timezone.now()

    def has_scope(self, scope):
        return scope in self.scopes

    def touch(self):
        """Note that it was used (at most once a minute)."""
        now = timezone.now()
        if self.last_used_at is None or now - self.last_used_at >= LAST_USED_PRECISION:
            ApiToken.objects.filter(pk=self.pk).update(last_used_at=now)
            self.last_used_at = now
