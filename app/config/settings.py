import sys
from importlib.util import find_spec
from pathlib import Path
from urllib.parse import urlsplit

from celery.schedules import crontab
from decouple import Csv, config
from django.templatetags.static import static

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = config('SECRET_KEY')
DEBUG = config('DEBUG', default=False, cast=bool)
TESTING = len(sys.argv) > 1 and sys.argv[1] == 'test'  # See the end of the file
ON_PRODUCTION = config('ON_PRODUCTION', default=False, cast=bool)

# Comma-separated, e.g. example.com,www.example.com
ALLOWED_HOSTS = config('ALLOWED_HOSTS', cast=Csv())

# Public URL of the site, for links built outside a request (emails and push sent by Celery)
SITE_URL = config('SITE_URL', default='http://localhost:8000/')

# Origins allowed to send POST requests over HTTPS (e.g. https://example.com).
# An origin has no path, not even a trailing slash.
CSRF_TRUSTED_ORIGINS = config('CSRF_TRUSTED_ORIGINS', cast=Csv(), default=SITE_URL.rstrip('/'))

# Production runs behind nginx (and possibly a TLS-terminating proxy in front of it):
# trust X-Forwarded-Proto to know the original request was HTTPS.
if ON_PRODUCTION:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    # Usually done by the proxy; enable here only if it is not
    SECURE_SSL_REDIRECT = config('SECURE_SSL_REDIRECT', default=False, cast=bool)
    # Enable (e.g. 31536000) once HTTPS works everywhere: browsers remember it
    SECURE_HSTS_SECONDS = config('SECURE_HSTS_SECONDS', default=0, cast=int)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = config('SECURE_HSTS_INCLUDE_SUBDOMAINS', default=False, cast=bool)


# The site's name, shown in page titles, the admin, emails and the PWA manifest
SITE_NAME = 'App Name'

# Page background (base-100) of each FlyonUI theme, for the browser's bars (theme-color)
THEME_COLORS = {'light': '#ffffff', 'dark': '#332e3c'}

# Web Push notifications (notifications app): off while the keys are empty.
# Make them with: python manage.py generate_vapid_keys
VAPID_PUBLIC_KEY = config('VAPID_PUBLIC_KEY', default='')
VAPID_PRIVATE_KEY = config('VAPID_PRIVATE_KEY', default='')
VAPID_SUBJECT = config('VAPID_SUBJECT', default='mailto:admin@example.com')

# Installable app (PWA): manifest from home.views.manifest, service worker from
# home/templates/home/serviceworker.js. The icons are in static/images/icons/, made
# with: python manage.py generate_pwa_icons <square png>
PWA = {
    'name': SITE_NAME,
    'short_name': SITE_NAME,
    # One sentence for install dialogs and app stores (gettext_lazy to translate it)
    'description': '',
    'start_url': '/',
    'scope': '/',
    'display': 'standalone',
    'orientation': 'any',
    # Splash screen and title bar until the page sets its own theme-color
    'background_color': THEME_COLORS['light'],
    'theme_color': THEME_COLORS['light'],
    # Hint for stores and launchers that group apps (most ignore it)
    'categories': ['productivity'],
    # Browsers need 192 and 512; emails use the 192 one as their logo
    'icon_sizes': [192, 512],
}


# Application definition

INSTALLED_APPS = [
    'daphne',
    # Unfold
    'unfold',
    'unfold.contrib.filters',
    'unfold.contrib.forms',
    'unfold.contrib.inlines',
    'unfold.contrib.import_export',
    'unfold.contrib.simple_history',
    # Django
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
    'channels',
    'impersonate',  # Before the apps: users/admin.py restyles its admin
    # My apps
    'home',
    'ws',
    'users',
    'notifications',
    'siteconfig',
    'api',
    'mcp_server',
    'theme',
    # Third party apps
    'tailwind',
    'django_cotton',
    'django_htmx',
    'allauth',
    'allauth.account',
    'allauth.idp.oidc',  # OAuth 2.1 provider: "Tokens and OAuth" in CLAUDE.md
    'solo',
    'ninja',  # Serves the API docs' Swagger UI from static files, not from a CDN
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.locale.LocaleMiddleware',  # The browser's language (Accept-Language)
    'django.middleware.common.CommonMiddleware',
    'api.middleware.ApiMiddleware',  # /api/: off unless the site configuration turns it on; JSON errors
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'django_htmx.middleware.HtmxMiddleware',
    'utils.middleware.HtmxLoginRedirectMiddleware',
    'allauth.account.middleware.AccountMiddleware',
    'impersonate.middleware.ImpersonateMiddleware',  # A superuser viewing the site as another user
    'users.middleware.UserLanguageMiddleware',  # Or the one chosen in the account
    'siteconfig.middleware.MaintenanceModeMiddleware',
    'users.middleware.OnboardingMiddleware',
    'simple_history.middleware.HistoryRequestMiddleware',
]

