from functools import wraps

from django.utils.cache import patch_vary_headers


def htmx_view(view_func):
    """
    For views that answer a full page or a partial depending on HTMX headers
    (utils.htmx.render_page): tell caches the response varies with them.
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        response = view_func(request, *args, **kwargs)
        patch_vary_headers(response, ['HX-Request', 'HX-Target'])
        return response
    return wrapper


def machine_view(view_func):
    """
    For views that answer programs, not people (JSON metadata, endpoints of the API or
    the MCP server…): they never get the maintenance page nor the onboarding step
    (siteconfig and users middlewares).
    """
    view_func.machine_view = True
    return view_func
