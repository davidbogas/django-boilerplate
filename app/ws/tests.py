import json
from unittest import mock

from asgiref.sync import async_to_sync, sync_to_async
from channels.layers import get_channel_layer
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import AnonymousUser
from django.template import RequestContext, Template
from django.test import RequestFactory, SimpleTestCase, TestCase

from django_cotton.compiler_regex import CottonCompiler

from config.routing import websocket_urlpatterns
from users.models import User
from ws.realtime import push_to_users, refresh_live


async def echo(text):
    communicator = WebsocketCommunicator(URLRouter(websocket_urlpatterns), '/ws/test/')
    connected, _ = await communicator.connect()
    status = await communicator.receive_from()
    await communicator.send_to(text_data=text)
    reply = await communicator.receive_from()
    await communicator.disconnect()
    return connected, status, reply


class TestConsumerTests(SimpleTestCase):
    def test_connects_and_echoes_the_message(self):
        connected, status, reply = async_to_sync(echo)(json.dumps({'message': 'Hello'}))
        self.assertTrue(connected)
        self.assertIn('WebSocket connection established', status)
        self.assertIn('<div class="chat-bubble">Hello</div>', reply)

    def test_echoed_text_is_escaped(self):
        _, _, reply = async_to_sync(echo)(json.dumps({'message': '<img src=x onerror=alert(1)>'}))
        self.assertIn('&lt;img src=x onerror=alert(1)&gt;', reply)
        self.assertNotIn('<img', reply)


class ChannelLayerTests(SimpleTestCase):
    def test_group_messages_reach_their_channel(self):
        layer = get_channel_layer()

        async def roundtrip():
            channel = await layer.new_channel()
            await layer.group_add('group', channel)
            await layer.group_send('group', {'type': 'ping'})
            return await layer.receive(channel)

        self.assertEqual(async_to_sync(roundtrip)(), {'type': 'ping'})


async def connect_for_updates(user, push=None):
    """Open /ws/updates/ as the user; run push() (sync) and return what arrives."""
    communicator = WebsocketCommunicator(URLRouter(websocket_urlpatterns), '/ws/updates/')
    communicator.scope['user'] = user
    connected, code = await communicator.connect()
    received = None
    if connected:
        if push:
            await sync_to_async(push)()
            received = await communicator.receive_json_from()
        await communicator.disconnect()
    return connected, code, received


class LiveUpdatesTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email='live@example.com', password='x', name='Live')

    def test_signed_in_pages_get_what_is_pushed_to_their_user(self):
        def push():
            with self.captureOnCommitCallbacks(execute=True):
                refresh_live([self.user.pk], 'account')

        connected, _, received = async_to_sync(connect_for_updates)(self.user, push)
        self.assertTrue(connected)
        self.assertEqual(received, {'type': 'refresh', 'topic': 'account'})

    def test_anonymous_connections_are_closed(self):
        connected, code, _ = async_to_sync(connect_for_updates)(AnonymousUser())
        self.assertFalse(connected)
        self.assertEqual(code, 4401)  # scripts.js does not try again

    def test_pushes_wait_for_the_commit(self):
        with self.captureOnCommitCallbacks() as callbacks:
            push_to_users([self.user.pk], {'type': 'ping'})
        self.assertEqual(len(callbacks), 1)
        with self.captureOnCommitCallbacks() as callbacks:
            push_to_users([None], {'type': 'ping'})
        self.assertEqual(callbacks, [])

    def test_a_failing_channel_layer_does_not_break_the_request(self):
        layer = mock.Mock(group_send=mock.AsyncMock(side_effect=ConnectionError('Redis is down')))
        with mock.patch('ws.realtime.get_channel_layer', return_value=layer), \
                self.assertLogs('ws.realtime', 'ERROR'), self.captureOnCommitCallbacks(execute=True):
            push_to_users([self.user.pk], {'type': 'ping'})

    def test_account_changes_refresh_the_users_pages(self):
        # refresh_on_change(User, 'account', ...) in users/models.py: also from the admin or the shell
        with mock.patch('ws.realtime.push_to_users') as push:
            self.user.name = 'Changed'
            self.user.save()
            push.assert_called_once_with([self.user.pk], {'type': 'refresh', 'topic': 'account'})
            push.reset_mock()
            self.user.delete()
            push.assert_called_once()


class LiveRegionTests(TestCase):
    def render(self, template, path='/'):
        # Compiled like Cotton's template loader does with files
        return Template(CottonCompiler().process(template)).render(RequestContext(RequestFactory().get(path)))

    def test_component(self):
        html = self.render('<c-live topics="account items" id="box">Hi</c-live>', '/list/?page=2')
        self.assertIn('data-live data-live-topics="account items"', html)
        self.assertIn('hx-get="/list/?page=2&amp;live=1"', html)
        self.assertIn('hx-trigger="live-refresh" hx-swap="outerHTML" hx-disinherit="*"', html)
        self.assertIn('id="box"', html)
        self.assertIn('Hi', html)
        self.assertIn('hx-get="/list/?live=1"', self.render('<c-live url="/list/">Hi</c-live>', '/list/item/'))

    def test_home_card_for_signed_in_users(self):
        self.assertNotIn('data-live', self.client.get('/').content.decode())  # No socket, no card
        user = User.objects.create_user(email='card@example.com', password='x', name='Card')
        self.client.force_login(user)
        html = self.client.get('/').content.decode()
        self.assertIn('data-live-url="/ws/updates/"', html)
        self.assertIn('data-live-topics="account"', html)
        # ?live=1 gives only the region
        html = self.client.get('/?live=1', headers={'HX-Request': 'true'}).content.decode()
        self.assertTrue(html.strip().startswith('<div data-live'), html[:80])
        self.assertIn('Card', html)
        self.assertNotIn('<html', html)

    def test_scripts_follow_the_socket(self):
        from pathlib import Path
        from django.contrib.staticfiles import finders
        script = Path(finders.find('js/scripts.js')).read_text()
        self.assertIn("document.addEventListener('live:refresh'", script)
        self.assertIn('afterSettleCallback: () => refreshLiveRegions()', script)  # Pages restored from history
