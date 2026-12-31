import logging

from django.contrib.auth.models import User
from django.core import signing
from django.core.cache import cache
from django.core.mail import send_mail
from django.urls import reverse

SALT = "verify-email"
LINK_LIFETIME = 24 * 60 * 60

logger = logging.getLogger(__name__)


def is_verified(profile) -> bool:
    email = profile.user.email
    return bool(email) and profile.verified_email.lower() == email.lower()


def send_verification(request, user) -> bool:
    """Email a signed link. At most one a minute for each account."""
    if not user.email or not cache.add(f"verify-sent:{user.pk}", True, 60):
        return False
    token = signing.dumps({"id": user.pk, "email": user.email}, salt=SALT)
    link = request.build_absolute_uri(reverse("verify-email", args=[token]))
    try:
        send_mail(
            "Confirm your email for communities_zw",
            f"Open this link within 24 hours to confirm your email:\n\n{link}\n",
            None,
            [user.email],
        )
    except Exception:  # signing up must still work when mail is down
        logger.exception("Verification email failed for user %s", user.pk)
        cache.delete(f"verify-sent:{user.pk}")
        return False
    return True


def user_from_token(token: str) -> User | None:
    try:
        data = signing.loads(token, salt=SALT, max_age=LINK_LIFETIME)
    except signing.BadSignature:  # also covers expired links
        return None
    return User.objects.filter(pk=data["id"], email=data["email"]).first()
