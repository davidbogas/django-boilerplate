from django.db import models
from django.utils.translation import gettext_lazy as _
from solo.models import SingletonModel


class SiteConfiguration(SingletonModel):
    """
    What staff change in the admin while the site runs, without a deploy. Read it
    with SiteConfiguration.get_solo() (cached, see SOLO_CACHE). Fixed settings
    (the site's name, keys, servers) stay in settings.py.
    """

    maintenance_mode = models.BooleanField(
        _('Maintenance mode'), default=False,
        help_text=_('Only staff can use the site; everyone else sees the maintenance page.'),
    )
    maintenance_message = models.TextField(
        _('Maintenance message'), blank=True,
        help_text=_('Shown on the maintenance page. Empty: a general text.'),
    )
    signups_open = models.BooleanField(_('Sign-ups open'), default=True, help_text=_('New people can create an account.'))
    send_emails = models.BooleanField(
        _('Send emails'), default=True,
        help_text=_('Off: emails are only written to the logs (the console), not sent.'),
    )
    api_enabled = models.BooleanField(
        _('Enable API'), default=False,
        help_text=_('Users can create API tokens, and the API at /api/v1/ answers. Off: it answers 503 to everyone '
                    'and tokens are kept for when it is turned on again.'),
    )
    mcp_enabled = models.BooleanField(
        _('Enable MCP'), default=False,
        help_text=_('AI assistants can connect to /mcp, and users can create MCP tokens. Off: it answers 503 to everyone, '
                    'no assistant can connect, and tokens are kept for when it is turned on again.'),
    )

    class Meta:
        verbose_name = _('Site configuration')

    def __str__(self):
        return str(_('Site configuration'))
