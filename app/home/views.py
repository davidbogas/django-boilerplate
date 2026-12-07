import functools
import hashlib
import json
import re
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders
from django.db import DatabaseError, connection
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.template.loader import get_template, render_to_string
from django.templatetags.static import static
from django.utils import translation
from django.views.decorators.cache import never_cache
from tailwind import get_config as tailwind_config

from utils.decorators import htmx_view
from utils.htmx import render_page

# Static files every page needs (base.html), stored when the service worker installs.
# A test checks that the offline page uses no other one.
PRECACHE_STATIC = [
    'css/style.css',
    tailwind_config('TAILWIND_CSS_PATH'),
    'js/htmx.min.js',
    'js/hx-ws.js',
    'js/notyf.min.js',
    'js/scripts.js',
    'js/flyonui.js',
    'images/favicon.svg',
    'fonts/inter-latin-wght-normal.woff2',
]


@htmx_view
def home(request):
    """
    The app's home for signed-in users. Everyone else gets the landing page, a
    website page outside the app shell (templates/site/base.html).
    """
    if not request.user.is_authenticated:
        if request.htmx:
            # A navigation inside the app (e.g. the session expired meanwhile): a whole page load
            return HttpResponse(headers={'HX-Redirect': request.get_full_path()})
        return render(request, 'home/landing.html')
    return render_page(request, 'home/home.html')


@never_cache
def healthz(request):
    """
    The app is up and can reach its database. Polled by the maintenance page
    (compose/nginx/errors/maintenance.html) to reload once the app is back.
    """
    try:
        connection.ensure_connection()
    except DatabaseError:
        return HttpResponse('unavailable', status=503, content_type='text/plain')
    return HttpResponse('ok', content_type='text/plain')


def manifest(request):
    """Web app manifest, from settings.PWA, in the request's language."""
    pwa = settings.PWA
    data = {
        'id': pwa['start_url'],
        'name': pwa['name'],
        'short_name': pwa['short_name'],
        'start_url': pwa['start_url'],
        'scope': pwa['scope'],
        'display': pwa['display'],
        'orientation': pwa['orientation'],
        'background_color': pwa['background_color'],
        'theme_color': pwa['theme_color'],
        'lang': translation.get_language(),
        'dir': 'rtl' if translation.get_language_bidi() else 'ltr',
        'categories': pwa['categories'],
        # Made by the generate_pwa_icons command
        'icons': [
            {
                'src': static(f'images/icons/{name}-{size}x{size}.png'),
                'sizes': f'{size}x{size}',
                'type': 'image/png',
                'purpose': purpose,
            }
            for purpose, name in (('any', 'icon'), ('maskable', 'icon-maskable'), ('monochrome', 'icon-monochrome'))
            for size in pwa['icon_sizes']
        ],
    }
    if pwa['description']:
        data['description'] = pwa['description']
    return JsonResponse(data, content_type='application/manifest+json')


def offline_page():
    """
    Shown by the service worker for pages it has no copy of. Rendered without the
    request, like 500.html: it is stored once and must not carry the user's data.
    """
    return render_to_string('home/offline.html')


def offline(request):
    return HttpResponse(offline_page())


def service_worker_version():
    """Changes whenever the service worker, the offline page or a precached file changes."""
    digest = hashlib.sha256(Path(get_template('home/serviceworker.js').origin.name).read_bytes())
    with translation.override(settings.LANGUAGE_CODE):
        # Without the ?v=<time> that django-tailwind adds to the CSS in DEBUG
        digest.update(re.sub(r'\?v=\d+', '', offline_page()).encode())
    for path in PRECACHE_STATIC:
        digest.update(static(path).encode())
        digest.update(Path(finders.find(path)).read_bytes())
    return digest.hexdigest()[:12]


# The files cannot change while the app runs in production
cached_service_worker_version = functools.cache(service_worker_version)


def service_worker(request):
    """Served from the site's root, so that it controls every page."""
    context = {
        'version': service_worker_version() if settings.DEBUG else cached_service_worker_version(),
        'debug': settings.DEBUG,
        'precache': json.dumps([static(path) for path in PRECACHE_STATIC]),
        'static_url': settings.STATIC_URL,
        'media_url': settings.MEDIA_URL,
        'site_name': settings.PWA['name'],
        'icon_url': static('images/icons/icon-192x192.png'),
        'badge_url': static('images/icons/icon-monochrome-192x192.png'),
    }
    response = render(request, 'home/serviceworker.js', context, content_type='application/javascript')
    response['Service-Worker-Allowed'] = '/'
    response['Cache-Control'] = 'no-cache'
    return response
