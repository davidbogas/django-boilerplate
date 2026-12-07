from celery import shared_task
from django.core.mail import EmailMultiAlternatives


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
