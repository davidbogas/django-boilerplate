from django import forms
from django.utils.translation import gettext_lazy as _

from .scopes import ACTIONS, READ_ACTIONS, grantable
from utils.tokens import DEFAULT_EXPIRATION, EXPIRATIONS


class ApiTokenForm(forms.Form):
    """
    A new token: its name, how long it lasts and what it may do. `access` picks the
    scopes at once (read only, or everything the user can do) or lets them choose.
    """

    READ = 'read'
    ALL = 'all'
    CUSTOM = 'custom'

    name = forms.CharField(
        label=_('Name'), max_length=100,
        help_text=_('To recognise it later, e.g. “MCP on my laptop”.'),
    )
    expiration = forms.TypedChoiceField(label=_('Expires after'), choices=EXPIRATIONS, coerce=int, initial=DEFAULT_EXPIRATION)
    access = forms.ChoiceField(
        label=_('Access'), widget=forms.RadioSelect, initial=READ,
        choices=[(READ, _('Read only')), (ALL, _('Everything I can do')), (CUSTOM, _('Choose'))],
    )
    scopes = forms.MultipleChoiceField(label=_('Permissions'), required=False, widget=forms.CheckboxSelectMultiple)

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.grantable = grantable(user)
        self.fields['scopes'].choices = [
            (resource.scope(action), f'{resource.label}: {ACTIONS[action]}')
            for resource, actions in self.grantable for action in actions
        ]

    def scope_groups(self):
        """[(resource, [(scope, action label, checked), ...]), ...] for the checkboxes."""
        chosen = set(self['scopes'].value() or [])
        return [
            (resource, [(resource.scope(action), ACTIONS[action], resource.scope(action) in chosen) for action in actions])
            for resource, actions in self.grantable
        ]

    def clean(self):
        cleaned = super().clean()
        access = cleaned.get('access')
        if access == self.READ:
            cleaned['scopes'] = [resource.scope(action) for resource, actions in self.grantable for action in actions if action in READ_ACTIONS]
        elif access == self.ALL:
            cleaned['scopes'] = [resource.scope(action) for resource, actions in self.grantable for action in actions]
        elif access == self.CUSTOM and not cleaned.get('scopes'):
            self.add_error('scopes', _('Choose at least one permission.'))
        return cleaned
