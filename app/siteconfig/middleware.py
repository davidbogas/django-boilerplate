from django.shortcuts import render

from users.oidc import MACHINE_VIEWS

from .models import SiteConfiguration


class MaintenanceModeMiddleware:
    """
    While the site configuration's maintenance mode is on, everyone but staff gets
    the maintenance page (503). Still reachable, by the start of their name: the
    admin and signing in and out (for staff), /healthz/, the PWA's files and dev tools.
    The API answers its own 503, in JSON, once it knows who calls (api/auth.py).
    """

    EXEMPT = ('admin:', 'account_login', 'account_logout', 'home:healthz', 'home:manifest', 'home:service_worker',
              'home:offline', 'django-browser-reload:', 'silk:', 'api:') + MACHINE_VIEWS

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        match = request.resolver_match
        if not match.url_name or match.view_name.startswith(self.EXEMPT) or getattr(view_func, 'machine_view', False) or request.user.is_staff:
            return None
        config = SiteConfiguration.get_solo()
        if not config.maintenance_mode:
            return None
        # An error status: htmx does not swap it and scripts.js loads the whole page instead
        response = render(request, 'siteconfig/maintenance.html', {'message': config.maintenance_message}, status=503)
        response['Retry-After'] = '600'
        # A state, not a failure: Django logs every 5xx as an error, which emails ADMINS
        # (LOGGING's mail_admins) on every request while it lasts
        response._has_been_logged = True
        return response
