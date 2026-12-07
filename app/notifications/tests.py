import json
import re
from io import StringIO
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from users.models import User

from .models import Notification, PushSubscription
from .registry import TYPES, Content, NotificationType
from .services import channel_enabled, notify, set_channel
from .tasks import send_notification_email, send_notification_push

HTMX = {'HX-Request': 'true', 'HX-Target': 'div#app-content'}
VAPID = {'VAPID_PUBLIC_KEY': 'public', 'VAPID_PRIVATE_KEY': 'private'}
NO_VAPID = {'VAPID_PUBLIC_KEY': '', 'VAPID_PRIVATE_KEY': ''}  # Whatever the developer's .env has


def render_sample(recipient, actor=None, amount=None, **context):
    from django.utils.translation import gettext as _

    return Content(title=_('Yes'), body=f'{actor.display_name if actor else "?"} {amount}', url='/')


class SampleTypeMixin:
    """Registers a configurable type (email on, push off) for each test."""

    def setUp(self):
        super().setUp()
        TYPES['sample'] = NotificationType(key='sample', label='Sample', description='A sample', render=render_sample, email=True, push=False)
        self.addCleanup(TYPES.pop, 'sample')


class NotifyTests(SampleTypeMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = User.objects.create_user(email='ana@example.com', password='x', name='Ana')
        cls.ben = User.objects.create_user(email='ben@example.com', password='x', name='Ben', language='es')

    def test_one_notification_per_recipient_but_the_actor(self):
        created = notify('sample', [self.ana, self.ben], actor=self.ana, amount=5)
        self.assertEqual([notification.recipient for notification in created], [self.ben])
        self.assertEqual(created[0].body, 'Ana 5')
        self.assertEqual(created[0].actor, self.ana)

    def test_written_in_the_recipients_language(self):
        self.assertEqual(notify('sample', [self.ben])[0].title, 'Sí')  # Django's own Spanish catalogue
        self.assertEqual(notify('sample', [self.ana])[0].title, 'Yes')

    def test_delivery_updates_the_open_pages_and_follows_the_channels(self):
        with mock.patch('notifications.services.push_to_users') as push, \
                mock.patch('notifications.tasks.send_notification_email.delay') as email, \
                mock.patch('notifications.tasks.send_notification_push.delay') as push_task, \
                self.captureOnCommitCallbacks(execute=True):
            notification = notify('sample', [self.ana])[0]
        push.assert_called_once_with([self.ana.pk], {'type': 'notification', 'title': 'Yes', 'unread': 1})
        email.assert_called_once_with(notification.pk)  # On by default for this type
        push_task.assert_not_called()  # Off by default (and no devices)

    def test_nothing_is_sent_before_the_commit(self):
        with mock.patch('notifications.services.push_to_users') as push, self.captureOnCommitCallbacks() as callbacks:
            notify('sample', [self.ana])
        push.assert_not_called()
        self.assertEqual(len(callbacks), 1)

    @override_settings(**VAPID)
    def test_user_settings_override_the_defaults(self):
        PushSubscription.objects.create(user=self.ana, endpoint='https://push.example.com/1', p256dh='k', auth='a')
        set_channel(self.ana, 'sample', 'email', False)
        set_channel(self.ana, 'sample', 'push', True)
        self.assertFalse(channel_enabled(self.ana, 'sample', 'email'))
        with mock.patch('notifications.services.push_to_users'), \
                mock.patch('notifications.tasks.send_notification_email.delay') as email, \
                mock.patch('notifications.tasks.send_notification_push.delay') as push_task, \
                self.captureOnCommitCallbacks(execute=True):
            notify('sample', [self.ana])
        email.assert_not_called()
        push_task.assert_called_once()

    @override_settings(**NO_VAPID)
    def test_no_push_without_vapid_keys(self):
        PushSubscription.objects.create(user=self.ana, endpoint='https://push.example.com/1', p256dh='k', auth='a')
        with mock.patch('notifications.services.push_to_users'), \
                mock.patch('notifications.tasks.send_notification_push.delay') as push_task, \
                self.captureOnCommitCallbacks(execute=True):
            notify('sample', [self.ana], channels={'push'})
        push_task.assert_not_called()

    def test_a_broker_outage_does_not_break_the_request(self):
        with mock.patch('notifications.services.push_to_users'), \
                mock.patch('notifications.tasks.send_notification_email.delay', side_effect=ConnectionError), \
                self.assertLogs('notifications.services', 'ERROR'), self.captureOnCommitCallbacks(execute=True):
            notify('sample', [self.ana])


class DeliveryTaskTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = User.objects.create_user(email='ana@example.com', password='x', name='Ana', language='es')
        cls.notification = Notification.objects.create(
            recipient=cls.ana, kind='test', title='Ben replied to you', body='See you there', url='/posts/1/',
        )

    @override_settings(SITE_URL='https://app.example.com/')
    def test_email_links_to_the_site(self):
        send_notification_email(self.notification.pk)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ['ana@example.com'])
        self.assertEqual(message.subject, '[App Name] Ben replied to you')
        self.assertIn('https://app.example.com/posts/1/', message.body)
        html = message.alternatives[0][0]
        self.assertIn('https://app.example.com/notifications/settings/', html)
        self.assertIn('https://app.example.com/static/images/icons/icon-192x192.png', html)
        self.assertIn('<html lang="es">', html)  # The recipient's language

    @override_settings(**VAPID)
    def test_push_goes_to_every_device_and_forgets_expired_ones(self):
        from pywebpush import WebPushException

        alive = PushSubscription.objects.create(user=self.ana, endpoint='https://push.example.com/alive', p256dh='k', auth='a')
        PushSubscription.objects.create(user=self.ana, endpoint='https://push.example.com/gone', p256dh='k', auth='a')

        def fake_webpush(subscription_info, **kwargs):
            if subscription_info['endpoint'].endswith('gone'):
                raise WebPushException('Gone', response=mock.Mock(status_code=410))

        with mock.patch('pywebpush.webpush', side_effect=fake_webpush) as webpush:
            send_notification_push(self.notification.pk)
        self.assertEqual(webpush.call_count, 2)
        payload = json.loads(webpush.call_args_list[0].kwargs['data'])
        self.assertEqual(payload, {'title': 'Ben replied to you', 'body': 'See you there', 'url': '/posts/1/', 'tag': f'notification-{self.notification.pk}', 'unread': 1})
        self.assertEqual(list(PushSubscription.objects.all()), [alive])


