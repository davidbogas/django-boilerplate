import json
import logging
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from decouple import config
from django.conf import settings
from django.core import mail
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

from config.celery import mail_admins_on_errors
from home import views as home_views

APP_DIR = Path(__file__).resolve().parent.parent


def load_settings(names, unset=(), **env):
    """
    Import config.settings in a new process with these environment variables
    (they win over .env), and without those in `unset`.
    """
    code = (
        'import json; from config import settings; '
        f'print(json.dumps({{name: getattr(settings, name, None) for name in {names!r}}}))'
    )
    result = subprocess.run(
        [sys.executable, '-c', code], cwd=APP_DIR,
        env={**{k: v for k, v in os.environ.items() if k not in unset}, **env},
        capture_output=True, text=True, check=True,
    )
    return json.loads(result.stdout.strip().splitlines()[-1])


class SecuritySettingsTests(SimpleTestCase):
    def test_hosts_and_trusted_origins_are_comma_separated_lists(self):
        values = load_settings(
            ['ALLOWED_HOSTS', 'CSRF_TRUSTED_ORIGINS'],
            ALLOWED_HOSTS='example.com,www.example.com',
            CSRF_TRUSTED_ORIGINS='https://example.com,https://www.example.com',
        )
        self.assertEqual(values['ALLOWED_HOSTS'], ['example.com', 'www.example.com'])
        self.assertEqual(values['CSRF_TRUSTED_ORIGINS'], ['https://example.com', 'https://www.example.com'])

    def test_trusted_origin_defaults_to_the_site_url_without_slash(self):
        if config('CSRF_TRUSTED_ORIGINS', default=None) is not None:
            self.skipTest('CSRF_TRUSTED_ORIGINS is set in the environment or .env')
        values = load_settings(['CSRF_TRUSTED_ORIGINS'], unset=['CSRF_TRUSTED_ORIGINS'], SITE_URL='https://example.com/')
        self.assertEqual(values['CSRF_TRUSTED_ORIGINS'], ['https://example.com'])

    def test_production_uses_secure_cookies_and_trusts_the_proxy(self):
        names = ['SECURE_PROXY_SSL_HEADER', 'SESSION_COOKIE_SECURE', 'CSRF_COOKIE_SECURE', 'SECURE_HSTS_SECONDS', 'SECURE_SSL_REDIRECT']
        production = load_settings(names, ON_PRODUCTION='True', SECURE_HSTS_SECONDS='31536000')
        self.assertEqual(production['SECURE_PROXY_SSL_HEADER'], ['HTTP_X_FORWARDED_PROTO', 'https'])
        self.assertTrue(production['SESSION_COOKIE_SECURE'])
        self.assertTrue(production['CSRF_COOKIE_SECURE'])
        self.assertEqual(production['SECURE_HSTS_SECONDS'], 31536000)
        self.assertFalse(production['SECURE_SSL_REDIRECT'])

        development = load_settings(names, ON_PRODUCTION='False')
        self.assertIsNone(development['SECURE_PROXY_SSL_HEADER'])
        self.assertIsNone(development['SESSION_COOKIE_SECURE'])


class ManifestStaticFilesTests(TestCase):
    """Production static files: hashed names, and no reference to a missing file (which breaks collectstatic)."""

    def test_collectstatic_and_pages_use_hashed_names(self):
        with tempfile.TemporaryDirectory() as static_root:
            storages = {
                **settings.STORAGES,
                'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.ManifestStaticFilesStorage'},
            }
            with override_settings(STATIC_ROOT=static_root, STORAGES=storages):
                call_command('collectstatic', interactive=False, verbosity=0)
                manifest = json.loads((Path(static_root) / 'staticfiles.json').read_text())['paths']
                response = self.client.get('/')
                self.addCleanup(home_views.cached_service_worker_version.cache_clear)
                service_worker = self.client.get('/serviceworker.js').content.decode()
                pwa_manifest = self.client.get('/manifest.json').json()
            # url() inside the CSS points to hashed names too (the font)
            css = (Path(static_root) / manifest['css/dist/styles.css']).read_text()
            self.assertRegex(css, r'url\("\.\./\.\./fonts/inter-latin-wght-normal\.[0-9a-f]{12}\.woff2"\)')
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertRegex(html, r'/static/js/htmx\.min\.[0-9a-f]{12}\.js')
        self.assertRegex(html, r'/static/images/favicon\.[0-9a-f]{12}\.svg')
        self.assertRegex(html, r'/static/fonts/inter-latin-wght-normal\.[0-9a-f]{12}\.woff2')
        self.assertIsNone(re.search(r'/static/[^"]*?(?<!\.[0-9a-f]{12})\.(js|css|svg|woff2|png)"', html))
        # The PWA: precached files and icons
        hashed = {f'/static/{name}' for name in manifest.values()}
        precache = json.loads(re.search(r'const PRECACHE = (\[.*?\]);', service_worker).group(1))
        self.assertTrue(precache)
        self.assertLessEqual(set(precache), hashed)
        icons = {icon['src'] for icon in pwa_manifest['icons']}
        self.assertLessEqual(icons, hashed)


