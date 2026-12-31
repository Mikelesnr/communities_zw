import logging
import secrets

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from core.models import Profile
from core.services.chat import channels_for, post_message
from core.services.meet import MeetError, consent_url, create_meeting

logger = logging.getLogger(__name__)


def _redirect_uri(request):
    return settings.GOOGLE_REDIRECT_URI or request.build_absolute_uri(reverse("meet-callback"))


def _back(channel_id, problem=""):
    suffix = f"&call={problem}" if problem else ""
    return redirect(f"{reverse('chat')}?chat={channel_id}{suffix}")


def _channel(request, channel_id):
    profile = get_object_or_404(Profile, user=request.user)
    # Emergency channels are a record of alerts, not a place for calls.
    channel = get_object_or_404(channels_for(profile), id=channel_id, is_emergency=False)
    return profile, channel


@login_required
@require_POST
def start_call(request, channel_id):
    _channel(request, channel_id)
    if not (settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET):
        return _back(channel_id, "unavailable")
    # The state ties Google's reply to this browser and this chat.
    state = secrets.token_urlsafe(24)
    request.session["meet"] = {"state": state, "channel": str(channel_id)}
    return redirect(consent_url(_redirect_uri(request), state))


@login_required
@require_GET
def meet_callback(request):
    pending = request.session.pop("meet", None)
    if not pending or not secrets.compare_digest(
        pending["state"], request.GET.get("state", "")
    ):
        raise Http404
    code = request.GET.get("code")
    if not code:  # the person pressed Cancel at Google
        return _back(pending["channel"])
    profile, channel = _channel(request, pending["channel"])
    try:
        link = create_meeting(code, _redirect_uri(request))
    except (MeetError, KeyError):
        logger.exception("Could not create a Meet link")
        return _back(channel.id, "failed")
    post_message(channel, profile, f"📞 Join my call: {link}")
    return _back(channel.id)
