"""
Sending notifications: notify(kind, recipients, ...) is the only entry point.

Each notification is stored for the app's list (and the bell, updated over the
WebSocket, see ws/realtime.py). Email and push go out in the background with
Celery, after the type's defaults and each user's settings.
"""
import logging

from django.conf import settings
from django.db import transaction
from django.utils import translation

from ws.realtime import push_to_users

from .models import Channel, Notification, NotificationSetting
from .registry import TYPES, configurable_types, get_type

logger = logging.getLogger(__name__)


def push_enabled():
    """Web Push needs VAPID keys (the generate_vapid_keys command)."""
    return bool(settings.VAPID_PUBLIC_KEY and settings.VAPID_PRIVATE_KEY)


def channel_enabled(user, kind, channel):
    """The user's choice for this type and channel, or the type's default."""
    choice = NotificationSetting.objects.filter(user=user, kind=kind, channel=channel).values_list('enabled', flat=True).first()
    return getattr(get_type(kind), channel) if choice is None else choice


def configurable_type(kind):
    """The type users can switch on and off, or None."""
    notification_type = TYPES.get(kind)
    return notification_type if notification_type is not None and notification_type.configurable else None


def set_channel(user, kind, channel, enabled):
    """The user's choice for a type and channel. ValueError for a type they cannot choose, or no such channel."""
    if configurable_type(kind) is None or channel not in Channel.values:
        raise ValueError(f'No setting for {kind!r} by {channel!r}')
    NotificationSetting.objects.update_or_create(user=user, kind=kind, channel=channel, defaults={'enabled': enabled})


def user_settings(user):
    """[(type, {channel: enabled}), ...] for the types the user can choose."""
    return [
        (notification_type, {channel: channel_enabled(user, notification_type.key, channel) for channel in Channel.values})
        for notification_type in configurable_types()
    ]


def unread_count(user):
    return user.notifications.unread().count()


def mark_read(user, notifications=None):
    """
    Mark the user's notifications read (all, or those of the queryset given). Their
    open pages get the new count for the bell. Returns how many were unread.
    """
    queryset = user.notifications.all() if notifications is None else notifications.filter(recipient=user)
    marked = queryset.mark_read()
    if marked:
        push_to_users([user.pk], {'type': 'unread', 'unread': unread_count(user)})
    return marked


def notify(kind, recipients, *, actor=None, channels=None, **context):
    """
    Notify each recipient but the actor (who did the thing), in the recipient's
    language. `context` goes to the type's render(). `channels` (e.g. {'push'})
    replaces the users' settings for email and push.
    """
    notification_type = get_type(kind)
    created = []
    for recipient in recipients:
        if (actor is not None and recipient.pk == actor.pk) or not recipient.is_active:
            continue  # Not the actor, nor deactivated or deleted accounts
        with translation.override(recipient.notification_language):
            content = notification_type.render(recipient=recipient, actor=actor, **context)
        notification = Notification.objects.create(
            recipient=recipient, kind=kind, actor=actor, title=content.title, body=content.body, url=content.url,
        )
        created.append(notification)
        transaction.on_commit(lambda notification=notification: deliver(notification, channels))
    return created


def deliver(notification, channels=None):
    """Once committed: update the recipient's open pages, and queue the email and push."""
    from .tasks import send_notification_email, send_notification_push

    recipient = notification.recipient
    push_to_users([recipient.pk], {'type': 'notification', 'title': notification.title, 'unread': unread_count(recipient)})

    def wanted(channel):
        return channel in channels if channels is not None else channel_enabled(recipient, notification.kind, channel)

    try:
        if wanted(Channel.EMAIL):
            send_notification_email.delay(notification.pk)
        if push_enabled() and wanted(Channel.PUSH) and recipient.push_subscriptions.exists():
            send_notification_push.delay(notification.pk)
    except Exception:  # A broker outage must not break the request that notified
        logger.exception('Could not queue notification %s', notification.pk)


def forget_user(user):
    """When an account is deleted (users.services.delete_account): its notifications, settings and devices."""
    user.notifications.all().delete()
    user.notification_settings.all().delete()
    user.push_subscriptions.all().delete()
