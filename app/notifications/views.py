import json

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from utils.decorators import htmx_view
from utils.htmx import render_page
from utils.urls import safe_referer

from . import types
from .models import Channel, PushSubscription
from .registry import TYPES, configurable_types
from .services import channel_enabled, notify, push_enabled, set_channel

PAGE_SIZE = 50


@login_required
@htmx_view
def notification_list(request):
    """The latest notifications. Opening the list marks them as read (still highlighted this time)."""
    notifications = list(request.user.notifications.select_related('actor')[:PAGE_SIZE])
    request.user.notifications.mark_read()
    context = {
        'title': _('Notifications'),
        'back_url': safe_referer(request, reverse('home:home')),
        'notifications': notifications,
        'unread_notifications': 0,  # The header (sent along) shows the bell without a count
    }
    return render_page(request, 'notifications/list.html', context)


@login_required
@htmx_view
def notification_settings(request):
    context = {
        'title': _('Notification settings'),
        'back_url': reverse('users:account'),
        'types': [
            (notification_type, [(channel, label, channel_enabled(request.user, notification_type.key, channel)) for channel, label in Channel.choices])
            for notification_type in configurable_types()
        ],
        'push_enabled': push_enabled(),
    }
    return render_page(request, 'notifications/settings.html', context)


@login_required
@require_POST
def toggle_channel(request, kind, channel):
    notification_type = TYPES.get(kind)
    if notification_type is None or not notification_type.configurable or channel not in Channel.values:
        raise Http404
    set_channel(request.user, kind, channel, request.POST.get('enabled') == 'on')
    return HttpResponse(status=204)


def read_json(request, *keys):
    data = json.loads(request.body)
    for key in keys:
        data = data[key]
    return data


@login_required
@require_POST
def push_subscribe(request):
    """Saves this browser's push subscription (sent by scripts.js as JSON)."""
    try:
        endpoint = read_json(request, 'endpoint')
        p256dh, auth = read_json(request, 'keys', 'p256dh'), read_json(request, 'keys', 'auth')
    except (ValueError, KeyError, TypeError):
        return HttpResponseBadRequest()
    if not isinstance(endpoint, str) or not endpoint.startswith('https://'):
        return HttpResponseBadRequest()
    PushSubscription.objects.update_or_create(endpoint=endpoint, defaults={
        'user': request.user, 'p256dh': p256dh, 'auth': auth,
        'user_agent': request.headers.get('User-Agent', '')[:300],
    })
    return JsonResponse({'devices': request.user.push_subscriptions.count()})


@login_required
@require_POST
def push_unsubscribe(request):
    try:
        endpoint = read_json(request, 'endpoint')
    except (ValueError, KeyError, TypeError):
        return HttpResponseBadRequest()
    request.user.push_subscriptions.filter(endpoint=endpoint).delete()
    return JsonResponse({'devices': request.user.push_subscriptions.count()})


@login_required
@require_POST
def send_test(request):
    """Superusers only: a notification that arrives as a toast and on the user's devices."""
    if not request.user.is_superuser:
        raise Http404
    notify(types.TEST.key, [request.user], channels={Channel.PUSH})
    return HttpResponse(status=204)
