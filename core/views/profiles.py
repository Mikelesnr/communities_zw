from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET

from core.models import Profile, ZoneMembership
from core.services.avatars import avatar_url
from core.services.chat import blocked_ids
from core.views.chat import _contact


@login_required
@require_GET
def profile_detail(request, profile_id):
    me = get_object_or_404(Profile, user=request.user)
    person = get_object_or_404(Profile.objects.select_related("user"), id=profile_id)
    approved = ZoneMembership.objects.filter(
        status=ZoneMembership.Status.APPROVED, zone__is_active=True
    )
    shared = approved.filter(
        profile=person, zone__in=approved.filter(profile=me).values("zone")
    ).select_related("zone")
    in_a_chat = me.conversations.filter(members=person).exists()
    if person.id in blocked_ids(me) or not (shared or in_a_chat or person == me):
        raise Http404

    # Never add name, email or phone here directly: only _contact applies sharing choices.
    contact = _contact(me, person)
    return JsonResponse(
        {
            "id": str(person.id),
            "username": person.user.get_username(),
            "avatar": avatar_url(person),
            "communities": [m.zone.name for m in shared],
            "email": contact["email"],
            "phone": contact["phone"],
            "is_me": person == me,
        }
    )
