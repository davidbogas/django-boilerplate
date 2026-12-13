from unittest import mock

from allauth.account.models import EmailAddress
from allauth.idp.oidc.models import Token as OAuthToken
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.test import TestCase

from notifications.models import Notification, NotificationSetting, PushSubscription
from notifications.services import notify
from utils.tokens import create_personal_token, get_surface

from . import services
from .models import User
from .tests import HTMX, PASSWORD


class DeleteAccountServiceTests(TestCase):
    def setUp(self):
        self.ana = User.objects.create_user(email='ana@example.com', password=PASSWORD, name='Ana')
        EmailAddress.objects.create(user=self.ana, email=self.ana.email, primary=True, verified=True)

    def test_the_account_stays_anonymized(self):
        self.ana.groups.add(Group.objects.create(name='Editors'))
        bea = User.objects.create_user(email='bea@example.com', password=PASSWORD, name='Bea')
        notify('test', [self.ana, bea], actor=bea)
        NotificationSetting.objects.create(user=self.ana, kind='test', channel='email', enabled=False)
        PushSubscription.objects.create(user=self.ana, endpoint='https://push.example/1', p256dh='k', auth='a')
        create_personal_token(self.ana, get_surface('mcp'), name='Laptop', scopes=['mcp:read'], expires_in_days=None)
        notify('test', [bea], actor=self.ana)  # What others keep from her stays

        services.delete_account(self.ana)
        self.ana.refresh_from_db()

        self.assertIsNotNone(self.ana.deleted_at)
        self.assertEqual(self.ana.email, f'deleted-{self.ana.pk}@deleted.invalid')
        self.assertEqual((self.ana.name, self.ana.language, self.ana.browser_language), ('', '', ''))
        self.assertFalse(self.ana.has_usable_password())
        self.assertFalse(self.ana.is_active or self.ana.is_staff or self.ana.is_superuser)
        self.assertFalse(self.ana.groups.exists())
        self.assertEqual((str(self.ana), self.ana.display_name), ('Deleted user', 'Deleted user'))
        self.assertFalse(EmailAddress.objects.filter(user=self.ana).exists())
        self.assertFalse(OAuthToken.objects.filter(user=self.ana).exists())
        self.assertFalse(Notification.objects.filter(recipient=self.ana).exists())
        self.assertFalse(NotificationSetting.objects.filter(user=self.ana).exists())
        self.assertFalse(PushSubscription.objects.filter(user=self.ana).exists())
        self.assertEqual(Notification.objects.get(recipient=bea).actor, self.ana)

    def test_deleted_accounts_get_no_notifications(self):
        services.delete_account(self.ana)
        self.assertEqual(notify('test', [self.ana]), [])

    def test_twice_does_nothing(self):
        services.delete_account(self.ana)
        deleted_at = User.objects.get(pk=self.ana.pk).deleted_at
        services.delete_account(User.objects.get(pk=self.ana.pk))
        self.assertEqual(User.objects.get(pk=self.ana.pk).deleted_at, deleted_at)

    def test_not_the_last_superuser(self):
        root = User.objects.create_superuser(email='root@example.com', password=PASSWORD)
        with self.assertRaises(ValidationError):
            services.delete_account(root)
        User.objects.create_superuser(email='root2@example.com', password=PASSWORD)
        services.delete_account(root)
        self.assertIsNotNone(User.objects.get(pk=root.pk).deleted_at)

    def test_other_apps_hooks_block_and_clean_up(self):
        cleaned = []
        hooks = [(lambda user: ['An open event'], None)]
        with mock.patch.object(services, 'ACCOUNT_HOOKS', hooks):
            self.assertEqual(services.account_blockers(self.ana), ['An open event'])
            with self.assertRaisesMessage(ValidationError, 'An open event'):
                services.delete_account(self.ana)
            self.assertIsNone(User.objects.get(pk=self.ana.pk).deleted_at)

        with mock.patch.object(services, 'ACCOUNT_HOOKS', [(lambda user: [], cleaned.append)]):
            services.delete_account(self.ana)
        self.assertEqual(cleaned, [self.ana])


class DeleteAccountPageTests(TestCase):
    def setUp(self):
        self.ana = User.objects.create_user(email='ana@example.com', password=PASSWORD, name='Ana')
        self.client.force_login(self.ana)

    def test_the_account_page_links_it(self):
        self.assertContains(self.client.get('/account/'), 'href="/account/delete/"')

    def test_asks_for_the_password(self):
        response = self.client.post('/account/delete/', {'password': 'wrong'}, headers=HTMX)
        self.assertContains(response, 'The password is not correct.')
        self.assertIsNone(User.objects.get(pk=self.ana.pk).deleted_at)

    def test_deletes_and_signs_out(self):
        response = self.client.post('/account/delete/', {'password': PASSWORD}, headers=HTMX)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response['HX-Redirect'], '/accounts/login/')
        self.assertIsNotNone(User.objects.get(pk=self.ana.pk).deleted_at)
        self.assertNotIn('_auth_user_id', self.client.session)
        response = self.client.get('/accounts/login/')
        self.assertContains(response, 'Your account has been deleted.')
        # She cannot sign in again
        self.assertFalse(self.client.login(email='ana@example.com', password=PASSWORD))

    def test_lists_what_stops_it_instead_of_the_form(self):
        with mock.patch.object(services, 'ACCOUNT_HOOKS', [(lambda user: ['An open event'], None)]):
            response = self.client.get('/account/delete/')
        self.assertContains(response, 'An open event')
        self.assertNotContains(response, 'name="password"')

    def test_not_while_viewing_the_site_as_someone_else(self):
        root = User.objects.create_superuser(email='root@example.com', password=PASSWORD)
        self.client.force_login(root)
        self.client.get(f'/impersonate/{self.ana.pk}/')
        self.assertNotContains(self.client.get('/account/'), 'href="/account/delete/"')
        self.assertEqual(self.client.post('/account/delete/', {'password': PASSWORD}).status_code, 403)
        self.assertIsNone(User.objects.get(pk=self.ana.pk).deleted_at)


class DeleteAccountAdminTests(TestCase):
    def setUp(self):
        self.root = User.objects.create_superuser(email='root@example.com', password=PASSWORD)
        self.ana = User.objects.create_user(email='ana@example.com', password=PASSWORD, name='Ana')
        self.client.force_login(self.root)

    def test_anonymizes_instead_of_deleting(self):
        response = self.client.post(f'/admin/users/user/{self.ana.pk}/delete/', {'post': 'yes'})
        self.assertEqual(response.status_code, 302)
        self.ana.refresh_from_db()
        self.assertIsNotNone(self.ana.deleted_at)

    def test_shows_why_not(self):
        response = self.client.post(f'/admin/users/user/{self.root.pk}/delete/', {'post': 'yes'}, follow=True)
        self.assertContains(response, 'You cannot delete your own account here.')
        self.assertIsNone(User.objects.get(pk=self.root.pk).deleted_at)

    def test_no_bulk_delete(self):
        response = self.client.get('/admin/users/user/')
        self.assertNotContains(response, 'delete_selected')
