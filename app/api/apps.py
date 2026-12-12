from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class ApiConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'api'
    verbose_name = _('API')

    def ready(self):
        from utils.tokens import Surface, register_surface

        from .scopes import all_scopes

        # Builds the API, which imports every app's api.py: their resources (scopes)
        # are registered before any token is made or checked
        from . import api  # noqa: F401

        # Its tokens are the site's one kind (utils.tokens), for /api/ only: personal
        # tokens made on the account page (no OAuth programs yet: oauth=True offers it)
        register_surface(Surface('api', _('API'), '/api/', scopes=all_scopes, enabled=api_enabled))


def api_enabled():
    from siteconfig.models import SiteConfiguration

    return SiteConfiguration.get_solo().api_enabled
