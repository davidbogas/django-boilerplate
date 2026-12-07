import json

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.test import SimpleTestCase

from config.routing import websocket_urlpatterns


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
