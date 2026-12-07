from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from utils.decorators import htmx_view
from utils.htmx import add_toast, render_page

from .forms import AvatarForm


@login_required
@htmx_view
def account(request):
    return render_page(request, 'users/account.html', {'title': _('Account'), 'avatar_form': AvatarForm()})


@login_required
@require_POST
def avatar(request):
    """Change or remove the avatar; answers the avatar section and the header's user menu."""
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
    response = render(request, 'users/account.html#avatar', {'avatar_form': AvatarForm(), 'swap_header': True})
    return add_toast(response, message)
