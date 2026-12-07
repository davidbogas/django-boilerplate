"""
Notification types. Each kind of notification ("someone replied to you") is a
NotificationType registered in notifications/types.py: it writes the text and
link in the recipient's language and gives the default channels, which users
can change per type in their notification settings.
"""
from dataclasses import dataclass
from typing import Callable

TYPES = {}


@dataclass(frozen=True)
class Content:
    title: str  # Also shown as a toast: keep it short
    body: str = ''
    url: str = ''  # A page of the app


@dataclass(frozen=True)
class NotificationType:
    key: str
    label: str  # Shown in the notification settings (gettext_lazy)
    description: str
    # render(recipient, actor, **context) -> Content, called with the recipient's language active
    render: Callable[..., Content]
    email: bool = False  # Default channels; users can change them
    push: bool = True
    configurable: bool = True  # Listed in the notification settings


def register(notification_type):
    if notification_type.key in TYPES:
        raise ValueError(f'Notification type {notification_type.key!r} is already registered')
    TYPES[notification_type.key] = notification_type
    return notification_type


def get_type(key):
    return TYPES[key]


def configurable_types():
    return [notification_type for notification_type in TYPES.values() if notification_type.configurable]
