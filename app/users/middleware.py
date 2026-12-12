from urllib.parse import urlencode

from django.shortcuts import redirect
from django.urls import reverse
from django.utils import translation
from django_htmx.http import HttpResponseClientRedirect

from .adapter import ONBOARDING_SESSION_KEY
from .oidc import MACHINE_VIEWS


class OnboardingMiddleware:
    """
    Right after signing up, the app's pages send the user to the welcome step
    (name and photo), remembering where they were going.

    Views that stay reachable meanwhile, by the start of their name
    ('namespace:url_name'): accounts (allauth's account_*), the admin, the welcome
    step itself and its avatar upload, the PWA's files (a redirect would break
    the service worker) and the API (a program, not a person). Views without a name
    (static files) too.
    """

    EXEMPT = ('account_', 'admin:', 'users:welcome', 'users:avatar', 'home:healthz',
              'home:manifest', 'home:service_worker', 'home:offline', 'email_preview', 'django-browser-reload:', 'silk:',
              'api:') + MACHINE_VIEWS

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        match = request.resolver_match
        if not match.url_name or match.view_name.startswith(self.EXEMPT) or getattr(view_func, 'machine_view', False):
            return None
        if not request.user.is_authenticated or not request.session.get(ONBOARDING_SESSION_KEY):
            return None

        url = f"{reverse('users:welcome')}?{urlencode({'next': request.get_full_path()})}"
        if request.htmx:
            return HttpResponseClientRedirect(url)
        return redirect(url)


class UserLanguageMiddleware:
    """
    The language chosen in the account, if any. Runs after LocaleMiddleware (the
    browser's language) and only overrides it for users who chose one. For the
    others it remembers the browser's (User.browser_language), for what is sent
    without a request; not while a superuser views the site as them (django-impersonate).
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated:
            if user.language:
                translation.activate(user.language)
                request.LANGUAGE_CODE = user.language
            elif not getattr(user, 'is_impersonate', False):
                detected = translation.get_language()
                if detected and detected != user.browser_language:
                    user._meta.model.objects.filter(pk=user.pk).update(browser_language=detected)
                    user.browser_language = detected
        return self.get_response(request)
