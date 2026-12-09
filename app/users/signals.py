from allauth.account.models import EmailAddress
from allauth.account.signals import password_reset
from django.dispatch import receiver

from .adapter import ONBOARDING_SESSION_KEY


@receiver(password_reset)
def password_reset_confirms_email(sender, request, user, **kwargs):
    """
    The reset link came by email, so whoever followed it owns the address: it counts
    as confirmed. That is how an invited user (users.services.create_user, without
    a password) confirms theirs. Without a name yet, they go through the welcome step.
    """
    EmailAddress.objects.filter(user=user, email__iexact=user.email).update(verified=True)
    if not user.name:
        request.session[ONBOARDING_SESSION_KEY] = True