if DEBUG:
    INSTALLED_APPS.append('django_browser_reload')
    MIDDLEWARE.append('django_browser_reload.middleware.BrowserReloadMiddleware')

# django-silk (requirements/dev.txt): every request with its SQL queries and timings at
# /__silk__/, for staff. Development only, and not in tests.
SILK = DEBUG and not TESTING and find_spec('silk') is not None
if SILK:
    INSTALLED_APPS.append('silk')
    MIDDLEWARE.insert(1, 'silk.middleware.SilkyMiddleware')  # Early: it times the rest
    SILKY_AUTHENTICATION = True
    SILKY_AUTHORISATION = True  # Staff only
    # Not the browser reload stream, files, nor silk itself
    # Nor the page that shows a new API token, which would stay in the stored response
    SILKY_INTERCEPT_FUNC = lambda request: not request.path.startswith(
        ('/__reload__/', '/__silk__/', '/static/', '/media/', '/account/api-tokens/new/'))
    SILKY_MAX_REQUEST_BODY_SIZE = SILKY_MAX_RESPONSE_BODY_SIZE = 64 * 1024  # Bytes: uploads are not stored
    SILKY_MAX_RECORDED_REQUESTS = 5000  # The oldest are deleted

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'notifications.context_processors.notifications',
                'siteconfig.context_processors.site_config',
                'utils.context_processors.htmx',
            ],
            'libraries': {
                'custom_tags': 'templatetags.custom_tags',
            },
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'


# Database

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': config('POSTGRES_DB'),
        'USER': config('POSTGRES_USER'),
        'PASSWORD': config('POSTGRES_PASSWORD'),
        'HOST': config('POSTGRES_HOST'),
        'PORT': config('POSTGRES_PORT'),
    }
}

# Redis: one server, one database per use. The cache must not share a database with
# Celery or Channels, because cache.clear() empties its whole database (FLUSHDB).

REDIS_URL = config('REDIS_URL', default='redis://redis:6379').rstrip('/')

# Cache

CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.redis.RedisCache',
        'LOCATION': f'{REDIS_URL}/1',
    }
}

# SiteConfiguration.get_solo() (siteconfig app) is read from the cache; saving it updates the cache
SOLO_CACHE = 'default'

# django-impersonate: superusers view the site as another user (not as other superusers)
# from the admin's user list; /admin/ stays their own session. Every session is logged.
IMPERSONATE = {
    'REQUIRE_SUPERUSER': True,
    'USE_HTTP_REFERER': True,  # Back to the page where it started when it stops
    # These stay the superuser's own session (the API acts only as whoever signs in to it)
    'URI_EXCLUSIONS': [r'^admin/', r'^__silk__/', r'^api/'],
}

# Password validation

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# AUTH User model

AUTH_USER_MODEL = 'users.User'

AUTHENTICATION_BACKENDS = [
    'django.contrib.auth.backends.ModelBackend',
    'allauth.account.auth_backends.AuthenticationBackend',
]

LOGIN_URL = 'account_login'
LOGIN_REDIRECT_URL = 'home:home'

# Allauth: email-only accounts (User.username is filled in automatically on save)

ACCOUNT_LOGIN_METHODS = {'email'}
ACCOUNT_SIGNUP_FIELDS = ['email*', 'password1*', 'password2*']
ACCOUNT_USER_MODEL_USERNAME_FIELD = None
ACCOUNT_ADAPTER = 'users.adapter.AccountAdapter'  # Renders emails in the request, sends them with Celery
# none, optional or mandatory (no sign in until the address is confirmed)
ACCOUNT_EMAIL_VERIFICATION = config('ACCOUNT_EMAIL_VERIFICATION', default='optional')
ACCOUNT_EMAIL_SUBJECT_PREFIX = f'[{SITE_NAME}] '
ACCOUNT_LOGOUT_REDIRECT_URL = 'home:home'
ACCOUNT_LOGIN_ON_PASSWORD_RESET = True
ACCOUNT_CHANGE_EMAIL = True  # One email per account: 'change' instead of 'add'
# Scheme of the links in emails (TLS may end before nginx, so the request cannot tell)
ACCOUNT_DEFAULT_HTTP_PROTOCOL = urlsplit(SITE_URL).scheme or 'http'

