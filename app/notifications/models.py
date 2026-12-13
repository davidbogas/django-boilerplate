from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class NotificationQuerySet(models.QuerySet):
    def unread(self):
        return self.filter(read_at__isnull=True)

    def mark_read(self):
        return self.unread().update(read_at=timezone.now())


class Notification(models.Model):
    """One notification for one user, already written in their language (see services.notify)."""

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications', verbose_name=_('Recipient'))
    kind = models.CharField(_('Type'), max_length=50)
    title = models.CharField(_('Title'), max_length=200)
    body = models.TextField(_('Text'), blank=True)
    # A page of the app (it opens in #app-content)
    url = models.CharField(_('Link'), max_length=500, blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name=_('Who'))
    created_at = models.DateTimeField(_('Created'), default=timezone.now)
    read_at = models.DateTimeField(_('Read'), null=True, blank=True)

    objects = NotificationQuerySet.as_manager()

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [models.Index(fields=['recipient', 'read_at'])]
        verbose_name = _('Notification')
        verbose_name_plural = _('Notifications')

    def __str__(self):
        return f'{self.recipient}: {self.title}'

    @property
    def is_read(self):
        return self.read_at is not None


class Channel(models.TextChoices):
    """Ways to send a notification besides the app's own list."""

    EMAIL = 'email', _('Email')
    PUSH = 'push', _('Push')


class NotificationSetting(models.Model):
    """A user's choice for one notification type and channel (instead of the type's default)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notification_settings')
    kind = models.CharField(max_length=50)
    channel = models.CharField(max_length=10, choices=Channel.choices)
    enabled = models.BooleanField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'kind', 'channel'], name='unique_notification_setting')]
        verbose_name = _('Notification setting')
        verbose_name_plural = _('Notification settings')


class PushSubscription(models.Model):
    """A browser or device where the user turned on push notifications (Web Push)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='push_subscriptions', verbose_name=_('User'))
    endpoint = models.URLField(max_length=1000, unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)
    user_agent = models.CharField(_('Browser'), max_length=300, blank=True)
    created_at = models.DateTimeField(_('Created'), default=timezone.now)

    class Meta:
        verbose_name = _('Push subscription')
        verbose_name_plural = _('Push subscriptions')

    def __str__(self):
        return f'{self.user} · {self.user_agent[:40]}'

    def as_subscription_info(self):
        return {'endpoint': self.endpoint, 'keys': {'p256dh': self.p256dh, 'auth': self.auth}}
