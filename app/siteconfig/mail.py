from django.conf import settings
from django.core.mail import get_connection
from django.core.mail.backends.base import BaseEmailBackend


class SiteEmailBackend(BaseEmailBackend):
    """
    settings.EMAIL_BACKEND: sends with settings.REAL_EMAIL_BACKEND (the EMAIL_BACKEND
    of the env), or only prints the emails to the console while the site
    configuration has "Send emails" off.
    """

    def __init__(self, fail_silently=False, **kwargs):
        super().__init__(fail_silently=fail_silently)
        self.kwargs = kwargs

    def send_messages(self, email_messages):
        from .models import SiteConfiguration

        backend = settings.REAL_EMAIL_BACKEND
        if not SiteConfiguration.get_solo().send_emails:
            backend = 'django.core.mail.backends.console.EmailBackend'
        return get_connection(backend, fail_silently=self.fail_silently, **self.kwargs).send_messages(email_messages)
