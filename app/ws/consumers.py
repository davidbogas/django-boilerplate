import json

from channels.generic.websocket import AsyncWebsocketConsumer
from django.utils.html import escape
from django.utils.translation import gettext as _


class TestConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        await self.accept()
        # Send HTML with hx-swap-oob for HTMX WebSocket
        # WebSockets get no LocaleMiddleware: this text is in the default language
        status = escape(_('WebSocket connection established!'))
        await self.send(text_data=f'<div id="status" hx-swap="swap"><div class="alert alert-soft alert-success mb-2">{status}</div></div>')

    async def disconnect(self, close_code):
        pass

    async def receive(self, text_data):
        try:
            # Try to parse as JSON first (from HTMX form data)
            text_data_json = json.loads(text_data)
            message = text_data_json.get('message', text_data)
        except json.JSONDecodeError:
            # If not JSON, treat as plain text
            message = text_data

        # Send HTML response with hx-swap-oob for HTMX WebSocket (the text is escaped: it is user input)
        await self.send(text_data=f'<div id="messages" hx-swap-oob="beforeend"><div class="chat chat-sender"><div class="chat-bubble">{escape(message)}</div></div></div>')