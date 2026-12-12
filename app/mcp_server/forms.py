from django import forms
from django.utils.translation import gettext_lazy as _

from utils.tokens import DEFAULT_EXPIRATION, EXPIRATIONS


class McpTokenForm(forms.Form):
    """A new personal MCP token: its name, how long it lasts and whether it may change data."""

    READ = 'read'
    WRITE = 'write'

    name = forms.CharField(
        label=_('Name'), max_length=100,
        help_text=_('To recognise it later, e.g. “Assistant on my laptop”.'),
    )
    expiration = forms.TypedChoiceField(label=_('Expires after'), choices=EXPIRATIONS, coerce=int, initial=DEFAULT_EXPIRATION)
    access = forms.ChoiceField(
        label=_('Access'), widget=forms.RadioSelect, initial=READ,
        choices=[(READ, _('Read only')), (WRITE, _('Read and change'))],
    )
