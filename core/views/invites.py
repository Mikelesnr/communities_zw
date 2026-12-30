import secrets
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from core.models import Profile, Zone, ZoneMembership

INVITE_LIFETIME = timedelta(days=7)


@login_required
@require_POST
def create_invite(request, zone_id):
    membership = get_object_or_404(
        ZoneMembership,
        profile__user=request.user,
        zone_id=zone_id,
        zone__is_active=True,
        status=ZoneMembership.Status.APPROVED,
        zone_role=ZoneMembership.ZoneRole.COMMUNITY_ADMIN,
    )
    zone = membership.zone
    # A new link replaces the old one, which revokes a leaked invite.
    zone.invite_code = secrets.token_urlsafe(16)
    zone.invite_expires_at = timezone.now() + INVITE_LIFETIME
    zone.save(update_fields=["invite_code", "invite_expires_at"])
    url = request.build_absolute_uri(reverse("invite", args=[zone.invite_code]))
    return JsonResponse({"url": url}, status=201)


@login_required
@require_http_methods(["GET", "POST"])
def invite_view(request, code):
    zone = get_object_or_404(
        Zone, invite_code=code, is_active=True, invite_expires_at__gt=timezone.now()
    )
    if request.method == "GET":
        return render(request, "registration/invite.html", {"zone": zone})

    profile, _ = Profile.objects.get_or_create(user=request.user)
    membership, _ = ZoneMembership.objects.get_or_create(profile=profile, zone=zone)
    # An invite must not undo a removal or rejection.
    if membership.status in (ZoneMembership.Status.REMOVED, ZoneMembership.Status.REJECTED):
        raise Http404
    if membership.status == ZoneMembership.Status.PENDING:
        membership.status = ZoneMembership.Status.APPROVED
        membership.approved_at = timezone.now()
        membership.save(update_fields=["status", "approved_at"])
    return redirect("chat")
