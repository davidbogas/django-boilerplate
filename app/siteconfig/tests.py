from io import StringIO
from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings

from users.models import User

from .models import SiteConfiguration

SITE_BACKEND = {
    'EMAIL_BACKEND': 'siteconfig.mail.SiteEmailBackend',
    'REAL_EMAIL_BACKEND': 'django.core.mail.backends.locmem.EmailBackend',
}


def configure(**fields):
    config = SiteConfiguration.get_solo()
    for name, value in fields.items():
        setattr(config, name, value)
    config.save()


class SiteConfigurationTests(TestCase):
    def test_defaults(self):
        config = SiteConfiguration.get_solo()
        self.assertFalse(config.maintenance_mode)
        self.assertTrue(config.signups_open)
        self.assertTrue(config.send_emails)
        self.assertEqual(SiteConfiguration.objects.count(), 1)

    def test_edited_in_the_admin(self):
        admin = User.objects.create_superuser(email='admin@example.com', password='x')
        self.client.force_login(admin)
        response = self.client.get('/admin/siteconfig/siteconfiguration/', follow=True)
        self.assertContains(response, 'Maintenance mode')
        self.assertContains(response, 'Send emails')


class MaintenanceModeTests(TestCase):
    def setUp(self):
        configure(maintenance_mode=True)

    def test_visitors_and_users_see_the_maintenance_page(self):
        response = self.client.get('/')
        self.assertContains(response, 'Down for maintenance', status_code=503)
        self.assertEqual(response['Retry-After'], '600')
        self.client.force_login(User.objects.create_user(email='ana@example.com', password='x', name='Ana'))
        self.assertEqual(self.client.get('/account/').status_code, 503)
        # htmx does not swap it: scripts.js loads the whole page
        self.assertEqual(self.client.get('/account/', headers={'HX-Request': 'true', 'HX-Target': 'div#app-content'}).status_code, 503)

    def test_not_logged_as_an_error(self):
        """Django logs every 5xx as an error, which emails ADMINS: not for every visit during maintenance."""
        with self.assertNoLogs('django.request', level='ERROR'):
            self.assertEqual(self.client.get('/').status_code, 503)

    def test_its_message(self):
        configure(maintenance_message='Back at 10:00.\nSorry!')
        self.assertContains(self.client.get('/'), 'Back at 10:00.<br>Sorry!', status_code=503)

    def test_staff_use_the_site_with_a_notice(self):
        self.client.force_login(User.objects.create_user(email='staff@example.com', password='x', name='Staff', is_staff=True))
        response = self.client.get('/')
        self.assertContains(response, 'Maintenance mode is on')
        configure(maintenance_mode=False)
        self.assertNotContains(self.client.get('/'), 'Maintenance mode is on')

    def test_still_reachable(self):
        for url in ('/admin/login/', '/accounts/login/', '/healthz/', '/manifest.json', '/serviceworker.js', '/offline/'):
            with self.subTest(url=url):
                self.assertNotEqual(self.client.get(url).status_code, 503)

    def test_off(self):
        configure(maintenance_mode=False)
        self.assertEqual(self.client.get('/').status_code, 200)


class SignupsTests(TestCase):
    def test_closed(self):
        configure(signups_open=False)
        self.assertContains(self.client.get('/accounts/signup/'), 'Sign Up Closed')
        self.client.post('/accounts/signup/', {'email': 'new@example.com', 'password1': 'a-Long-pass-42', 'password2': 'a-Long-pass-42'})
        self.assertFalse(User.objects.filter(email='new@example.com').exists())

    def test_open(self):
        self.assertContains(self.client.get('/accounts/signup/'), 'name="password1"')


@override_settings(**SITE_BACKEND)
class SendEmailsTests(TestCase):
    def send(self):
        mail.send_mail('Hello', 'Body', 'from@example.com', ['to@example.com'])

    def test_sent_with_the_real_backend(self):
        self.send()
        self.assertEqual(len(mail.outbox), 1)

    def test_only_printed_when_off(self):
        configure(send_emails=False)
        with mock.patch('sys.stdout', new_callable=StringIO) as stdout:
            self.send()
        self.assertEqual(mail.outbox, [])
        self.assertIn('Subject: Hello', stdout.getvalue())
