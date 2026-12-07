from urllib.parse import urlsplit

from django.conf import settings
from django.shortcuts import resolve_url
from django_htmx.http import HttpResponseClientRedirect


class HtmxLoginRedirectMiddleware:
    """
    An htmx request that needs a signed-in user (login_required redirects it to
    LOGIN_URL) loads the login page as a whole page, not inside #app-content.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (
            getattr(request, 'htmx', False)
            and response.status_code == 302
            and urlsplit(response['Location']).path == resolve_url(settings.LOGIN_URL)
        ):
            return HttpResponseClientRedirect(response['Location'])
        return response
