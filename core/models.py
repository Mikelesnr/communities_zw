import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone


class Zone(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=140, unique=True)
    matrix_space_id = models.CharField(max_length=255, blank=True, null=True)
    invite_code = models.CharField(max_length=64, unique=True, blank=True, null=True)
    invite_expires_at = models.DateTimeField(blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "community"
        verbose_name_plural = "communities"

    def __str__(self) -> str:
        return self.name


class Profile(models.Model):
    # The address that was confirmed. Changing the account email unverifies it.
    verified_email = models.EmailField(blank=True)
    avatar_path = models.CharField(max_length=80, blank=True)
    class Role(models.TextChoices):
        USER = "user", "User"
        GENERAL_STAFF = "general_staff", "General Staff"
        PUBLIC = "public", "Public Responder"
        ADMIN = "admin", "Admin"

    class ServiceType(models.TextChoices):
        POLICE = "police", "Police"
        HOSPITAL = "hospital", "Hospital"
        AMBULANCE = "ambulance", "Ambulance"
        PRIVATE_SECURITY = "private_security", "Private Security"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    matrix_user_id = models.CharField(max_length=255, unique=True, blank=True, null=True)
    role = models.CharField(
        max_length=24,
        choices=Role.choices,
        default=Role.USER,
        db_index=True,
    )
    is_verified = models.BooleanField(default=False, db_index=True)
    organization_name = models.CharField(max_length=160, blank=True, null=True)
    service_type = models.CharField(
        max_length=32,
        choices=ServiceType.choices,
        blank=True,
        null=True,
    )
    phone_number = models.CharField(max_length=32, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at"]

    @property
    def has_global_oversight(self) -> bool:
        return self.role in {self.Role.GENERAL_STAFF, self.Role.ADMIN}

    def __str__(self) -> str:
        return f"{self.user.get_username()} ({self.role})"


class ZoneMembership(models.Model):
    class ZoneRole(models.TextChoices):
        MEMBER = "member", "Member"
        COMMUNITY_ADMIN = "community_admin", "Community Admin"
        RESPONDER_LINK = "responder_link", "Responder Link"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        REMOVED = "removed", "Removed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    profile = models.ForeignKey(
        Profile,
        on_delete=models.CASCADE,
        related_name="zone_memberships",
    )
    zone = models.ForeignKey(
        Zone,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    zone_role = models.CharField(
        max_length=24,
        choices=ZoneRole.choices,
        default=ZoneRole.MEMBER,
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    street_name = models.CharField(max_length=140, blank=True, null=True)
    stand_number = models.CharField(max_length=40, blank=True, null=True)
    approved_by = models.ForeignKey(
        Profile,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_memberships",
    )
    approved_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "zone"],
                name="unique_profile_zone_membership",
            )
        ]
        indexes = [
            models.Index(fields=["zone", "status"]),
        ]

    def approve(self, reviewer: Profile) -> None:
        self.status = self.Status.APPROVED
        self.approved_by = reviewer
        self.approved_at = timezone.now()
        self.save(update_fields=["status", "approved_by", "approved_at"])

    def __str__(self) -> str:
        return f"{self.profile} -> {self.zone} [{self.zone_role}/{self.status}]"


class Channel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    zone = models.ForeignKey(
        Zone,
        on_delete=models.CASCADE,
        related_name="channels",
        blank=True,
        null=True,  # no zone means a DM or group chat between `members`
    )
    members = models.ManyToManyField(Profile, blank=True, related_name="conversations")
    # Set while a direct message is waiting to be accepted.
    requested_by = models.ForeignKey(
        Profile, on_delete=models.CASCADE, blank=True, null=True, related_name="+"
    )
    slug = models.SlugField(max_length=80)
    name = models.CharField(max_length=100, blank=True)
    matrix_room_id = models.CharField(max_length=255, blank=True, null=True)
    is_emergency = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["zone", "slug"],
                name="unique_zone_channel_slug",
            )
        ]
        ordering = ["-is_emergency", "slug"]

    def __str__(self) -> str:
        return f"#{self.slug} ({self.zone.name if self.zone else 'private'})"


class PanicIncident(models.Model):
    class Status(models.TextChoices):
        TRIGGERED = "triggered", "Triggered"
        ACKED = "acked", "Acknowledged"
        EN_ROUTE = "en_route", "En Route"
        RESOLVED = "resolved", "Resolved"
        FALSE_ALARM = "false_alarm", "False Alarm"

    ACTIVE_STATUSES = (
        Status.TRIGGERED,
        Status.ACKED,
        Status.EN_ROUTE,
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    idempotency_key = models.UUIDField(unique=True, editable=False)
    profile = models.ForeignKey(
        Profile,
        on_delete=models.PROTECT,
        related_name="panic_incidents",
    )
    zone = models.ForeignKey(
        Zone,
        on_delete=models.PROTECT,
        related_name="panic_incidents",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.TRIGGERED,
        db_index=True,
    )
    is_silent = models.BooleanField(default=False)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, blank=True, null=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, blank=True, null=True)
    accuracy_meters = models.FloatField(blank=True, null=True)
    note = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["profile"],
                condition=models.Q(status__in=["triggered", "acked", "en_route"]),
                name="one_active_panic_per_profile",
            )
        ]
        indexes = [
            models.Index(fields=["zone", "status", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"Panic {self.id} [{self.status}] in {self.zone.name}"


class IncidentEvent(models.Model):
    class EventType(models.TextChoices):
        CREATED = "created", "Created"
        LOCATION_UPDATED = "location_updated", "Location Updated"
        STATUS_CHANGED = "status_changed", "Status Changed"
        NOTE_ADDED = "note_added", "Note Added"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    incident = models.ForeignKey(
        PanicIncident,
        on_delete=models.CASCADE,
        related_name="events",
    )
    actor = models.ForeignKey(
        Profile,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="incident_events",
    )
    event_type = models.CharField(max_length=32, choices=EventType.choices)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def save(self, *args, **kwargs):
        if self.pk and IncidentEvent.objects.filter(pk=self.pk).exists():
            raise ValueError("IncidentEvent records are immutable and cannot be updated.")
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.event_type} on {self.incident_id}"


class Message(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    channel = models.ForeignKey(Channel, on_delete=models.CASCADE, related_name="messages")
    author = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="messages")
    body = models.TextField(max_length=2000)
    edited_at = models.DateTimeField(blank=True, null=True)
    file_key = models.CharField(max_length=80, blank=True)
    file_name = models.CharField(max_length=110, blank=True)
    file_size = models.PositiveIntegerField(default=0)
    reactions = models.JSONField(default=dict, blank=True)  # {emoji: [usernames]}
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [models.Index(fields=["channel", "-created_at"])]


class ReadState(models.Model):
    """When a person last looked at a channel; newer messages are unread."""

    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="read_states")
    channel = models.ForeignKey(Channel, on_delete=models.CASCADE, related_name="read_states")
    last_read_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["profile", "channel"], name="unique_read_state")
        ]


class Block(models.Model):
    blocker = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="blocks")
    blocked = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="blocked_by")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["blocker", "blocked"], name="unique_block")]


class ContactShare(models.Model):
    """What `owner` has chosen to reveal to `viewer`. No row means nothing."""

    owner = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="shares")
    viewer = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="shared_with_me")
    email = models.BooleanField(default=False)
    phone = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner", "viewer"], name="unique_share")]
