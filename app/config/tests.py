import json
import os
import subprocess
import sys
from pathlib import Path

from decouple import config
from django.test import SimpleTestCase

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
