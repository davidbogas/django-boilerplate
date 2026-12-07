from urllib.parse import urlencode

from django.shortcuts import redirect
from django.urls import reverse
from django_htmx.http import HttpResponseClientRedirect

from .adapter import ONBOARDING_SESSION_KEY


class OnboardingMiddleware:
    """
    Right after signing up, the app's pages send the user to the welcome step
    (name and photo), remembering where they were going.

    Views that stay reachable meanwhile, by the start of their name
    ('namespace:url_name'): accounts (allauth's account_*), the admin, the welcome
    step itself and its avatar upload. Views without a name (static files) too.
    """

    EXEMPT = ('account_', 'admin:', 'users:welcome', 'users:avatar', 'home:healthz', 'email_preview', 'django-browser-reload:')

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        match = request.resolver_match
        if not match.url_name or match.view_name.startswith(self.EXEMPT):
            return None
        if not request.user.is_authenticated or not request.session.get(ONBOARDING_SESSION_KEY):
            return None

        url = f"{reverse('users:welcome')}?{urlencode({'next': request.get_full_path()})}"
        if request.htmx:
            return HttpResponseClientRedirect(url)
        return redirect(url)
