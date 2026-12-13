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


class DeleteAccountForm(forms.Form):
    """Deleting the account (users.views.delete) asks for the password again."""

    password = forms.CharField(label=_('Password'), widget=forms.PasswordInput(attrs={'autocomplete': 'current-password'}))

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_password(self):
        password = self.cleaned_data['password']
        if not self.user.check_password(password):
            raise forms.ValidationError(_('The password is not correct.'))
        return password
