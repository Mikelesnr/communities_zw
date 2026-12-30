from django.urls import path

from core.consumers import ChatConsumer

websocket_urlpatterns = [
    path("ws/channels/<uuid:channel_id>/", ChatConsumer.as_asgi()),
]
