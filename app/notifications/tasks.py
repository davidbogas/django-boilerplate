import json
import logging
from urllib.parse import urljoin

from celery import shared_task
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.urls import reverse
from django.utils import translation

from .models import Notification
from .services import unread_count

logger = logging.getLogger(__name__)


def absolute_url(path):
    """Links built outside a request (emails, push) use SITE_URL."""
    return urljoin(settings.SITE_URL, path or '/')


@shared_task(autoretry_for=(Exception,), retry_backoff=True, retry_backoff_max=600, max_retries=6)
def send_notification_email(notification_id):
    notification = Notification.objects.select_related('recipient').filter(pk=notification_id).first()
    if notification is None:
        return
    recipient = notification.recipient
    context = {
        'notification': notification,
        'url': absolute_url(notification.url),
        'settings_url': absolute_url(reverse('notifications:settings')),
        'site_name': settings.SITE_NAME,
        'site_url': absolute_url('/'),
        'logo_url': absolute_url(static('images/icons/icon-192x192.png')),
    }
    with translation.override(recipient.notification_language):
        html = render_to_string('notifications/email/notification.html', context)
        text = render_to_string('notifications/email/notification.txt', context)
    email = EmailMultiAlternatives(
        subject=f'{settings.ACCOUNT_EMAIL_SUBJECT_PREFIX}{notification.title}',
        body=text, from_email=settings.DEFAULT_FROM_EMAIL, to=[recipient.email],
    )
    email.attach_alternative(html, 'text/html')
    email.send()


@shared_task
def send_notification_push(notification_id):
    """To every device of the recipient; devices the push service no longer knows are forgotten."""
    from pywebpush import WebPushException, webpush

    notification = Notification.objects.select_related('recipient').filter(pk=notification_id).first()
    if notification is None:
        return
    # Shown by the service worker (home/templates/home/serviceworker.js)
    payload = json.dumps({
        'title': notification.title,
        'body': notification.body,
        'url': notification.url or '/',
        'tag': f'notification-{notification.pk}',
        'unread': unread_count(notification.recipient),  # For the app's icon
    })
    for subscription in notification.recipient.push_subscriptions.all():
        try:
            webpush(
                subscription_info=subscription.as_subscription_info(),
                data=payload,
                vapid_private_key=settings.VAPID_PRIVATE_KEY,
                vapid_claims={'sub': settings.VAPID_SUBJECT},
                ttl=24 * 60 * 60,
            )
        except WebPushException as error:
            status = getattr(error.response, 'status_code', None)
            if status in (404, 410):  # Unsubscribed or expired
                subscription.delete()
            else:
                logger.warning('Push to subscription %s failed: %s', subscription.pk, error)
