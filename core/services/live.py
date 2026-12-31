"""One private socket per person, for badges, notifications and online status."""

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.core.cache import cache
from django.db import transaction

from core.models import Channel, ZoneMembership

# The browser pings every 30 seconds, so missing two means offline.
ONLINE_SECONDS = 70


def user_group(profile_id) -> str:
    return f"user_{profile_id}"


def mark_online(profile_id) -> None:
    cache.set(f"online:{profile_id}", True, ONLINE_SECONDS)


def is_online(profile_id) -> bool:
    return bool(cache.get(f"online:{profile_id}"))


def recipients(channel: Channel) -> list:
    """Who should hear about activity here. Mirrors the rules in channels_for."""
    if channel.zone_id is None:
        return list(channel.members.values_list("id", flat=True))
    members = ZoneMembership.objects.filter(
        zone_id=channel.zone_id, status=ZoneMembership.Status.APPROVED
    )
    if not channel.is_emergency:
        members = members.exclude(zone_role=ZoneMembership.ZoneRole.RESPONDER_LINK)
    return list(members.values_list("profile_id", flat=True))


def notify(profile_ids, payload: dict) -> None:
    """Send to each person's own socket once the transaction has committed."""
    ids = list(profile_ids)

    def send():
        layer = get_channel_layer()
        for profile_id in ids:
            async_to_sync(layer.group_send)(
                user_group(profile_id), {"type": "user.notify", "payload": payload}
            )

    transaction.on_commit(send, robust=True)
