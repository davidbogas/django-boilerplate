from django import forms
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
    """Saved as soon as a value changes (account page)."""

    class Meta:
        model = User
        fields = ['theme']
        widgets = {'theme': forms.Select(attrs={'data-theme-select': ''})}
