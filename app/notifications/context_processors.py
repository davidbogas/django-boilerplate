from django.conf import settings
from django.utils.functional import SimpleLazyObject

from .services import push_enabled, unread_count


def notifications(request):
    """`unread_notifications` for the bell (queried only when a template uses it) and the key for <c-push-prompt>."""
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return {}
    return {
        'unread_notifications': SimpleLazyObject(lambda: unread_count(user)),
        # Empty while push is off on this server
        'push_public_key': settings.VAPID_PUBLIC_KEY if push_enabled() else '',
    }
