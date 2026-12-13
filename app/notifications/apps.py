from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class NotificationsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'notifications'
    verbose_name = _('Notifications')

    def ready(self):
        from . import types  # noqa: F401  Registers the notification types
        from users.services import register_account_hooks

        from .services import forget_user

        register_account_hooks(cleanup=forget_user)
