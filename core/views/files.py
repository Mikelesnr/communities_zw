from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET, require_POST

from core.models import Message, Profile
from core.services.attachments import AttachmentError, download_url, store
from core.services.chat import channels_for, post_message


@login_required
@require_POST
def upload_file(request, channel_id):
    if not settings.STORED_ATTACHMENTS:
        raise Http404
    profile = get_object_or_404(Profile, user=request.user)
    channel = get_object_or_404(channels_for(profile), id=channel_id)
    # Emergency messages cannot be deleted, so files are not allowed there.
    if channel.is_emergency:
        return JsonResponse({"error": "Files cannot be sent in emergency channels."}, status=400)
    upload = request.FILES.get("file")
    if not upload:
        return JsonResponse({"error": "Choose a file first."}, status=400)
    try:
        stored = store(profile, upload)
    except AttachmentError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    post_message(channel, profile, stored["file_name"], **stored)
    return JsonResponse({"ok": True}, status=201)


@login_required
@require_GET
def download_file(request, message_id):
    profile = get_object_or_404(Profile, user=request.user)
    message = get_object_or_404(
        Message, id=message_id, channel__in=channels_for(profile).values("id")
    )
    if not message.file_key:
        raise Http404
    return HttpResponseRedirect(download_url(message))
