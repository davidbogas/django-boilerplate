from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class McpServerConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'mcp_server'
    verbose_name = _('MCP server')

    def ready(self):
        from django.utils.module_loading import autodiscover_modules

        from utils.tokens import Surface, register_surface

        from .scopes import READ, scope_choices

        # Every app's mcp.py: their tools, resources and prompts (registry.py)
        autodiscover_modules('mcp')
        # Its tokens are the site's one kind (utils.tokens), for /mcp only: personal
        # tokens made on the account page, and programs connected with OAuth
        register_surface(Surface(
            'mcp', _('AI assistants (MCP)'), '/mcp', scopes=scope_choices, oauth=True,
            enabled=mcp_enabled, default_scopes=lambda: [READ],
        ))


def mcp_enabled():
    from siteconfig.models import SiteConfiguration

    return SiteConfiguration.get_solo().mcp_enabled
