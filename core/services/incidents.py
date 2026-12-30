import logging
import uuid
from decimal import Decimal
from django.db import IntegrityError, transaction
from django.utils import timezone
from core.models import Channel, IncidentEvent, PanicIncident, Profile, Zone, ZoneMembership
from core.services.chat import post_message

logger = logging.getLogger(__name__)


class IncidentAccessError(PermissionError):
    pass


class IncidentConflictError(RuntimeError):
    pass


def get_approved_membership(profile: Profile, zone: Zone) -> ZoneMembership:
    if profile.has_global_oversight:
        membership = ZoneMembership.objects.filter(profile=profile, zone=zone).first()
        if membership:
            return membership
    membership = ZoneMembership.objects.filter(
        profile=profile,
        zone=zone,
        status=ZoneMembership.Status.APPROVED,
    ).first()
    if not membership and not profile.has_global_oversight:
        raise IncidentAccessError("Approved membership in this zone is required.")
    return membership


@transaction.atomic
def create_or_get_panic_incident(
    *,
    profile: Profile,
    zone: Zone,
    idempotency_key: uuid.UUID,
    latitude: Decimal | None = None,
    longitude: Decimal | None = None,
    accuracy_meters: float | None = None,
    is_silent: bool = False,
    note: str | None = None,
) -> tuple[PanicIncident, bool]:
    """
    Idempotently creates a PanicIncident and records an immutable IncidentEvent.
    Returns (incident, created).
    """
    existing = PanicIncident.objects.filter(idempotency_key=idempotency_key).first()
    if existing:
        return existing, False

    get_approved_membership(profile, zone)

    try:
        with transaction.atomic():
            incident = PanicIncident.objects.create(
                idempotency_key=idempotency_key,
                profile=profile,
                zone=zone,
                status=PanicIncident.Status.TRIGGERED,
                is_silent=is_silent,
                latitude=latitude,
                longitude=longitude,
                accuracy_meters=accuracy_meters,
                note=note,
            )
    except IntegrityError as exc:
        # Either a concurrent retry hit idempotency_key, or the partial unique index
        # one_active_panic_per_profile blocked a second concurrent open panic.
        replay = PanicIncident.objects.filter(idempotency_key=idempotency_key).first()
        if replay:
            return replay, False
        raise IncidentConflictError("An active panic incident already exists for this profile.") from exc

    IncidentEvent.objects.create(
        incident=incident,
        actor=profile,
        event_type=IncidentEvent.EventType.CREATED,
        payload={
            "status": incident.status,
            "is_silent": incident.is_silent,
            "latitude": str(latitude) if latitude is not None else None,
            "longitude": str(longitude) if longitude is not None else None,
            "accuracy_meters": accuracy_meters,
            "created_at": timezone.now().isoformat(),
        },
    )

    # Posted to this neighbourhood's emergency channel only, so nobody outside it sees it.
    channel = Channel.objects.filter(zone=zone, is_emergency=True).first()
    if channel:
        lines = [f"PANIC ALERT{' (silent)' if is_silent else ''} in {zone.name}"]
        if note:
            lines.append(note[:500])
        if latitude is not None and longitude is not None:
            lines.append(f"Location: {latitude}, {longitude}")
        post_message(channel, profile, "\n".join(lines))
    else:
        logger.warning("Zone %s has no emergency channel for incident %s", zone.pk, incident.pk)

    return incident, True
