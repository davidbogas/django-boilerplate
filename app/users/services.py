"""
What can be done with accounts, for the web views and the API alike (see "API" in
CLAUDE.md). Rules live here, not in the views: invalid values raise
ValidationError by field, actions not allowed raise PermissionDenied.

The user's own account: update_account(), set_avatar(), remove_avatar(),
delete_account() (with the other apps' hooks: register_account_hooks()).
Other people's (the API's `users`, for those with the Django permissions):
create_user(), update_user(), delete_user().
"""
from allauth.account.adapter import get_adapter
from allauth.account.forms import default_token_generator
from allauth.account.models import EmailAddress
from allauth.account.utils import user_pk_to_url_str
from allauth.idp.oidc.models import Client as OAuthClient, Token as OAuthToken
from allauth.utils import build_absolute_uri
from django import forms
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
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
    if user.deleted_at:
        raise ValidationError(_('This account has been deleted.'))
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
    delete_account(user)


# Deleting an account. Other apps say what stops it and clean up what is theirs,
# registered in their AppConfig.ready(), so this app imports none of them.
ACCOUNT_HOOKS = []


def register_account_hooks(blockers=None, cleanup=None):
    """
    blockers(user) -> texts of what must be settled first (shown on the delete page;
    any text stops the deletion); cleanup(user) runs inside delete_account()'s
    transaction, before the account is anonymized.
    """
    ACCOUNT_HOOKS.append((blockers, cleanup))


def account_blockers(user):
    """What stops the user from deleting their account, as texts to show them."""
    return [text for blockers, _cleanup in ACCOUNT_HOOKS if blockers for text in blockers(user)]


@transaction.atomic
def delete_account(user):
    """
    Delete an account: the row stays, anonymized, so what other people keep that
    points to it still adds up (it shows as "Deleted user"). Everything that is only
    the user's goes: their tokens and OAuth programs, email addresses, groups and
    permissions, photo, and what the other apps clean up. They cannot sign in again
    and every session of theirs ends (the password changes). Already deleted: nothing.
    """
    if user.deleted_at:
        return user
    blockers = account_blockers(user)
    if blockers:
        raise ValidationError(blockers)
    if user.is_superuser and not User.objects.filter(is_superuser=True, is_active=True).exclude(pk=user.pk).exists():
        raise ValidationError(_('The last superuser cannot be deleted.'))
    for _blockers, cleanup in ACCOUNT_HOOKS:
        if cleanup:
            cleanup(user)
    OAuthToken.objects.filter(user=user).delete()  # Personal tokens and programs' tokens alike
    OAuthClient.objects.filter(owner=user).delete()
    EmailAddress.objects.filter(user=user).delete()
    user.groups.clear()
    user.user_permissions.clear()
    user.avatar = None  # The file goes once the transaction commits (delete_files_on_change)
    user.name = user.first_name = user.last_name = ''
    user.language = user.browser_language = ''
    user.email = f'deleted-{user.pk}@deleted.invalid'
    user.set_unusable_password()
    user.is_active = user.is_staff = user.is_superuser = False
    user.deleted_at = timezone.now()
    user.save()
    return user
