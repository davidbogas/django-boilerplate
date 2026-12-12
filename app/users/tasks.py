from datetime import timedelta

from allauth.idp.oidc.models import Client, Token
from celery import shared_task
from django.core.mail import EmailMultiAlternatives
from django.core.management import call_command
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone


@shared_task(
    autoretry_for=(Exception,),
    retry_backoff=True,  # 1 s, 2 s, 4 s… between attempts
    retry_backoff_max=600,
    max_retries=6,
)
def send_email(message):
    """Send an email serialized by users.adapter.serialize_email()."""
    email = EmailMultiAlternatives(
        subject=message['subject'],
        body=message['body'],
        from_email=message['from_email'],
        to=message['to'],
        cc=message['cc'],
        bcc=message['bcc'],
        reply_to=message['reply_to'],
        headers=message['headers'],
    )
    email.content_subtype = message['content_subtype']
    for content, mimetype in message['alternatives']:
        email.attach_alternative(content, mimetype)
    email.send()


# Programs that registered themselves (DCR) or were identified by their URL (CIMD) and
# hold no tokens this long after registering are forgotten (they register again)
UNUSED_CLIENT_DAYS = 30


@shared_task
def clean_oauth():
    """Daily (CELERY_BEAT_SCHEDULE): expired OAuth tokens, and self-registered programs that hold none."""
    call_command('oidc_cleartokens')
    cutoff = timezone.now() - timedelta(days=UNUSED_CLIENT_DAYS)
    unused = Client.objects.filter(Q(data__dcr=True) | Q(data__cimd=True), created_at__lt=cutoff).exclude(
        Exists(Token.objects.filter(client=OuterRef('pk'))),  # Not NOT IN: Token.client may be NULL
    )
    unused.delete()
