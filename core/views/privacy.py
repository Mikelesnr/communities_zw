"""Message requests, blocking and contact sharing."""

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from core.models import Block, Channel, ContactShare, Profile
from core.services.chat import channels_for
from core.services.live import notify
from core.views.community import _body, _error


def _other(chat, profile):
    return get_object_or_404(chat.members.exclude(id=profile.id))


@login_required
@require_POST
def answer_request(request, channel_id):
    """Accept a request, or block the other person in any one-to-one chat."""
    profile = get_object_or_404(Profile, user=request.user)
    chat = get_object_or_404(Channel, id=channel_id, zone=None, name="", members=profile)
    other = _other(chat, profile)
    action = _body(request).get("action")
    if action == "accept" and chat.requested_by_id == other.id:
        chat.requested_by = None
        chat.save(update_fields=["requested_by"])
        notify([other.id], {})
    elif action == "block":
        Block.objects.get_or_create(blocker=profile, blocked=other)
        ContactShare.objects.filter(owner=profile, viewer=other).delete()
    else:
        return _error("Unknown action.")
    return JsonResponse({"ok": True})


@login_required
@require_POST
def share_contact(request, channel_id):
    profile = get_object_or_404(Profile, user=request.user)
    # channels_for leaves out pending and blocked chats, so only real contacts qualify.
    chat = get_object_or_404(channels_for(profile), id=channel_id, zone=None, name="")
    data = _body(request)
    ContactShare.objects.update_or_create(
        owner=profile,
        viewer=_other(chat, profile),
        defaults={"email": data.get("email") is True, "phone": data.get("phone") is True},
    )
    return JsonResponse({"ok": True})
