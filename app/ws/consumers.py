import json

from channels.generic.websocket import AsyncJsonWebsocketConsumer, AsyncWebsocketConsumer
from django.utils.html import escape
from django.utils.translation import gettext as _


class TestConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        await self.accept()
        # HTML for htmx's WebSocket extension (hx-ws): out of band, it replaces #status
        # WebSockets get no LocaleMiddleware: this text is in the default language
        status = escape(_('WebSocket connection established!'))
        await self.send(text_data=f'<div id="status" hx-swap-oob="true"><div class="alert alert-soft alert-success mb-2">{status}</div></div>')

    async def disconnect(self, close_code):
        pass

    async def receive(self, text_data):
        try:
            # hx-ws:send sends the form as JSON: {"message": ..., "headers": {...}}
            text_data_json = json.loads(text_data)
            message = text_data_json.get('message', text_data)
        except json.JSONDecodeError:
            # If not JSON, treat as plain text
            message = text_data

        # Added at the end of #messages, out of band (the text is escaped: it is user input)
        await self.send(text_data=f'<div id="messages" hx-swap-oob="beforeend"><div class="chat chat-sender"><div class="chat-bubble">{escape(message)}</div></div></div>')


def user_group(user_id):
    """The Channels group of every open page of a user (see ws/realtime.py)."""
    return f'user_{user_id}'


class UpdatesConsumer(AsyncJsonWebsocketConsumer):
    """
    Live updates: one connection per open page of a signed-in user (scripts.js
    opens it), in the user's group. The server pushes small JSON messages to the
    group with ws.realtime.push_to_users(); the page only listens.
    """

    async def connect(self):
        user = self.scope.get('user')
        if not user or not user.is_authenticated:
            await self.close(code=4401)  # scripts.js does not try again
            return
        self.group = user_group(user.pk)
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        if hasattr(self, 'group'):
            await self.channel_layer.group_discard(self.group, self.channel_name)

    async def push(self, message):
        """group_send({'type': 'push', 'data': {...}}): sends the data to the page."""
        await self.send_json(message['data'])
