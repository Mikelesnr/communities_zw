from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone

from core.services.avatars import avatar_url
from core.services.live import notify, recipients
from core.models import Block, Channel, Message, Profile, ZoneMembership


REACTIONS = ("👍", "❤️", "😂", "🙏")
MAX_MESSAGE_LENGTH = 2000


def blocked_ids(profile: Profile) -> set:
    """People this person blocked, or was blocked by."""
    pairs = Block.objects.filter(models.Q(blocker=profile) | models.Q(blocked=profile))
    return {i for pair in pairs.values_list("blocker_id", "blocked_id") for i in pair} - {profile.id}


def channels_for(profile: Profile):
    """Channels this person may read and post in. The one place that decides."""
    mine = ZoneMembership.objects.filter(profile=profile, status=ZoneMembership.Status.APPROVED)
    responder = mine.filter(zone_role=ZoneMembership.ZoneRole.RESPONDER_LINK)
    residents = mine.exclude(zone_role=ZoneMembership.ZoneRole.RESPONDER_LINK)
    # Public services see the emergency channel only, not neighbours' chat.
    hidden = Channel.objects.filter(zone=None, name="", members__in=blocked_ids(profile))
    private = profile.conversations.filter(requested_by__isnull=True).exclude(id__in=hidden.values("id"))
    return Channel.objects.filter(
        models.Q(zone__isnull=True, id__in=private.values("id"))
        | models.Q(zone__is_active=True, zone__in=residents.values("zone"))
        | models.Q(zone__is_active=True, zone__in=responder.values("zone"), is_emergency=True)
    )


def group_name(channel_id) -> str:
    return f"chat_{channel_id}"


def serialize(message: Message) -> dict:
    return {
        "id": str(message.id),
        "sender": message.author.user.get_username(),
        "body": message.body,
        "file": (
            {"name": message.file_name, "is_image": message.file_key.endswith(".webp")}
            if message.file_key
            else None
        ),
        "avatar": avatar_url(message.author),
        "author_id": str(message.author_id),
        "sent_at": message.created_at.isoformat(),
        "edited": message.edited_at is not None,
        "reactions": message.reactions,
    }


def post_message(channel: Channel, author: Profile, body: str, **file_fields) -> Message:
    """Save a message, then broadcast it (like a Laravel event with ShouldBroadcast)."""
    message = Message.objects.create(channel=channel, author=author, body=body, **file_fields)
    broadcast(channel.id, serialize(message))
    notify(
        [i for i in recipients(channel) if i != author.id and i not in blocked_ids(author)],
        {"chat_id": str(channel.id), "from": author.user.get_username()},
    )
    return message


def broadcast(channel_id, payload: dict) -> None:
    """Send to everyone on the channel, once the transaction has committed."""
    event = {"type": "chat.message", "message": payload}
    transaction.on_commit(
        lambda: async_to_sync(get_channel_layer().group_send)(group_name(channel_id), event),
        robust=True,  # a broadcast failure must not fail a saved panic alert
    )


@transaction.atomic
def change_message(channel: Channel, profile: Profile, action: str, message_id, value: str) -> None:
    """Edit, delete or react. Invalid or forbidden requests do nothing."""
    try:
        message = channel.messages.select_for_update().get(id=message_id)
    except (Message.DoesNotExist, ValidationError):
        return
    own = message.author_id == profile.id
    moderator = ZoneMembership.objects.filter(
        profile=profile,
        zone_id=channel.zone_id,
        status=ZoneMembership.Status.APPROVED,
        zone_role=ZoneMembership.ZoneRole.COMMUNITY_ADMIN,
    ).exists()
    # Panic alerts and the rest of the emergency record cannot be rewritten.
    if action != "react" and channel.is_emergency:
        return

    if action == "edit" and own and value and not message.file_key:
        message.body, message.edited_at = value, timezone.now()
        message.save(update_fields=["body", "edited_at"])
    elif action == "delete" and (own or moderator):
        broadcast(channel.id, {"id": str(message.id), "deleted": True})
        message.delete()
        return
    elif action == "react" and value in REACTIONS:
        name = profile.user.get_username()
        names = set(message.reactions.get(value, [])) ^ {name}
        message.reactions[value] = sorted(names)
        if not names:
            del message.reactions[value]
        message.save(update_fields=["reactions"])
    else:
        return
    broadcast(channel.id, serialize(message))