class AppBadgeTests(TestCase):
    """scripts.js sets the app icon's count from the bell, and clears it on pages of nobody signed in."""

    def test_signed_out_pages_are_marked(self):
        response = self.client.get(reverse('account_login'))
        self.assertContains(response, ' data-signed-out ')
        self.assertNotContains(response, 'id="notification-badge"')

    def test_signed_in_pages_have_the_bell(self):
        self.client.force_login(User.objects.create_user(email='ana@example.com', password='x', name='Ana'))
        response = self.client.get(reverse('home:home'))
        self.assertNotContains(response, 'data-signed-out')
        self.assertContains(response, 'id="notification-badge"')


class ViewsTests(SampleTypeMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = User.objects.create_user(email='ana@example.com', password='x', name='Ana')

    def setUp(self):
        super().setUp()
        self.client.force_login(self.ana)

    def test_bell_shows_the_unread_count(self):
        Notification.objects.create(recipient=self.ana, kind='test', title='One')
        Notification.objects.create(recipient=self.ana, kind='test', title='Two')
        html = self.client.get('/').content.decode()
        self.assertIn('id="navbar-bell"', html)
        self.assertRegex(html, r'id="notification-badge" class="[^"]*">2<')
        # Sent along with every page navigation
        self.assertIn('id="navbar-bell" class="flex" hx-swap-oob="true"', self.client.get('/account/', headers=HTMX).content.decode())

    def test_no_bell_for_visitors(self):
        self.client.logout()
        self.assertNotContains(self.client.get('/'), 'navbar-bell')

    def test_list_shows_and_marks_as_read(self):
        Notification.objects.create(recipient=self.ana, kind='test', title='Ben replied to you', url='/account/')
        response = self.client.get(reverse('notifications:list'), headers=HTMX)
        html = response.content.decode()
        self.assertIn('Ben replied to you', html)
        self.assertIn('bg-primary/5', html)  # Highlighted as new this time
        self.assertIn('href="/account/"', html)
        self.assertIn('>now<', html)  # naturaltime
        self.assertRegex(html, r'id="notification-badge" class="[^"]* hidden"><')  # The bell, sent along, without a count
        self.assertFalse(self.ana.notifications.unread().exists())
        self.assertNotIn('bg-primary/5', self.client.get(reverse('notifications:list')).content.decode())

    def test_live_refresh_clears_the_bell_too(self):
        Notification.objects.create(recipient=self.ana, kind='test', title='New one')
        html = self.client.get(reverse('notifications:list') + '?live=1', headers={'HX-Request': 'true'}).content.decode()
        self.assertTrue(html.strip().startswith('<div data-live data-live-topics="notifications"'))
        self.assertIn('New one', html)
        self.assertRegex(html, r'id="navbar-bell" class="flex" hx-swap-oob="true"')
        self.assertNotIn('<html', html)

    def test_list_only_shows_own_notifications(self):
        other = User.objects.create_user(email='other@example.com', password='x')
        Notification.objects.create(recipient=other, kind='test', title='Secret')
        self.assertNotContains(self.client.get(reverse('notifications:list')), 'Secret')

    def test_pages_need_a_user(self):
        self.client.logout()
        for url in (reverse('notifications:list'), reverse('notifications:settings')):
            with self.subTest(url=url):
                self.assertRedirects(self.client.get(url), f'/accounts/login/?next={url}')

    @override_settings(**NO_VAPID)
    def test_settings_list_configurable_types_and_save_choices(self):
        response = self.client.get(reverse('notifications:settings'))
        self.assertContains(response, 'Sample')
        self.assertNotContains(response, 'Test notification')  # Not configurable
        self.assertContains(response, 'not set up on this server')  # No VAPID keys
        url = reverse('notifications:toggle_channel', args=['sample', 'email'])
        self.assertEqual(self.client.post(url, {}).status_code, 204)  # Unchecked
        self.assertFalse(channel_enabled(self.ana, 'sample', 'email'))
        self.client.post(url, {'enabled': 'on'})
        self.assertTrue(channel_enabled(self.ana, 'sample', 'email'))
        self.assertEqual(self.client.post(reverse('notifications:toggle_channel', args=['test', 'push'])).status_code, 404)
        self.assertEqual(self.client.post(reverse('notifications:toggle_channel', args=['sample', 'sms'])).status_code, 404)

    def test_push_subscription_is_saved_and_removed(self):
        data = {'endpoint': 'https://push.example.com/abc', 'keys': {'p256dh': 'key', 'auth': 'secret'}}
        response = self.client.post(reverse('notifications:push_subscribe'), json.dumps(data), content_type='application/json')
        self.assertEqual(response.json(), {'devices': 1})
        self.assertEqual(self.ana.push_subscriptions.get().p256dh, 'key')
        response = self.client.post(reverse('notifications:push_unsubscribe'), json.dumps({'endpoint': data['endpoint']}), content_type='application/json')
        self.assertEqual(response.json(), {'devices': 0})

    def test_push_subscription_needs_valid_data(self):
        url = reverse('notifications:push_subscribe')
        self.assertEqual(self.client.post(url, 'nope', content_type='application/json').status_code, 400)
        insecure = {'endpoint': 'http://push.example.com', 'keys': {'p256dh': 'k', 'auth': 'a'}}
        self.assertEqual(self.client.post(url, json.dumps(insecure), content_type='application/json').status_code, 400)
        self.assertEqual(self.client.post(url, json.dumps({'endpoint': 'https://push.example.com'}), content_type='application/json').status_code, 400)

    @override_settings(**VAPID)
    def test_only_superusers_can_send_a_test_notification(self):
        self.assertEqual(self.client.post(reverse('notifications:send_test')).status_code, 404)
        self.assertNotContains(self.client.get(reverse('notifications:settings')), 'data-push-test')
        self.ana.is_superuser = True
        self.ana.save()
        self.assertContains(self.client.get(reverse('notifications:settings')), 'data-push-test')
        with mock.patch('notifications.services.push_to_users') as push, self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('notifications:send_test'))
        self.assertEqual(response.status_code, 204)
        self.assertEqual(self.ana.notifications.get().kind, 'test')
        push.assert_called_once()  # A toast on the open pages

    @override_settings(**VAPID)
    def test_list_invites_to_turn_on_push(self):
        html = self.client.get(reverse('notifications:list')).content.decode()
        self.assertIn('data-push-prompt', html)
        self.assertIn('data-vapid-key="public"', html)

    @override_settings(**NO_VAPID)
    def test_no_invitation_without_push(self):
        self.assertNotContains(self.client.get(reverse('notifications:list')), 'data-push-prompt')

    def test_account_links_to_the_settings(self):
        self.assertContains(self.client.get(reverse('users:account')), f'href="{reverse("notifications:settings")}"')


class SetupTests(TestCase):
    def test_generate_vapid_keys(self):
        out = StringIO()
        call_command('generate_vapid_keys', stdout=out)
        lines = dict(line.split('=', 1) for line in out.getvalue().splitlines())
        self.assertEqual(len(lines['VAPID_PUBLIC_KEY']), 87)  # 65-byte uncompressed point, base64url
        self.assertEqual(len(lines['VAPID_PRIVATE_KEY']), 43)  # 32 bytes, base64url

    def test_service_worker_shows_push_notifications(self):
        body = self.client.get('/serviceworker.js').content.decode()
        self.assertIn("addEventListener('push'", body)
        self.assertIn("addEventListener('notificationclick'", body)
        self.assertIn("badge: '/static/images/icons/icon-monochrome-192x192.png'", body)
        self.assertIsNone(re.search(r'\{\{|\{%', body))

    def test_account_emails_keep_their_footer(self):
        from django.template.loader import render_to_string

        html = render_to_string('account/email/base.html', {'site_name': 'App Name'})
        self.assertIn('You received this email because of your App Name account.', html)
