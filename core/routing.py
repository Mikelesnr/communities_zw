from django.urls import path

from core.consumers import ChatConsumer, UserConsumer

websocket_urlpatterns = [
    path("ws/user/", UserConsumer.as_asgi()),
    path("ws/channels/<uuid:channel_id>/", ChatConsumer.as_asgi()),
]
