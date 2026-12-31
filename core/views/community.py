"""Community admin tools, direct messages and group chats."""

import json
import uuid

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils.text import slugify
from django.views.decorators.http import require_GET, require_POST

from core.services.avatars import avatar_url
from core.services.chat import blocked_ids
from core.services.live import is_online, notify
from core.services.verification import is_verified
from core.models import Channel, Profile, Zone, ZoneMembership

Role = ZoneMembership.ZoneRole
MAX_GROUP_SIZE = 20
MAX_OWNED = 5


def _residents(**filters):
    """Approved memberships, leaving out public service accounts."""
    return ZoneMembership.objects.filter(
        status=ZoneMembership.Status.APPROVED, zone__is_active=True, **filters
    ).exclude(zone_role=Role.RESPONDER_LINK)


def _mine(request, zone_id, **filters):
    return get_object_or_404(_residents(zone_id=zone_id, profile__user=request.user, **filters))


def _neighbours(user):
    """People who share a community with this user: the only ones they can message."""
    zones = _residents(profile__user=user).values("zone")
    shared = _residents(zone__in=zones).values("profile")
    me = Profile.objects.get(user=user)
    found = Profile.objects.filter(id__in=shared).exclude(id=me.id)
    return found.exclude(id__in=blocked_ids(me)).select_related("user")


def _body(request) -> dict:
    try:
        data = json.loads(request.body)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _error(message):
    return JsonResponse({"error": message}, status=400)


@login_required
@require_GET
def people(request):
    found = _neighbours(request.user).order_by("user__username")
    return JsonResponse(
        {
            "people": [
                {"id": str(p.id), "username": p.user.get_username(), "avatar": avatar_url(p),
                 "online": is_online(p.id)}
                for p in found
            ]
        }
    )


@login_required
@require_POST
def create_conversation(request):
    profile = get_object_or_404(Profile, user=request.user)
    if not is_verified(profile):
        return JsonResponse({"error": "Verify your email first, under Account."}, status=403)
    data = _body(request)
    try:
        ids = {uuid.UUID(str(i)) for i in data.get("member_ids", [])}
    except (ValueError, TypeError):
        return _error("Invalid member list.")
    others = list(_neighbours(request.user).filter(id__in=ids))
    if not ids or len(others) != len(ids) or len(ids) >= MAX_GROUP_SIZE:
        return _error("You can only message people in your communities.")

    name = str(data.get("name") or "").strip()[:100]
    if len(others) > 1 and not name:
        return _error("A group needs a name.")

    with transaction.atomic():
        # Groups are limited to people who already accepted a chat with you.
        if len(others) > 1:
            accepted = profile.conversations.filter(zone=None, name="", requested_by=None)
            if any(not accepted.filter(members=other).exists() for other in others):
                return _error("Add only people who have accepted a chat with you.")
        if len(others) == 1:
            name = ""
            # Lock both profiles so two requests cannot create the same DM twice.
            list(Profile.objects.select_for_update().filter(id__in=[profile.id, others[0].id]).order_by("id"))
            existing = (
                Channel.objects.filter(zone=None, name="", members=profile)
                .filter(members=others[0])
                .first()
            )
            if existing:
                return JsonResponse({"id": str(existing.id), "pending": existing.requested_by_id is not None})
        pending = len(others) == 1
        chat = Channel.objects.create(
            zone=None, name=name, slug=uuid.uuid4().hex, requested_by=profile if pending else None
        )
        chat.members.add(profile, *others)
        notify([p.id for p in others], {})
    return JsonResponse({"id": str(chat.id), "pending": pending}, status=201)


@login_required
@require_POST
def create_channel(request, zone_id):
    zone = _mine(request, zone_id, zone_role=Role.COMMUNITY_ADMIN).zone
    slug = slugify(str(_body(request).get("name", "")))[:80]
    if not slug:
        return _error("Enter a channel name.")
    channel, created = Channel.objects.get_or_create(zone=zone, slug=slug, defaults={"name": slug})
    if not created:
        return _error("That channel already exists.")
    return JsonResponse({"id": str(channel.id)}, status=201)


@login_required
@require_GET
def members(request, zone_id):
    _mine(request, zone_id)
    found = _residents(zone_id=zone_id).exclude(profile__user=request.user)
    return JsonResponse(
        {
            "people": [
                {"id": str(m.profile_id), "username": m.profile.user.get_username(), "role": m.zone_role,
                 "avatar": avatar_url(m.profile), "online": is_online(m.profile_id)}
                for m in found.select_related("profile__user").order_by("profile__user__username")
            ]
        }
    )


@login_required
@require_POST
def manage_member(request, zone_id, profile_id):
    _mine(request, zone_id, zone_role=Role.COMMUNITY_ADMIN)
    # Only ordinary members: admins cannot remove each other or themselves.
    target = get_object_or_404(_residents(zone_id=zone_id, profile_id=profile_id, zone_role=Role.MEMBER))
    action = _body(request).get("action")
    if action == "promote":
        target.zone_role = Role.COMMUNITY_ADMIN
    elif action == "remove":
        target.status = ZoneMembership.Status.REMOVED
        # They may have copied the invite link, so revoke it too.
        target.zone.invite_code = None
        target.zone.save(update_fields=["invite_code"])
    else:
        return _error("Unknown action.")
    target.save(update_fields=["zone_role", "status"])
    return JsonResponse({"ok": True})


@login_required
@require_POST
def create_community(request):
    profile = get_object_or_404(Profile, user=request.user)
    if not is_verified(profile):
        return JsonResponse({"error": "Verify your email first, under Account."}, status=403)
    name = str(_body(request).get("name", "")).strip()[:100]
    if not slugify(name):
        return _error("Enter a community name.")
    if Zone.objects.filter(name__iexact=name).exists():
        return _error("A community with that name already exists.")
    if _residents(profile=profile, zone_role=Role.COMMUNITY_ADMIN).count() >= MAX_OWNED:
        return _error(f"You can run at most {MAX_OWNED} communities.")

    with transaction.atomic():
        zone = Zone.objects.create(name=name, slug=f"{slugify(name)}-{uuid.uuid4().hex[:6]}")
        Channel.objects.create(zone=zone, name="general", slug="general")
        Channel.objects.create(zone=zone, name="emergency", slug="emergency", is_emergency=True)
        ZoneMembership.objects.create(
            profile=profile,
            zone=zone,
            zone_role=Role.COMMUNITY_ADMIN,
            status=ZoneMembership.Status.APPROVED,
        )
    return JsonResponse({"id": str(zone.id)}, status=201)


@login_required
@require_POST
def leave_community(request, zone_id):
    mine = _mine(request, zone_id)
    others = _residents(zone_id=zone_id).exclude(id=mine.id)
    only_admin = mine.zone_role == Role.COMMUNITY_ADMIN and not others.filter(
        zone_role=Role.COMMUNITY_ADMIN
    ).exists()
    if only_admin and others.exists():
        return _error("Make someone else an admin before you leave.")
    if not others.exists():
        Zone.objects.filter(id=zone_id).update(is_active=False, invite_code=None)
    mine.delete()
    return JsonResponse({"ok": True})
