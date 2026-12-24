import json
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from core.models import Zone, ZoneMembership
from core.services.matrix import MatrixClient


@login_required
def dashboard_view(request):
    profile = request.user.profile
    memberships = {
        m.zone_id: m.status
        for m in ZoneMembership.objects.filter(profile=profile)
    }
    zones = [
        {
            "id": str(z.id),
            "name": z.name,
            "slug": z.slug,
            "status": memberships.get(z.id, "none"),
        }
        for z in Zone.objects.filter(is_active=True).order_by("name")
    ]

    page_payload = {
        "component": "Dashboard",
        "props": {
            "user": {
                "username": request.user.get_username(),
                "has_oversight": profile.has_global_oversight,
            },
            "zones": zones,
            "matrix_configured": MatrixClient().is_configured,
        },
        "url": request.path,
        "version": "",
    }
    return render(request, "base.html", {"page_json": json.dumps(page_payload)})
