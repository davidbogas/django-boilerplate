"""The account's API tokens: list, make (the key is shown once) and revoke."""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from siteconfig.models import SiteConfiguration
from utils.decorators import htmx_view
from utils.htmx import add_toast, render_page

from . import services
from .forms import ApiTokenForm


def api_enabled_required(view_func):
    """While the API is off (site configuration) these pages do not exist."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not SiteConfiguration.get_solo().api_enabled:
            raise Http404
        return view_func(request, *args, **kwargs)
    return wrapper


def impersonating(request):
    """A superuser viewing the site as someone else (django-impersonate) makes no keys in their name."""
    return getattr(request.user, 'is_impersonate', False)


@login_required
@api_enabled_required
@htmx_view
def token_list(request):
    return render_page(request, 'api/tokens.html', {
        'title': _('API tokens'),
        'back_url': reverse('users:account'),
        'tokens': services.user_tokens(request.user),
        'impersonating': impersonating(request),
    })


@login_required
@api_enabled_required
@never_cache  # The answer to a valid form holds the key: never stored, not even by the service worker
@htmx_view
def token_create(request):
    if impersonating(request):
        raise PermissionDenied
    form = ApiTokenForm(request.user, request.POST or None)
    if request.method == 'POST' and form.is_valid():
        try:
            token, key = services.create_token(
                request.user, name=form.cleaned_data['name'], scopes=form.cleaned_data['scopes'],
                expires_in_days=form.cleaned_data['expiration'],
            )
        except ValidationError as error:
            form.add_error(None, error)
        else:
            return render_page(request, 'api/token_created.html', {
                'title': _('Token created'),
                'back_url': reverse('api_tokens:list'),
                'token': token,
                'key': key,
            })
    return render_page(request, 'api/token_form.html', {
        'title': _('New API token'),
        'back_url': reverse('api_tokens:list'),
        'form': form,
    })


@login_required
@api_enabled_required
@require_POST
def token_revoke(request, pk):
    if impersonating(request):
        raise PermissionDenied
    if not services.revoke_token(request.user, pk):
        raise Http404
    response = render(request, 'api/tokens.html#tokens', {'tokens': services.user_tokens(request.user)})
    return add_toast(response, _('Token revoked'))
