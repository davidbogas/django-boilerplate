import re
import tempfile
from io import BytesIO

from allauth.account.models import EmailAddress
from django.contrib.auth.models import Permission
from django.core import mail
from django.test import override_settings
from PIL import Image

from api.testing import ApiTestCase

from .adapter import ONBOARDING_SESSION_KEY
from .models import User

PASSWORD = 'a-Long-password-42'


def png(size=(40, 30)):
    buffer = BytesIO()
    Image.new('RGB', size, 'red').save(buffer, 'PNG')
    buffer.seek(0)
    buffer.name = 'photo.png'
    return buffer


class MeTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.enterContext(override_settings(MEDIA_ROOT=media.name))
        self.user = User.objects.create_user('ana@example.com', PASSWORD, name='Ana')
        self.key = self.token(self.user, 'me:view', 'me:change')

    def test_get(self):
        data = self.call('get', '/me', self.key).json()
        self.assertEqual(
            {key: data[key] for key in ('email', 'name', 'display_name', 'avatar', 'theme', 'language')},
            {'email': 'ana@example.com', 'name': 'Ana', 'display_name': 'Ana', 'avatar': None, 'theme': 'system', 'language': ''},
        )

    def test_update_only_what_is_sent(self):
        response = self.call('patch', '/me', self.key, {'theme': 'dark'})
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual((self.user.theme, self.user.name), ('dark', 'Ana'))
        self.call('patch', '/me', self.key, {'name': ' Bea '})
        self.user.refresh_from_db()
        self.assertEqual(self.user.name, 'Bea')

    def test_same_rules_as_the_account_page(self):
        response = self.call('patch', '/me', self.key, {'name': 'x' * 51})
        self.assertEqual(response.status_code, 422)
        self.assertIn('name', response.json()['errors'])
        response = self.call('patch', '/me', self.key, {'language': 'xx'})
        self.assertEqual(response.json()['errors'], {'language': ['Choose one of the available languages.']})

    def test_avatar(self):
        response = self.client.post('/api/v1/me/avatar', {'file': png()}, headers={'Authorization': f'Bearer {self.key}'})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertRegex(response.json()['avatar'], r'^http://testserver/media/avatars/.+\.webp$')
        self.user.refresh_from_db()
        self.assertEqual((self.user.avatar.width, self.user.avatar.height), (30, 30))  # Cropped square

        response = self.call('delete', '/me/avatar', self.key)
        self.assertIsNone(response.json()['avatar'])

    def test_avatar_must_be_an_image(self):
        not_image = BytesIO(b'not an image')
        not_image.name = 'photo.png'
        response = self.client.post('/api/v1/me/avatar', {'file': not_image}, headers={'Authorization': f'Bearer {self.key}'})
        self.assertEqual(response.status_code, 422)
        self.assertIn('avatar', response.json()['errors'])


class UsersTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.staff = User.objects.create_user('staff@example.com', PASSWORD, name='Staff', is_staff=True)
        self.staff.user_permissions.add(*Permission.objects.filter(codename__in=['view_user', 'add_user', 'change_user', 'delete_user']))
        self.key = self.token(self.staff, 'users:view', 'users:add', 'users:change', 'users:delete')
        self.ana = User.objects.create_user('ana@example.com', PASSWORD, name='Ana')
        self.admin = User.objects.create_superuser('admin@example.com', PASSWORD)
        self.admin_key = self.token(self.admin, 'users:view', 'users:add', 'users:change', 'users:delete')

    def test_list(self):
        data = self.call('get', '/users', self.key).json()
        self.assertEqual(data['count'], 3)
        self.assertEqual([user['email'] for user in data['items']], ['staff@example.com', 'ana@example.com', 'admin@example.com'])
        data = self.call('get', '/users', self.key, {'q': 'ANA', 'limit': 1}).json()
        self.assertEqual([user['email'] for user in data['items']], ['ana@example.com'])
        data = self.call('get', '/users', self.key, {'is_staff': 'false'}).json()
        self.assertEqual([user['email'] for user in data['items']], ['ana@example.com'])

    def test_get(self):
        self.assertEqual(self.call('get', f'/users/{self.ana.pk}', self.key).json()['name'], 'Ana')
        self.assertEqual(self.call('get', '/users/999999', self.key).json()['code'], 'not_found')

    def test_create_with_a_password(self):
        response = self.call('post', '/users', self.key, {'email': 'Bea@Example.com', 'name': 'Bea', 'password': PASSWORD})
        self.assertEqual(response.status_code, 201, response.content)
        bea = User.objects.get(pk=response.json()['id'])
        self.assertEqual(bea.email, 'bea@example.com')  # Lowercased, as allauth does
        self.assertTrue(bea.check_password(PASSWORD))
        self.assertTrue(EmailAddress.objects.filter(user=bea, email=bea.email, primary=True).exists())
        self.assertEqual(mail.outbox, [])
        self.assertTrue(self.client.login(email='bea@example.com', password=PASSWORD))

    def test_create_checks_the_password(self):
        response = self.call('post', '/users', self.key, {'email': 'bea@example.com', 'password': '1234'})
        self.assertEqual(response.status_code, 422)
        self.assertIn('password', response.json()['errors'])
        self.assertFalse(User.objects.filter(email='bea@example.com').exists())

    def test_create_needs_a_new_email(self):
        response = self.call('post', '/users', self.key, {'email': 'ANA@example.com', 'password': PASSWORD})
        self.assertEqual(response.json()['errors'], {'email': ['A user with this email already exists.']})
        response = self.call('post', '/users', self.key, {'email': 'not an email', 'password': PASSWORD})
        self.assertIn('email', response.json()['errors'])

    def test_create_and_invite(self):
        response = self.call('post', '/users', self.key, {'email': 'bea@example.com'})
        self.assertEqual(response.status_code, 201)
        bea = User.objects.get(email='bea@example.com')
        self.assertFalse(bea.has_usable_password())

        [message] = mail.outbox
        self.assertEqual(message.to, ['bea@example.com'])
        self.assertIn('Staff has created an account for you', message.body)
        [link] = re.findall(r'http://testserver(/accounts/password/reset/key/\S+/)', message.body)

        # She chooses her password: signed in, address confirmed, then the welcome step
        response = self.client.get(link, follow=True)
        response = self.client.post(response.redirect_chain[-1][0], {'password1': PASSWORD, 'password2': PASSWORD})
        bea.refresh_from_db()
        self.assertTrue(bea.check_password(PASSWORD))
        self.assertTrue(EmailAddress.objects.get(user=bea).verified)
        self.assertTrue(self.client.session.get(ONBOARDING_SESSION_KEY))

    def test_only_superusers_make_staff(self):
        response = self.call('post', '/users', self.key, {'email': 'bea@example.com', 'password': PASSWORD, 'is_staff': True})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.filter(email='bea@example.com').exists())
        response = self.call('post', '/users', self.admin_key, {'email': 'bea@example.com', 'password': PASSWORD, 'is_staff': True})
        self.assertEqual(response.status_code, 201)

    def test_update(self):
        response = self.call('patch', f'/users/{self.ana.pk}', self.key, {'name': 'Ana B', 'is_active': False})
        self.assertEqual(response.status_code, 200)
        self.ana.refresh_from_db()
        self.assertEqual((self.ana.name, self.ana.is_active), ('Ana B', False))

    def test_update_protects_superusers(self):
        self.assertEqual(self.call('patch', f'/users/{self.admin.pk}', self.key, {'name': 'X'}).status_code, 403)
        self.assertEqual(self.call('patch', f'/users/{self.ana.pk}', self.key, {'is_staff': True}).status_code, 403)
        self.assertEqual(self.call('patch', f'/users/{self.ana.pk}', self.key, {'is_staff': False}).status_code, 200)  # No change
        self.assertEqual(self.call('patch', f'/users/{self.ana.pk}', self.admin_key, {'is_staff': True}).status_code, 200)

    def test_not_deactivate_yourself(self):
        response = self.call('patch', f'/users/{self.staff.pk}', self.key, {'is_active': False})
        self.assertEqual(response.status_code, 422)
        self.assertIn('is_active', response.json()['errors'])

    def test_delete(self):
        self.assertEqual(self.call('delete', f'/users/{self.ana.pk}', self.key).status_code, 204)
        # Anonymized, not removed (users.services.delete_account)
        self.ana.refresh_from_db()
        self.assertIsNotNone(self.ana.deleted_at)
        self.assertFalse(self.ana.is_active)
        self.assertEqual(self.call('get', f'/users/{self.ana.pk}', self.key).json()['display_name'], 'Deleted user')
        response = self.call('patch', f'/users/{self.ana.pk}', self.key, {'is_active': True})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.call('delete', f'/users/{self.staff.pk}', self.key).status_code, 403)
        self.assertEqual(self.call('delete', f'/users/{self.admin.pk}', self.key).status_code, 403)
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())
