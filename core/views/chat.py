import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from inertia import render

from core.models import ContactShare, Profile, ReadState, ZoneMembership
from core.services.avatars import avatar_url
from core.services.live import is_online, mark_online
from core.services.chat import (
    MAX_MESSAGE_LENGTH,
    blocked_ids,
    change_message,
    channels_for,
    post_message,
    serialize,
)
from core.services.verification import is_verified


def _contact(me, other):
    """The other person's details, only as far as they chose to share them."""
    theirs = ContactShare.objects.filter(owner=other, viewer=me).first()
    mine = ContactShare.objects.filter(owner=me, viewer=other).first()
    return {
        "email": other.user.email if theirs and theirs.email and is_verified(other) else None,
        "phone": other.phone_number if theirs and theirs.phone else None,
        "share_email": bool(mine and mine.email),
        "share_phone": bool(mine and mine.phone),
    }


@login_required
def chat_view(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    admin_of = set(
        ZoneMembership.objects.filter(
            profile=profile,
            status=ZoneMembership.Status.APPROVED,
            zone_role=ZoneMembership.ZoneRole.COMMUNITY_ADMIN,
        ).values_list("zone_id", flat=True)
    )
    read = dict(
        ReadState.objects.filter(profile=profile).values_list("channel_id", "last_read_at")
    )

    def unread(channel):
        others = channel.messages.exclude(author=profile)
        if channel.id in read:
            others = others.filter(created_at__gt=read[channel.id])
        return others.count()

    communities = {}
    channels = channels_for(profile).filter(zone__isnull=False).select_related("zone")
    for channel in channels.order_by("zone__name", "-is_emergency", "slug"):
        community = communities.setdefault(
            channel.zone_id,
            {
                "id": str(channel.zone_id),
                "name": channel.zone.name,
                "can_invite": channel.zone_id in admin_of,
                "channels": [],
            },
        )
        community["channels"].append(
            {"id": str(channel.id), "name": channel.name, "is_emergency": channel.is_emergency,
             "unread": unread(channel)}
        )
    conversations = []
    private = channels_for(profile).filter(zone__isnull=True).prefetch_related("members__user")
    for chat in private:
        others = [m for m in chat.members.all() if m.id != profile.id]
        item = {
            "id": str(chat.id),
            "name": chat.name or ", ".join(m.user.get_username() for m in others),
            "unread": unread(chat),
        }
        if not chat.name and len(others) == 1:
            item["contact"] = _contact(profile, others[0])
            item["peer_id"] = str(others[0].id)
            item["avatar"] = avatar_url(others[0])
            item["online"] = is_online(others[0].id)
        conversations.append(item)

    incoming = (
        profile.conversations.filter(requested_by__isnull=False)
        .exclude(requested_by=profile)
        .exclude(requested_by__in=blocked_ids(profile))
        .select_related("requested_by__user")
    )
    requests = [
        {
            "id": str(c.id),
            "name": c.requested_by.user.get_username(),
            "peer_id": str(c.requested_by_id),
            "avatar": avatar_url(c.requested_by),
        }
        for c in incoming
    ]
    return render(
        request,
        "Chat",
        props={
            "communities": list(communities.values()),
            "conversations": conversations,
            "requests": requests,
            "me": request.user.get_username(),
        },
    )


def _json_body(request):
    try:
        data = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


@login_required
@require_http_methods(["GET", "POST"])
def channel_messages(request, channel_id):
    """History and HTTP fallback for sending when WebSockets are unavailable."""
    profile, _ = Profile.objects.get_or_create(user=request.user)
    channel = get_object_or_404(channels_for(profile), id=channel_id)
    mark_online(profile.id)

    if request.method == "POST":
        data = _json_body(request)
        if data is None:
            return JsonResponse({"error": "Invalid request."}, status=400)
        body = str(data.get("body", "")).strip()
        if not body:
            return JsonResponse({"error": "Message cannot be empty."}, status=400)
        if len(body) > MAX_MESSAGE_LENGTH:
            return JsonResponse({"error": "Message is too long."}, status=400)
        message = post_message(channel, profile, body)
        return JsonResponse({"message": serialize(message)}, status=201)

    latest = channel.messages.select_related("author__user").order_by("-created_at")[:50]
    return JsonResponse({"messages": [serialize(m) for m in reversed(latest)]})


@login_required
@require_POST
def channel_message_action(request, channel_id, message_id):
    """HTTP fallback for edit, delete, and react when WebSockets are unavailable."""
    profile, _ = Profile.objects.get_or_create(user=request.user)
    channel = get_object_or_404(channels_for(profile), id=channel_id)
    mark_online(profile.id)
    data = _json_body(request)
    if data is None:
        return JsonResponse({"error": "Invalid request."}, status=400)
    action = data.get("action")
    if action not in ("edit", "delete", "react"):
        return JsonResponse({"error": "Unknown action."}, status=400)
    body = str(data.get("body", "")).strip()
    if len(body) > MAX_MESSAGE_LENGTH:
        return JsonResponse({"error": "Message is too long."}, status=400)
    change_message(channel, profile, action, message_id, body)
    return JsonResponse({"ok": True})


@login_required
@require_POST
def mark_read(request, channel_id):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    channel = get_object_or_404(channels_for(profile), id=channel_id)
    ReadState.objects.update_or_create(
        profile=profile, channel=channel, defaults={"last_read_at": timezone.now()}
    )
    return JsonResponse({"ok": True})
