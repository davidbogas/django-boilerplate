from django.urls import path

from .consumers import TestConsumer, UpdatesConsumer

websocket_urlpatterns = [
    path('test/', TestConsumer.as_asgi()),
    path('updates/', UpdatesConsumer.as_asgi()),
]
