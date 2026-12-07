from django import forms
from django.conf import settings
from django.utils.translation import gettext_lazy as _

from .models import User


class AvatarForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ['avatar']
        widgets = {'avatar': forms.FileInput(attrs={'accept': 'image/*'})}


class NameForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ['name']
        widgets = {'name': forms.TextInput(attrs={'autocomplete': 'nickname', 'placeholder': _('e.g. Alex')})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['name'].required = True


class PreferencesForm(forms.ModelForm):
    """Saved as soon as a value changes (account page). Language only with more than one."""

    class Meta:
        model = User
        fields = ['theme', 'language']
        widgets = {'theme': forms.Select(attrs={'data-theme-select': ''})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if len(settings.LANGUAGES) > 1:
            self.fields['language'] = forms.ChoiceField(
                label=_('Language'), required=False,
                choices=[('', _('Same as device')), *settings.LANGUAGES],
            )
        else:
            del self.fields['language']
