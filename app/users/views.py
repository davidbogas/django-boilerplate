from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from utils.decorators import htmx_view
from utils.htmx import add_toast, render_page
from utils.urls import safe_url

from .adapter import ONBOARDING_SESSION_KEY
from .forms import AvatarForm, NameForm, PreferencesForm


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
    if request.method == 'POST' and form.is_valid():
        form.save()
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
    if not form.is_valid():
        request.user.refresh_from_db(fields=['name'])
        return render(request, 'users/account.html#name', {'name_form': form})
    form.save()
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
    if not form.is_valid():
        request.user.refresh_from_db(fields=list(form.fields))
        return render(request, 'users/account.html#preferences', {'preferences_form': form})
    form.save()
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
        request.user.avatar = None
        request.user.save(update_fields=['avatar'])
        message = _('Avatar removed')
    else:
        form = AvatarForm(request.POST, request.FILES, instance=request.user)
        if not form.is_valid():
            # The rejected file is already on the instance (request.user): show the saved avatar
            request.user.refresh_from_db(fields=['avatar'])
            return render(request, 'users/account.html#avatar', {'avatar_form': form})
        form.save()
        message = _('Avatar updated')
    # The welcome step has no header
    swap_header = (request.htmx.current_url_abs_path or '').split('?')[0] != reverse('users:welcome')
    response = render(request, 'users/account.html#avatar', {'avatar_form': AvatarForm(), 'swap_header': swap_header})
    return add_toast(response, message)
