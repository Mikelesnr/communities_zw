import json
import uuid
from decimal import Decimal, InvalidOperation
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST
from core.models import Profile, Zone
from core.services.incidents import (
    IncidentAccessError,
    IncidentConflictError,
    create_or_get_panic_incident,
)


def _parse_uuid(value: str | None) -> uuid.UUID | None:
    if not value:
        return None
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError):
        return None


def _parse_decimal(value) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


@login_required
@require_POST
def create_panic_case(request):
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON body."}, status=400)

    header_key = request.headers.get("Idempotency-Key")
    idempotency_key = _parse_uuid(header_key or payload.get("idempotency_key"))
    if not idempotency_key:
        return JsonResponse(
            {"error": "Valid UUID Idempotency-Key header is required."},
            status=400,
        )

    zone_id = payload.get("zone_id")
    zone_slug = payload.get("zone_slug")
    if zone_id:
        zone = get_object_or_404(Zone, id=zone_id, is_active=True)
    elif zone_slug:
        zone = get_object_or_404(Zone, slug=zone_slug, is_active=True)
    else:
        return JsonResponse({"error": "zone_id or zone_slug is required."}, status=400)

    profile = getattr(request.user, "profile", None)
    if not isinstance(profile, Profile):
        return JsonResponse({"error": "User profile is missing."}, status=403)

    try:
        incident, created = create_or_get_panic_incident(
            profile=profile,
            zone=zone,
            idempotency_key=idempotency_key,
            latitude=_parse_decimal(payload.get("latitude")),
            longitude=_parse_decimal(payload.get("longitude")),
            accuracy_meters=payload.get("accuracy_meters"),
            is_silent=bool(payload.get("is_silent", False)),
            note=payload.get("note"),
        )
    except IncidentAccessError as exc:
        return JsonResponse({"error": str(exc)}, status=403)
    except IncidentConflictError as exc:
        return JsonResponse({"error": str(exc)}, status=409)

    return JsonResponse(
        {
            "id": str(incident.id),
            "idempotency_key": str(incident.idempotency_key),
            "zone_id": str(incident.zone_id),
            "status": incident.status,
            "is_silent": incident.is_silent,
            "created_at": incident.created_at.isoformat(),
        },
        status=201 if created else 200,
    )
