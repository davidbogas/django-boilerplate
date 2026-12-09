"""
What can be done with accounts, for the web views and the API alike (see "API" in
CLAUDE.md). Rules live here, not in the views: invalid values raise
ValidationError by field, actions not allowed raise PermissionDenied.

The user's own account: update_account(), set_avatar(), remove_avatar().
Other people's (the API's `users`, for those with the Django permissions):
create_user(), update_user(), delete_user().
"""
from allauth.account.adapter import get_adapter
from allauth.account.forms import default_token_generator
from allauth.account.models import EmailAddress
from allauth.account.utils import user_pk_to_url_str
from allauth.utils import build_absolute_uri
from django import forms
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils.translation import gettext as _

from utils.models import validate_fields

from .models import User

ACCOUNT_FIELDS = {'name', 'theme', 'language'}
MANAGED_FIELDS = {'name', 'is_active', 'is_staff', 'is_superuser'}


def update_account(user, **fields):
    """A user changes their own name, theme or language (only the fields given)."""
    unknown = set(fields) - ACCOUNT_FIELDS
    if unknown:
        raise ValueError(f'Not account fields: {sorted(unknown)}')
    errors = {}
    if 'name' in fields:
        fields['name'] = (fields['name'] or '').strip()
        if not fields['name']:
            errors['name'] = [_('This field is required.')]
    if 'language' in fields:
        fields['language'] = fields['language'] or ''
        if fields['language'] not in {'', *dict(settings.LANGUAGES)}:
            errors['language'] = [_('Choose one of the available languages.')]
    if errors:
        raise ValidationError(errors)
    for name, value in fields.items():
        setattr(user, name, value)
    validate_fields(user, fields)
    user.save(update_fields=list(fields))
    return user


def set_avatar(user, file):
    """A new photo (any image; it is cropped and resized on save)."""
    try:
        forms.ImageField().clean(file)  # Is it an image Pillow can read?
    except ValidationError as error:
        raise ValidationError({'avatar': error.messages}) from None
    user.avatar = file
    validate_fields(user, ['avatar'])  # Size limit
    user.save(update_fields=['avatar'])
    return user


def remove_avatar(user):
    user.avatar = None
    user.save(update_fields=['avatar'])
    return user


def check_can_manage(by, user=None, fields=()):
    """
    What staff with the user permissions cannot do unless they are superusers: give
    staff or superuser status, or change or delete a superuser.
    """
    if by.is_superuser:
        return
    if user is not None and user.is_superuser:
        raise PermissionDenied(_('Only superusers can change or delete a superuser.'))
    if {'is_staff', 'is_superuser'} & set(fields):
        raise PermissionDenied(_('Only superusers can give or take staff or superuser status.'))


@transaction.atomic
def create_user(by, *, email, name='', password=None, is_active=True, is_staff=False, is_superuser=False, request=None):
    """
    `by` creates an account for someone else (as in the admin; not a sign-up). With a
    password, they can sign in with it. Without one, they get an email inviting them
    to choose theirs (that needs the request, for the link).
    """
    check_can_manage(by, fields=[field for field, value in (('is_staff', is_staff), ('is_superuser', is_superuser)) if value])
    email = (email or '').strip().lower()  # As allauth stores them when signing up
    if email and (User.objects.filter(email__iexact=email).exists() or EmailAddress.objects.filter(email__iexact=email).exists()):
        raise ValidationError({'email': [_('A user with this email already exists.')]})
    user = User(email=email, name=(name or '').strip(), is_active=is_active, is_staff=is_staff, is_superuser=is_superuser)
    if password:
        try:
            validate_password(password, user)
        except ValidationError as error:
            raise ValidationError({'password': error.messages}) from None
        user.set_password(password)
    else:
        if request is None:
            raise ValueError('Inviting a user (no password) needs the request')
        user.set_unusable_password()
    validate_fields(user, ['email', 'name', 'is_active', 'is_staff', 'is_superuser'])
    user.save()
    EmailAddress.objects.create(user=user, email=user.email, primary=True, verified=False)
    if not password:
        send_invitation(user, invited_by=by, request=request)
    return user


def send_invitation(user, *, invited_by, request):
    """
    An email with a link to choose a password: allauth's password reset link, which
    lasts PASSWORD_RESET_TIMEOUT. Choosing it confirms the address
    (users.signals.password_reset_confirms_email).
    """
    uid = user_pk_to_url_str(user)
    key = default_token_generator.make_token(user)
    path = reverse('account_reset_password_from_key', kwargs={'uidb36': uid, 'key': key})
    get_adapter(request).send_mail('account/email/invitation', user.email, {
        'user': user,
        'invited_by': invited_by,
        'password_set_url': build_absolute_uri(request, path),
        'days': max(1, settings.PASSWORD_RESET_TIMEOUT // 86400),
    })


def update_user(by, user, **fields):
    """`by` changes someone's name, whether they are active, staff or superuser."""
    unknown = set(fields) - MANAGED_FIELDS
    if unknown:
        raise ValueError(f'Not editable fields: {sorted(unknown)}')
    check_can_manage(by, user, [field for field in fields if fields[field] != getattr(user, field)])
    if user.pk == by.pk and fields.get('is_active') is False:
        raise ValidationError({'is_active': [_('You cannot deactivate your own account.')]})
    if 'name' in fields:
        fields['name'] = (fields['name'] or '').strip()
    for name, value in fields.items():
        setattr(user, name, value)
    validate_fields(user, fields)
    user.save(update_fields=list(fields))
    return user


def delete_user(by, user):
    if user.pk == by.pk:
        raise PermissionDenied(_('You cannot delete your own account here.'))
    check_can_manage(by, user)
    user.delete()