# OAuth 2.1 provider (allauth.idp.oidc, users/oidc.py; "Tokens and OAuth" in CLAUDE.md):
# programs connect to the surfaces that offer it (the MCP server) with "Sign in and
# allow". Every surface's tokens, personal or not, are its Token rows (utils/tokens.py).
IDP_OIDC_ADAPTER = 'users.oidc.OIDCAdapter'
# RSA key that signs ID tokens and is published in the JWKS (no surface asks for ID tokens
# today). Make one with: openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048
# (in .env on one line, with \n for the line breaks). Unset: a new key per process.
IDP_OIDC_PRIVATE_KEY = config('IDP_OIDC_PRIVATE_KEY', default='').replace('\\n', '\n')
if not IDP_OIDC_PRIVATE_KEY:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    IDP_OIDC_PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ).decode()
IDP_OIDC_ACCESS_TOKEN_EXPIRES_IN = 60 * 60  # Seconds; programs renew them with their refresh token
IDP_OIDC_REFRESH_TOKEN_EXPIRES_IN = 90 * 24 * 60 * 60  # A program unused this long must be allowed again
# Any program may register itself (RFC 7591): local AI clients have no public URL to identify them
IDP_OIDC_DCR_ENABLED = True
IDP_OIDC_DCR_REQUIRES_INITIAL_ACCESS_TOKEN = False
# Or identify itself with a URL (Client ID Metadata Document), only on these hosts: the
# site fetches that URL, so any host would let anyone make it request internal addresses
IDP_OIDC_CIMD_ENABLED = True
IDP_OIDC_CIMD_ALLOWED_HOSTS = config('IDP_OIDC_CIMD_ALLOWED_HOSTS', cast=Csv(), default='claude.ai,claude.com')

# Email (printed to the console unless an SMTP backend is configured)

# The env's EMAIL_BACKEND sends them, unless "Send emails" is off in the site configuration
EMAIL_BACKEND = 'siteconfig.mail.SiteEmailBackend'
REAL_EMAIL_BACKEND = config('EMAIL_BACKEND', default='django.core.mail.backends.console.EmailBackend')
EMAIL_HOST = config('EMAIL_HOST', default='localhost')
EMAIL_PORT = config('EMAIL_PORT', default=587, cast=int)
EMAIL_HOST_USER = config('EMAIL_HOST_USER', default='')
EMAIL_HOST_PASSWORD = config('EMAIL_HOST_PASSWORD', default='')
EMAIL_USE_TLS = config('EMAIL_USE_TLS', default=True, cast=bool)  # STARTTLS, usually port 587
EMAIL_USE_SSL = config('EMAIL_USE_SSL', default=False, cast=bool)  # Implicit TLS, usually port 465 (set EMAIL_USE_TLS=False)
EMAIL_TIMEOUT = config('EMAIL_TIMEOUT', default=10, cast=int)
DEFAULT_FROM_EMAIL = config('DEFAULT_FROM_EMAIL', default=f'{SITE_NAME} <noreply@localhost>')
SERVER_EMAIL = config('SERVER_EMAIL', default=DEFAULT_FROM_EMAIL)
# Who gets an email for each server error (500s, and failed Celery tasks: config/celery.py), with DEBUG off. Comma-separated
ADMINS = config('ADMINS', default='', cast=Csv())
EMAIL_SUBJECT_PREFIX = f'[{SITE_NAME}] '

# Internationalization

LANGUAGE_CODE = 'en'

# Languages of the interface, each with its catalogue in locale/ ("Translations" in
# CLAUDE.md). With more than one, the account page offers the choice.
LANGUAGES = [
    ('en', 'English'),
]

LOCALE_PATHS = [
    BASE_DIR / 'locale',
]

TIME_ZONE = 'Europe/Madrid'

DATE_INPUT_FORMATS = ['%d/%m/%Y']

USE_I18N = True
USE_TZ = True


# Static files (CSS, JavaScript, Images)

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / '../public/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']

# With DEBUG off, collectstatic names each file after a hash of its content
# (scripts.3f2a….js), so nginx can cache them forever (immutable) and every deploy
# changes the URL of what changed. Always link them with {% static %} / static().
# In development (and tests), plain names.
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {
        'BACKEND': 'django.contrib.staticfiles.storage.'
        + ('StaticFilesStorage' if DEBUG else 'ManifestStaticFilesStorage'),
    },
}

# Media files (uploaded by users)

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / '../public/media/'

PRIVATE_MEDIA_ROOT = BASE_DIR / '../private/media/'
DATA_UPLOAD_MAX_MEMORY_SIZE = 5242880

# Default primary key field type

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Unfold

