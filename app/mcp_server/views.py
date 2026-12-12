"""
The account's MCP page (personal tokens and connected programs) and the server's
protected resource metadata (RFC 9728), which tells clients how to get a token.
"""
from functools import wraps

from django.conf import settings
from django.contrib.auth.decorators import login_not_required, login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils.text import slugify
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from utils.decorators import htmx_view, machine_view
from utils.htmx import add_toast, render_page

from . import services
from .apps import mcp_enabled
from .forms import McpTokenForm
from .scopes import READ, WRITE


def mcp_enabled_required(view_func):
    """While the MCP server is off (site configuration) these pages do not exist."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not mcp_enabled():
            raise Http404
        return view_func(request, *args, **kwargs)
    return wrapper


def impersonating(request):
    """A superuser viewing the site as someone else (django-impersonate) makes no keys in their name."""
    return getattr(request.user, 'is_impersonate', False)


def page_context(request):
    return {
        'tokens': services.user_tokens(request.user),
        'apps': services.connected_apps(request.user),
        'impersonating': impersonating(request),
        'mcp_url': services.surface().resource,
        'WRITE': WRITE,
    }


@login_required
@mcp_enabled_required
@htmx_view
def token_list(request):
    return render_page(request, 'mcp_server/tokens.html', {
        'title': _('MCP tokens'),
        'back_url': reverse('users:account'),
        **page_context(request),
    })


@login_required
@mcp_enabled_required
@never_cache  # The answer to a valid form holds the key: never stored, not even by the service worker
@htmx_view
def token_create(request):
    if impersonating(request):
        raise PermissionDenied
    form = McpTokenForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        try:
            token, key = services.create_token(
                request.user, name=form.cleaned_data['name'], write=form.cleaned_data['access'] == form.WRITE,
                expires_in_days=form.cleaned_data['expiration'],
            )
        except ValidationError as error:
            form.add_error(None, error)
        else:
            return render_page(request, 'mcp_server/token_created.html', {
                'title': _('Token created'),
                'back_url': reverse('mcp_tokens:list'),
                'token': token,
                'key': key,
                'mcp_url': services.surface().resource,
                'server_name': slugify(settings.SITE_NAME) or 'app',
            })
    return render_page(request, 'mcp_server/token_form.html', {
        'title': _('New MCP token'),
        'back_url': reverse('mcp_tokens:list'),
        'form': form,
    })


@login_required
@mcp_enabled_required
@require_POST
def token_revoke(request, pk):
    if impersonating(request):
        raise PermissionDenied
    if not services.revoke_token(request.user, pk):
        raise Http404
    response = render(request, 'mcp_server/tokens.html#tokens', page_context(request))
    return add_toast(response, _('Token revoked'))


@login_required
@mcp_enabled_required
@require_POST
def app_disconnect(request):
    if impersonating(request):
        raise PermissionDenied
    if not services.disconnect_app(request.user, request.POST.get('client_id', '')):
        raise Http404
    response = render(request, 'mcp_server/tokens.html#apps', page_context(request))
    return add_toast(response, _('App disconnected'))


@login_not_required
@machine_view
@require_GET
def protected_resource(request):
    """
    RFC 9728: the MCP server's resource, the authorization server that issues its tokens
    (users/oidc.py) and its scopes. The SDK's 401 points here.
    """
    if not mcp_enabled():
        raise Http404
    response = JsonResponse({
        'resource': services.surface().resource,
        'authorization_servers': [settings.SITE_URL.rstrip('/')],
        'scopes_supported': [READ, WRITE],
        'bearer_methods_supported': ['header'],
        'resource_name': settings.SITE_NAME,
    })
    response['Access-Control-Allow-Origin'] = '*'
    return response
