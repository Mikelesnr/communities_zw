"""Compress profile pictures and store them in Supabase Storage."""

import io
import logging
import urllib.request
import uuid

from django.conf import settings
from PIL import Image, ImageOps

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 30_000_000
SIZE = 256
MAX_STORED_BYTES = 50 * 1024

logger = logging.getLogger(__name__)


class AvatarError(Exception):
    pass


def compress(upload) -> bytes:
    """Return a small square WebP. Re-encoding also drops EXIF data such as GPS."""
    if upload.size > MAX_UPLOAD_BYTES:
        raise AvatarError("Choose an image under 5 MB.")
    try:
        image = Image.open(upload)
        if image.width * image.height > MAX_PIXELS:
            raise AvatarError("That image is too large.")
        image = ImageOps.exif_transpose(image)  # keep phone photos upright
        image = ImageOps.fit(image.convert("RGB"), (SIZE, SIZE))
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise AvatarError("That file is not an image we can read.") from exc
    # Step the quality down until it fits. Most photos pass on the first try.
    for quality in (80, 65, 50, 35, 20, 5):
        out = io.BytesIO()
        image.save(out, "WEBP", quality=quality)
        if out.tell() < MAX_STORED_BYTES:
            return out.getvalue()
    # Extremely detailed images can still be too big, so shrink the dimensions.
    out = io.BytesIO()
    image.resize((SIZE // 2, SIZE // 2)).save(out, "WEBP", quality=50)
    return out.getvalue()


def _request(method: str, path: str, data: bytes | None = None) -> None:
    key = settings.SUPABASE_SERVICE_ROLE_KEY
    headers = {"apikey": key, "Authorization": f"Bearer {key}"}
    if data:
        headers["Content-Type"] = "image/webp"
    request = urllib.request.Request(
        f"{settings.SUPABASE_URL}/storage/v1/object/{settings.SUPABASE_STORAGE_BUCKET}/{path}",
        data=data,
        method=method,
        headers=headers,
    )
    with urllib.request.urlopen(request, timeout=15):
        pass


def avatar_url(profile) -> str | None:
    if not profile.avatar_path or not settings.SUPABASE_URL:
        return None
    return (
        f"{settings.SUPABASE_URL}/storage/v1/object/public/"
        f"{settings.SUPABASE_STORAGE_BUCKET}/{profile.avatar_path}"
    )


def save_avatar(profile, upload) -> None:
    if not (settings.SUPABASE_URL and settings.SUPABASE_SERVICE_ROLE_KEY):
        raise AvatarError("Picture uploads are not set up yet.")
    data = compress(upload)
    # A random name: it gives nothing away, and browsers never show a stale picture.
    path = f"{uuid.uuid4().hex}.webp"
    try:
        _request("POST", path, data)
    except OSError as exc:
        logger.exception("Avatar upload failed")
        raise AvatarError("Upload failed. Please try again.") from exc
    old, profile.avatar_path = profile.avatar_path, path
    profile.save(update_fields=["avatar_path", "updated_at"])
    if old:
        try:
            _request("DELETE", old)
        except OSError:
            logger.warning("Could not delete old avatar %s", old)
