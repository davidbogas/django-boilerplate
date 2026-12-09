from django.utils.translation import gettext as _

from siteconfig.models import SiteConfiguration

from .errors import error_response

API_PREFIX = '/api/'


class ApiMiddleware:
    """
    Requests to /api/: 503 while the site configuration has the API off (docs and
    schema too). The URLs that do not exist answer JSON like the rest of the API.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith(API_PREFIX):
            return self.get_response(request)
        if not SiteConfiguration.get_solo().api_enabled:
            return error_response(503, 'api_disabled', _('The API is turned off.'))
        response = self.get_response(request)
        if response.status_code in (404, 405) and not response.get('Content-Type', '').startswith('application/json'):
            if response.status_code == 404:
                return error_response(404, 'not_found', _('Not found.'))
            allowed = response.get('Allow')
            response = error_response(405, 'method_not_allowed', _('This method is not allowed here.'))
            if allowed:
                response['Allow'] = allowed
        return response