class VendoredScriptsTests(SimpleTestCase):
    """static/js/ copies of npm packages match the versions installed for Tailwind."""

    NODE_MODULES = APP_DIR / 'theme' / 'static_src' / 'node_modules'
    COPIES = {
        'flyonui.js': 'flyonui/flyonui.js',
        'notyf.min.js': 'notyf/notyf.min.js',
    }

    def test_copies_match_node_modules(self):
        if not self.NODE_MODULES.is_dir():
            self.skipTest('npm packages not installed')
        for name, source in self.COPIES.items():
            with self.subTest(name):
                vendored = (APP_DIR / 'static' / 'js' / name).read_bytes()
                self.assertEqual(vendored, (self.NODE_MODULES / source).read_bytes(), f'Copy {source} to static/js/{name}')


class TranslationsTests(SimpleTestCase):
    """Catalogues in LOCALE_PATHS ("Translations" in CLAUDE.md)."""

    def catalogues(self):
        return [po for path in settings.LOCALE_PATHS for po in Path(path).glob('*/LC_MESSAGES/*.po')]

    def test_every_language_has_its_catalogue(self):
        languages = {po.parts[-3] for po in self.catalogues()}
        for code, name in settings.LANGUAGES:
            if code != settings.LANGUAGE_CODE:
                with self.subTest(code):
                    self.assertIn(code, languages, f'No catalogue for {name}: run makemessages -l {code}')

    def test_no_fuzzy_entries_and_compiled(self):
        # msgfmt leaves fuzzy entries out of the .mo: those texts would show untranslated
        for po in self.catalogues():
            with self.subTest(str(po)):
                entries = po.read_text(encoding='utf-8').split('\n\n')[1:]  # Not the header
                fuzzy = [e for e in entries if any(line.startswith('#,') and 'fuzzy' in line for line in e.splitlines())]
                self.assertEqual(fuzzy, [])
                self.assertTrue(po.with_suffix('.mo').exists(), f'Run compilemessages for {po}')


class ErrorEmailTests(SimpleTestCase):
    def test_admins_are_a_comma_separated_list(self):
        values = load_settings(['ADMINS'], ADMINS='ana@example.com,luis@example.com')
        self.assertEqual(values['ADMINS'], ['ana@example.com', 'luis@example.com'])

    @override_settings(ADMINS=['ana@example.com'])
    def test_errors_of_views_and_tasks_are_emailed_to_the_admins(self):
        worker = logging.getLogger('test.worker')  # What the Celery worker sets up
        worker.propagate = False
        mail_admins_on_errors(worker)
        for logger in (logging.getLogger('django.request'), logging.getLogger('django.security.csrf'), worker):
            mail.outbox = []
            logger.error('Something broke')
            self.assertEqual(len(mail.outbox), 1, logger.name)
            self.assertEqual(mail.outbox[0].to, ['ana@example.com'])
            self.assertTrue(mail.outbox[0].subject.startswith(settings.EMAIL_SUBJECT_PREFIX))

    @override_settings(ADMINS=['ana@example.com'])
    def test_no_emails_with_debug_or_below_error(self):
        mail.outbox = []
        logging.getLogger('django.request').warning('Not Found: /nope/')
        with override_settings(DEBUG=True):
            logging.getLogger('django.request').error('Something broke')
        self.assertEqual(mail.outbox, [])
