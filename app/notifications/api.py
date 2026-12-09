"""API: the user's own notifications and their settings (notifications/services.py)."""
from datetime import datetime
from typing import Optional

from django.shortcuts import get_object_or_404
from django.http import Http404
from django.utils.translation import gettext_lazy as _
from ninja import Router, Schema
from ninja.pagination import paginate
from pydantic import Field

from api.auth import requires
from api.scopes import Resource, register

from .services import configurable_type, mark_read, set_channel, unread_count, user_settings

NOTIFICATIONS = register(Resource(
    key='notifications', label=_('Your notifications'),
    description=_('Read them, mark them read, and choose how they reach you.'),
    actions=('view', 'change'),
))

router = Router(tags=['Notifications'])


class ActorOut(Schema):
    id: int
    display_name: str


class NotificationOut(Schema):
    id: int
    kind: str
    title: str
    body: str
    url: Optional[str] = Field(description='The page of the app it is about (absolute URL), or null')
    actor: Optional[ActorOut] = Field(description='Who did what it is about, if anyone')
    created_at: datetime
    read_at: Optional[datetime]

    @staticmethod
    def resolve_url(notification, context):
        return context['request'].build_absolute_uri(notification.url) if notification.url else None


class UnreadOut(Schema):
    unread: int


class SettingOut(Schema):
    kind: str
    label: str
    description: str
    email: bool
    push: bool


class SettingIn(Schema):
    email: Optional[bool] = None
    push: Optional[bool] = None


def setting_out(notification_type, enabled):
    return {
        'kind': notification_type.key, 'label': str(notification_type.label),
        'description': str(notification_type.description), **enabled,
    }


@router.get('', response=list[NotificationOut], auth=requires(NOTIFICATIONS, 'view'))
@paginate
def list_notifications(request, unread: Optional[bool] = None):
    """Your notifications, newest first; `unread=true` for those not read yet. Listing them does not mark them read."""
    notifications = request.user.notifications.select_related('actor')
    if unread is not None:
        notifications = notifications.filter(read_at__isnull=unread)
    return notifications


@router.get('/unread', response=UnreadOut, auth=requires(NOTIFICATIONS, 'view'))
def count_unread(request):
    """How many are not read yet (the bell's count)."""
    return {'unread': unread_count(request.user)}


@router.get('/{int:notification_id}', response=NotificationOut, auth=requires(NOTIFICATIONS, 'view'))
def get_notification(request, notification_id: int):
    return get_object_or_404(request.user.notifications.select_related('actor'), pk=notification_id)


@router.post('/{int:notification_id}/read', response=NotificationOut, auth=requires(NOTIFICATIONS, 'change'))
def read_notification(request, notification_id: int):
    """Mark one read."""
    notification = get_object_or_404(request.user.notifications, pk=notification_id)
    mark_read(request.user, request.user.notifications.filter(pk=notification.pk))
    notification.refresh_from_db()
    return notification


@router.post('/read', response=UnreadOut, auth=requires(NOTIFICATIONS, 'change'))
def read_all(request):
    """Mark all of them read."""
    mark_read(request.user)
    return {'unread': unread_count(request.user)}


@router.get('/settings', response=list[SettingOut], auth=requires(NOTIFICATIONS, 'view'))
def list_settings(request):
    """For each type you can choose: whether it reaches you by email and by push."""
    return [setting_out(notification_type, enabled) for notification_type, enabled in user_settings(request.user)]


@router.patch('/settings/{kind}', response=SettingOut, auth=requires(NOTIFICATIONS, 'change'))
def update_setting(request, kind: str, payload: SettingIn):
    """Turn email or push on or off for one type (only the channels sent)."""
    if configurable_type(kind) is None:
        raise Http404
    for channel, enabled in payload.dict(exclude_unset=True).items():
        if enabled is not None:
            set_channel(request.user, kind, channel, enabled)
    return next(setting_out(t, enabled) for t, enabled in user_settings(request.user) if t.key == kind)
