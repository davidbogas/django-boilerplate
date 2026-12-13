import hashlib

from django.conf import settings
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.utils.translation import gettext_lazy as _

from utils.files import delete_files_on_change
from utils.images import MAX_UPLOAD_BYTES, OptimizedImageField
from utils.validators import MaxFileSizeValidator
from ws.realtime import refresh_on_change


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError(_('The email cannot be blank'))
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)

        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    class Theme(models.TextChoices):
        SYSTEM = 'system', _('Same as device')
        LIGHT = 'light', _('Light')
        DARK = 'dark', _('Dark')

    email = models.EmailField(unique=True)
    # How others see the user (asked right after signing up: users.views.welcome)
    name = models.CharField(_('Name'), max_length=50, blank=True)
    # Square, 512 px, WebP (utils/images.py); the old file is deleted when it changes
    avatar = OptimizedImageField(
        _('Avatar'), upload_to='avatars/', blank=True, max_size=512, crop=True,
        validators=[MaxFileSizeValidator(MAX_UPLOAD_BYTES)],
    )

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []

    objects = UserManager()

    def save(self, *args, **kwargs):
        if not self.username:
            self.username = f'User{self.generate_hash()}'
        super().save(*args, **kwargs)

    def generate_hash(self):
        user_data = f'{self.id}-{self.email}'

        hash_object = hashlib.sha256(user_data.encode())
        hash_hex = hash_object.hexdigest()

        return hash_hex[:8]

    theme = models.CharField(_('Theme'), max_length=10, choices=Theme.choices, default=Theme.SYSTEM)
    # A code from settings.LANGUAGES, or empty to follow the browser (no choices here:
    # adding a language needs no migration)
    language = models.CharField(_('Language'), max_length=10, blank=True)
    # Last language seen from the browser, for what is sent without a request (emails,
    # notifications) to users who follow the browser
    browser_language = models.CharField(max_length=10, blank=True, editable=False)
    # When the user deleted the account: the row stays, anonymized, so what others
    # keep that points to it still adds up (services.delete_account)
    deleted_at = models.DateTimeField(_('Deleted'), null=True, blank=True, editable=False)

    @property
    def notification_language(self):
        """Language for emails and notifications sent without a request."""
        return self.language or self.browser_language or settings.LANGUAGE_CODE

    @property
    def display_name(self):
        """The name, or the first part of the email until there is one."""
        if self.deleted_at:
            return str(_('Deleted user'))
        return self.name or self.email.split('@')[0]

    def __str__(self):
        return str(_('Deleted user')) if self.deleted_at else self.email


delete_files_on_change(User, 'avatar')
# The user's pages that show the account (the home page's card) follow its changes
refresh_on_change(User, 'account', users=lambda user: [user.pk])
