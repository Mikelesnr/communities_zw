from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from core.services.live import mark_online, user_group
from core.services.chat import (
    broadcast,
    change_message,
    channels_for,
    group_name,
    post_message,
)

MAX_MESSAGE_LENGTH = 2000


class ChatConsumer(AsyncJsonWebsocketConsumer):
    """One instance per open socket."""

    async def connect(self):
        self.channel_id = self.scope["url_route"]["kwargs"]["channel_id"]
        self.group = group_name(self.channel_id)
        # Like the authorisation callback in Laravel's routes/channels.php.
        if not await self.allowed():
            await self.close()
            return
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        await self.channel_layer.group_discard(self.group, self.channel_name)

    async def receive_json(self, content, **kwargs):
        if not isinstance(content, dict):
            return
        action = content.get("action", "send")
        body = str(content.get("body", "")).strip()
        if len(body) > MAX_MESSAGE_LENGTH or (action == "send" and not body):
            return
        if not await self.handle(action, body, content.get("id")):
            await self.close()

    async def chat_message(self, event):
        # Re-checked on every delivery, so a removed member stops receiving at once.
        if await self.allowed():
            await self.send_json(event["message"])
        else:
            await self.close()

    @database_sync_to_async
    def allowed(self):
        user = self.scope["user"]
        if not user.is_authenticated or not hasattr(user, "profile"):
            return False
        return channels_for(user.profile).filter(id=self.channel_id).exists()

    @database_sync_to_async
    def handle(self, action, body, message_id):
        profile = self.scope["user"].profile
        channel = channels_for(profile).filter(id=self.channel_id).first()
        if not channel:
            return False
        if action == "send":
            post_message(channel, profile, body)
        elif action == "typing":
            broadcast(channel.id, {"typing": profile.user.get_username()})
        else:
            change_message(channel, profile, action, message_id, body)
        return True


class UserConsumer(AsyncJsonWebsocketConsumer):
    """Like a private user channel in Reverb: only ever joins its owner's group."""

    async def connect(self):
        self.profile_id = await self.load_profile_id()
        if not self.profile_id:
            await self.close()
            return
        await self.channel_layer.group_add(user_group(self.profile_id), self.channel_name)
        await self.accept()
        await database_sync_to_async(mark_online)(self.profile_id)

    async def disconnect(self, code):
        # Online status simply expires, so a second open tab is not marked offline.
        if getattr(self, "profile_id", None):
            await self.channel_layer.group_discard(user_group(self.profile_id), self.channel_name)

    async def receive_json(self, content, **kwargs):
        await database_sync_to_async(mark_online)(self.profile_id)

    async def user_notify(self, event):
        await self.send_json(event["payload"])

    @database_sync_to_async
    def load_profile_id(self):
        user = self.scope["user"]
        if not user.is_authenticated or not hasattr(user, "profile"):
            return None
        return user.profile.id
