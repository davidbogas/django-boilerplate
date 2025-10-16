from django.urls import path
from .consumers import TestConsumer

websocket_urlpatterns = [
    path('test/', TestConsumer.as_asgi()),
] 