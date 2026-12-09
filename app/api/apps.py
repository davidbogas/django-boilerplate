from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class ApiConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'api'
    verbose_name = _('API')

    def ready(self):
        # Builds the API, which imports every app's api.py: their resources (scopes)
        # are registered before any token is made or checked
        from . import api  # noqa: F401