UNFOLD = {
    'SITE_TITLE': SITE_NAME,
    'SITE_HEADER': SITE_NAME,
    'SITE_SYMBOL': 'settings',
    'SITE_FAVICONS': [
        {
            'rel': 'icon',
            'type': 'image/svg+xml',
            'href': lambda request: static('images/favicon.svg'),
        },
    ],
}

# Tailwind

TAILWIND_APP_NAME = 'theme'

INTERNAL_IPS = [
    '127.0.0.1',
]

# Celery
CELERY_BROKER_URL = config('CELERY_BROKER_URL', default=f'{REDIS_URL}/0')
CELERY_RESULT_BACKEND = config('CELERY_RESULT_BACKEND', default=f'{REDIS_URL}/0')
# Keep retrying when the broker is not up yet at start (Celery 6 changes the default)
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True

# Periodic tasks (run by the celery_beat container with the default scheduler), e.g.:
# 'cleanup': {'task': 'app.tasks.cleanup', 'schedule': crontab(hour=3, minute=0)}
CELERY_BEAT_SCHEDULE = {
    # Expired OAuth tokens, and programs that registered themselves but hold no tokens
    'clean-oauth': {'task': 'users.tasks.clean_oauth', 'schedule': crontab(hour=4, minute=15)},
}

# Celery timezone: beat schedules are in local time
CELERY_TIMEZONE = TIME_ZONE

# Celery task
CELERY_TASK_ALWAYS_EAGER = False
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_ACCEPT_CONTENT = ['json']
# Nothing reads task results: don't store them (a task can opt in with ignore_result=False)
CELERY_TASK_IGNORE_RESULT = True

# Celery worker
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_WORKER_MAX_TASKS_PER_CHILD = 1000

# Channel layers
CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels_redis.core.RedisChannelLayer',
        'CONFIG': {
            # redis-py 8 times out socket reads after 5 s, the same time channels_redis blocks
            # waiting for messages: idle websockets were dropped with a TimeoutError.
            'hosts': [{'address': f'{REDIS_URL}/2', 'socket_timeout': 15}],
        },
    },
}

# API (api app, "API" in CLAUDE.md): Django Ninja at /api/v1/, off until the site
# configuration turns it on. Requests per user and minute (None: no limit)
API_RATE_LIMIT = '600/m'
# Lists: ?limit= (default and maximum) and ?offset=
NINJA_PAGINATION_PER_PAGE = 50
NINJA_PAGINATION_MAX_LIMIT = 200

# MCP server (mcp_server app, "MCP" in CLAUDE.md): at /mcp, off until the site
# configuration turns it on. Calls per user and minute (None: no limit)
MCP_RATE_LIMIT = '600/m'

# Logging: everything to the console (docker logs), including errors when DEBUG is off
LOG_LEVEL = config('LOG_LEVEL', default='INFO')

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'simple': {'format': '{asctime} {levelname} {name}: {message}', 'style': '{'},
    },
    'filters': {
        'require_debug_false': {'()': 'django.utils.log.RequireDebugFalse'},
    },
    'handlers': {
        'console': {'class': 'logging.StreamHandler', 'formatter': 'simple'},
        # Errors to ADMINS: with the traceback, and the request for those of a view
        'mail_admins': {
            'class': 'django.utils.log.AdminEmailHandler',
            'level': 'ERROR',
            'filters': ['require_debug_false'],
        },
    },
    'root': {'handlers': ['console'], 'level': LOG_LEVEL},
    'loggers': {
        # Unhandled exceptions in views (django.request) and suspicious requests (django.security)
        'django': {'handlers': ['console', 'mail_admins'], 'level': LOG_LEVEL, 'propagate': False},
    },
}

# Tests: isolated in-memory cache and channel layer, Celery tasks run inline
if TESTING:
    CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
    CHANNEL_LAYERS = {'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}}
    CELERY_TASK_ALWAYS_EAGER = True
    STORAGES['staticfiles']['BACKEND'] = 'django.contrib.staticfiles.storage.StaticFilesStorage'  # No manifest needed
    LOGGING['root']['level'] = LOGGING['loggers']['django']['level'] = 'ERROR'  # No 404/403 warnings
    ADMINS = []  # Tests that make errors on purpose send no emails
    # allauth's rate limits live in the cache, which lasts the whole run: tests that sign
    # up the same address would be limited (a test about them can turn them on)
    ACCOUNT_RATE_LIMITS = False
    IDP_OIDC_RATE_LIMITS = False
    API_RATE_LIMIT = MCP_RATE_LIMIT = None  # Likewise (a test about them sets one)
    # The cache would keep the site configuration of a test whose database changes were rolled back
    SOLO_CACHE = None
