from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from utils.decorators import htmx_view
from utils.htmx import add_toast, render_page
from utils.urls import safe_url

from . import services
from .adapter import ONBOARDING_SESSION_KEY
from .forms import AvatarForm, DeleteAccountForm, NameForm, PreferencesForm


def save_with(form, service, *args, **kwargs):
    """
    Run a service (users/services.py) with a valid form's data. Its ValidationError
    goes to the form's fields, as if the form had found it (errors about a field the
    form does not show go above it). Returns whether it worked.
    """
    try:
        service(*args, **kwargs)
    except ValidationError as error:
        if not hasattr(error, 'error_dict'):
            form.add_error(None, error)
        for field, messages in getattr(error, 'error_dict', {}).items():
            form.add_error(field if field in form.fields else None, messages)
        return False
    return True


@login_required
@htmx_view
def account(request):
    return render_page(request, 'users/account.html', {
        'title': _('Account'),
        'avatar_form': AvatarForm(),
        'name_form': NameForm(instance=request.user),
        'preferences_form': PreferencesForm(instance=request.user),
    })


@login_required
def welcome(request):
    """Second step of signing up: name and photo, then on to where the user was going."""
    next_url = safe_url(request, request.POST.get('next') or request.GET.get('next'), default=reverse('home:home'))
    form = NameForm(request.POST or None, instance=request.user)
    if request.method == 'POST' and form.is_valid() and save_with(form, services.update_account, request.user, name=form.cleaned_data['name']):
        request.session.pop(ONBOARDING_SESSION_KEY, None)
        return redirect(next_url)
    return render(request, 'users/welcome.html', {
        'form': form,
        'avatar_form': AvatarForm(),
        'next': next_url,
        'email_sent': settings.ACCOUNT_EMAIL_VERIFICATION != 'none',
    })


@login_required
@require_POST
def name(request):
    form = NameForm(request.POST, instance=request.user)
    if not (form.is_valid() and save_with(form, services.update_account, request.user, name=form.cleaned_data['name'])):
        request.user.refresh_from_db(fields=['name'])
        return render(request, 'users/account.html#name', {'name_form': form})
    response = render(request, 'users/account.html#name', {'name_form': NameForm(instance=request.user), 'swap_header': True})
    return add_toast(response, _('Name saved'))


@login_required
@require_POST
def preferences(request):
    """
    Theme (applied at once by scripts.js when it changes, saved here) and language
    (a whole reload, so every text changes).
    """
    previous_language = request.user.language
    form = PreferencesForm(request.POST, instance=request.user)
    if not (form.is_valid() and save_with(form, services.update_account, request.user, **form.cleaned_data)):
        request.user.refresh_from_db(fields=list(form.fields))
        return render(request, 'users/account.html#preferences', {'preferences_form': form})
    if request.user.language != previous_language:
        response = HttpResponse(status=204)
        response['HX-Refresh'] = 'true'
        return response
    return render(request, 'users/account.html#preferences', {'preferences_form': form})


@login_required
@require_POST
def avatar(request):
    """Change or remove the avatar; answers the avatar section (and the header's user menu)."""
    if 'remove' in request.POST:
        services.remove_avatar(request.user)
        message = _('Avatar removed')
    else:
        form = AvatarForm(request.POST, request.FILES, instance=request.user)
        if not (form.is_valid() and save_with(form, services.set_avatar, request.user, form.cleaned_data['avatar'])):
            # The rejected file is already on the instance (request.user): show the saved avatar
            request.user.refresh_from_db(fields=['avatar'])
            return render(request, 'users/account.html#avatar', {'avatar_form': form})
        message = _('Avatar updated')
    # The welcome step has no header
    swap_header = (request.htmx.current_url_abs_path or '').split('?')[0] != reverse('users:welcome')
    response = render(request, 'users/account.html#avatar', {'avatar_form': AvatarForm(), 'swap_header': swap_header})
    return add_toast(response, message)


@login_required
@htmx_view
def delete(request):
    """
    The user deletes their account (services.delete_account), confirming with their
    password; then they are signed out and land on the sign in page. Not while a
    superuser views the site as them.
    """
    if getattr(request.user, 'is_impersonate', False):
        raise PermissionDenied
    form = DeleteAccountForm(request.user, request.POST or None)
    if request.method == 'POST' and form.is_valid() and save_with(form, services.delete_account, request.user):
        logout(request)
        messages.success(request, _('Your account has been deleted.'))
        if not request.htmx:
            return redirect('account_login')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = reverse('account_login')  # A whole page load: nothing of the session stays
        return response
    return render_page(request, 'users/delete.html', {
        'title': _('Delete account'),
        'back_url': reverse('users:account'),
        'form': form,
        'blockers': services.account_blockers(request.user),
    })
