"""Chat attachments, kept in a private Backblaze B2 bucket through its S3 API."""

import io
import logging
import uuid
from pathlib import Path
from urllib.parse import quote

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.db.models import Sum
from django.db.models.signals import post_delete
from django.dispatch import receiver
from PIL import Image, ImageOps

from core.models import Message

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
USER_QUOTA_BYTES = 50 * 1024 * 1024
TARGET_IMAGE_BYTES = 200 * 1024
MAX_PIXELS = 30_000_000
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp"}
DOCUMENT_TYPES = {
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

logger = logging.getLogger(__name__)


class AttachmentError(Exception):
    pass


def _client():
    # "https://s3.us-west-004.backblazeb2.com" -> "us-west-004"
    region = settings.B2_ENDPOINT.split("//")[-1].split(".")[1]
    return boto3.client(
        "s3",
        endpoint_url=settings.B2_ENDPOINT,
        region_name=region,
        aws_access_key_id=settings.B2_KEY_ID,
        aws_secret_access_key=settings.B2_APPLICATION_KEY,
        # Newer boto3 adds checksums that some S3-compatible services reject.
        config=Config(
            signature_version="s3v4",
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )


def _compress_image(upload) -> bytes:
    """Shrink to a WebP, which also drops hidden data such as GPS location."""
    try:
        image = Image.open(upload)
        if image.width * image.height > MAX_PIXELS:
            raise AttachmentError("That image is too large.")
        image = ImageOps.exif_transpose(image).convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise AttachmentError("That file is not an image we can read.") from exc
    image.thumbnail((1600, 1600))
    quality = 80
    while True:
        out = io.BytesIO()
        image.save(out, "WEBP", quality=quality)
        if out.tell() <= TARGET_IMAGE_BYTES or max(image.size) <= 400:
            return out.getvalue()
        if quality > 40:
            quality -= 15
        else:
            image.thumbnail((image.width * 3 // 4, image.height * 3 // 4))


def store(profile, upload) -> dict:
    """Upload a file and return the Message fields that describe it."""
    if not all((settings.B2_ENDPOINT, settings.B2_BUCKET, settings.B2_KEY_ID,
                settings.B2_APPLICATION_KEY)):
        raise AttachmentError("File sharing is not set up yet.")
    if upload.size > MAX_UPLOAD_BYTES:
        raise AttachmentError("Files must be under 5 MB.")

    name = Path(upload.name).name[-100:]
    suffix = Path(name).suffix.lower()
    if suffix in IMAGE_TYPES:
        data, content_type, suffix = _compress_image(upload), "image/webp", ".webp"
        name = f"{Path(name).stem}.webp"
    elif suffix in DOCUMENT_TYPES:
        data, content_type = upload.read(), DOCUMENT_TYPES[suffix]
    else:
        raise AttachmentError("Send a picture, PDF, Word, Excel or text file.")

    used = Message.objects.filter(author=profile).aggregate(total=Sum("file_size"))["total"] or 0
    if used + len(data) > USER_QUOTA_BYTES:
        raise AttachmentError("Your 50 MB of file space is full. Delete some files first.")

    key = f"{uuid.uuid4().hex}{suffix}"
    try:
        _client().put_object(
            Bucket=settings.B2_BUCKET, Key=key, Body=data, ContentType=content_type
        )
    except (BotoCoreError, ClientError) as exc:
        logger.exception("Attachment upload failed")
        raise AttachmentError("Upload failed. Please try again.") from exc
    return {"file_key": key, "file_name": name, "file_size": len(data)}


def download_url(message) -> str:
    """A link that works for one minute. Only hand it out after checking access."""
    params = {"Bucket": settings.B2_BUCKET, "Key": message.file_key}
    if not message.file_key.endswith(".webp"):
        params["ResponseContentDisposition"] = f"attachment; filename*=UTF-8''{quote(message.file_name)}"
    return _client().generate_presigned_url("get_object", Params=params, ExpiresIn=60)


@receiver(post_delete, sender=Message)
def delete_file(sender, instance, **kwargs):
    if not instance.file_key:
        return
    try:
        _client().delete_object(Bucket=settings.B2_BUCKET, Key=instance.file_key)
    except (BotoCoreError, ClientError, IndexError, ValueError):
        logger.warning("Could not delete attachment %s", instance.file_key)
