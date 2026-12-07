"""
Live updates: tell the open pages of some users that something changed (see "Live
updates" in CLAUDE.md).

Every page of a signed-in user keeps a WebSocket open (ws.consumers.UpdatesConsumer,
in the group user_<id>). scripts.js dispatches each message as a `live:<type>` DOM
event; `refresh` messages refresh the <c-live> regions that follow their topic.
"""
import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction
from django.db.models.signals import post_delete, post_save

from .consumers import user_group

logger = logging.getLogger(__name__)


def push_to_users(user_ids, data):
    """Send `data` (JSON) to every open page of the users, once the current transaction commits."""
    user_ids = {user_id for user_id in user_ids if user_id}
    if not user_ids:
        return

    def send():
        layer = get_channel_layer()
        for user_id in user_ids:
            try:
                async_to_sync(layer.group_send)(user_group(user_id), {'type': 'push', 'data': data})
            except Exception:  # Best effort: never break the request that made the change
                logger.exception('Could not push %s to user %s', data.get('type'), user_id)

    transaction.on_commit(send)


def refresh_live(user_ids, topic):
    """Refresh the users' <c-live> regions that follow `topic`."""
    push_to_users(user_ids, {'type': 'refresh', 'topic': topic})


def refresh_on_change(model, topic, users):
    """
    After any save or delete of `model` (from a view, the admin, the shell…), refresh
    the regions that follow `topic` for `users(instance)`, an iterable of user ids.
    `topic` is a string or a function of the instance. Call it after the model:

        refresh_on_change(User, 'account', users=lambda user: [user.pk])
    """

    def changed(sender, instance, raw=False, **kwargs):
        if not raw:  # Not while loading fixtures
            refresh_live(users(instance), topic(instance) if callable(topic) else topic)

    uid = f'refresh_on_change:{model._meta.label}:{topic if isinstance(topic, str) else topic.__qualname__}'
    post_save.connect(changed, sender=model, weak=False, dispatch_uid=f'{uid}:save')
    post_delete.connect(changed, sender=model, weak=False, dispatch_uid=f'{uid}:delete')
