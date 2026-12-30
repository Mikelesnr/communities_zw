from django.contrib.auth.decorators import login_required
from inertia import render
from core.models import Profile, Zone, ZoneMembership


@login_required
def dashboard_view(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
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

    return render(
        request,
        "Dashboard",
        props={
            "user": {
                "username": request.user.get_username(),
                "has_oversight": profile.has_global_oversight,
            },
            "zones": zones,
        },
    )
