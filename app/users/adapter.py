from types import SimpleNamespace

from allauth.account.adapter import DefaultAccountAdapter
from allauth.core import context as allauth_context
from allauth.utils import build_absolute_uri
from django.conf import settings
from django.templatetags.static import static

from .tasks import send_email


def serialize_email(email):
    """JSON-friendly version of an EmailMessage, to hand it over to Celery."""
    return {
        'subject': email.subject,
        'body': email.body,
        'from_email': email.from_email,
        'to': list(email.to),
        'cc': list(email.cc),
        'bcc': list(email.bcc),
        'reply_to': list(email.reply_to),
        'headers': dict(email.extra_headers),
        'content_subtype': email.content_subtype,
        'alternatives': [[content, mimetype] for content, mimetype in getattr(email, 'alternatives', [])],
    }


def email_context(request):
    """Variables for every email template (templates/account/email/)."""
    return {
        'request': request,
        # allauth's own templates (the plain text versions) use current_site.name / .domain
        'current_site': SimpleNamespace(name=settings.SITE_NAME, domain=request.get_host()),
        'site_name': settings.SITE_NAME,
        'site_url': build_absolute_uri(request, '/'),
        'logo_url': build_absolute_uri(request, static('images/icons/icon-192x192.png')),
    }


# Session key: the user has just signed up and still has to give a name and photo
# (users.middleware.OnboardingMiddleware sends them to users.views.welcome)
ONBOARDING_SESSION_KEY = 'onboarding'

# Never shown: landing in the app already says you are signed in
SILENCED_MESSAGES = {'account/messages/logged_in.txt'}
# Not shown right after signing up: the welcome step says it
SIGNUP_SILENCED_MESSAGES = {'account/messages/email_confirmation_sent.txt'}


class AccountAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request):
        """Closed from the admin (site configuration): allauth shows its "Sign up closed" page."""
        from siteconfig.models import SiteConfiguration

        return SiteConfiguration.get_solo().signups_open

    def save_user(self, request, user, form, commit=True):
        user = super().save_user(request, user, form, commit)
        request.just_signed_up = True
        request.session[ONBOARDING_SESSION_KEY] = True
        return user

    def add_message(self, request, level, message_template=None, *args, **kwargs):
        if message_template in SILENCED_MESSAGES:
            return
        if getattr(request, 'just_signed_up', False) and message_template in SIGNUP_SILENCED_MESSAGES:
            return
        return super().add_message(request, level, message_template, *args, **kwargs)

    def send_mail(self, template_prefix, email, context):
        """
        Render the email during the request (so links use the right domain) and
        send it in the background with Celery, retrying on SMTP errors.
        """
        ctx = {'email': email, **email_context(allauth_context.request)}
        ctx.update(context)
        message = self.render_mail(template_prefix, email, ctx)
        send_email.delay(serialize_email(message))
