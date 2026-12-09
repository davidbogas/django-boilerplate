from unittest.mock import patch

from django.utils import timezone

from api.testing import ApiTestCase
from users.models import User

from .models import Notification, NotificationSetting
from .tests import SampleTypeMixin

PASSWORD = 'a-Long-password-42'


class NotificationsApiTests(SampleTypeMixin, ApiTestCase):
    def setUp(self):
        super().setUp()
        self.ana = User.objects.create_user('ana@example.com', PASSWORD, name='Ana')
        self.bea = User.objects.create_user('bea@example.com', PASSWORD, name='Bea')
        self.key = self.token(self.ana, 'notifications:view', 'notifications:change')
        self.old = Notification.objects.create(recipient=self.ana, kind='sample', title='Old', url='/account/', read_at=timezone.now())
        self.new = Notification.objects.create(recipient=self.ana, kind='sample', title='New', actor=self.bea)
        self.hers = Notification.objects.create(recipient=self.bea, kind='sample', title='Hers')

    def test_list(self):
        data = self.call('get', '/notifications', self.key).json()
        self.assertEqual([item['title'] for item in data['items']], ['New', 'Old'])
        self.assertEqual(data['items'][0]['actor'], {'id': self.bea.pk, 'display_name': 'Bea'})
        self.assertEqual(data['items'][1]['url'], 'http://testserver/account/')
        data = self.call('get', '/notifications', self.key, {'unread': 'true'}).json()
        self.assertEqual([item['title'] for item in data['items']], ['New'])
        self.assertIsNone(Notification.objects.get(pk=self.new.pk).read_at)  # Listing does not mark them read

    def test_only_your_own(self):
        self.assertEqual(self.call('get', f'/notifications/{self.hers.pk}', self.key).status_code, 404)
        self.assertEqual(self.call('post', f'/notifications/{self.hers.pk}/read', self.key).status_code, 404)
        self.assertIsNone(Notification.objects.get(pk=self.hers.pk).read_at)

    def test_unread(self):
        self.assertEqual(self.call('get', '/notifications/unread', self.key).json(), {'unread': 1})

    @patch('notifications.services.push_to_users')
    def test_read_one(self, push):
        response = self.call('post', f'/notifications/{self.new.pk}/read', self.key)
        self.assertIsNotNone(response.json()['read_at'])
        # The bell of her open pages
        push.assert_called_once_with([self.ana.pk], {'type': 'unread', 'unread': 0})

    def test_read_all(self):
        self.assertEqual(self.call('post', '/notifications/read', self.key).json(), {'unread': 0})
        self.assertFalse(self.ana.notifications.unread().exists())
        self.assertTrue(self.bea.notifications.unread().exists())

    def test_settings(self):
        data = self.call('get', '/notifications/settings', self.key).json()
        self.assertEqual(data, [{'kind': 'sample', 'label': 'Sample', 'description': 'A sample', 'email': True, 'push': False}])
        response = self.call('patch', '/notifications/settings/sample', self.key, {'push': True})
        self.assertEqual(response.json()['push'], True)
        self.assertEqual(response.json()['email'], True)
        self.assertEqual(NotificationSetting.objects.get().channel, 'push')

    def test_settings_of_types_you_cannot_choose(self):
        self.assertEqual(self.call('patch', '/notifications/settings/test', self.key, {'push': True}).status_code, 404)
        self.assertEqual(self.call('patch', '/notifications/settings/nope', self.key, {'push': True}).status_code, 404)
