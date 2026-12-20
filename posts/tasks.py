"""Celery tasks for post media processing."""

import logging
from io import BytesIO

from celery import shared_task
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from PIL import Image, ImageOps, UnidentifiedImageError

from .models import PostImage

logger = logging.getLogger(__name__)


@shared_task(
    autoretry_for=(OSError,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=3,
)
def build_post_image_preview(image_id, max_size=640):
    """Create a downscaled JPEG preview for an uploaded post image.

    Returns the stored preview name (or "" when the image no longer exists,
    its source file is missing or the upload is not a readable image).
    Uploaded originals are left untouched; templates can adopt this preview
    URL later without changing the storage backend. Re-running the task for
    the same image and size deterministically overwrites the same preview.
    """
    try:
        post_image = PostImage.objects.get(pk=image_id)
    except PostImage.DoesNotExist:
        return ""
    if not post_image.image or not post_image.image.name:
        return ""

    try:
        max_size = max(64, int(max_size))
    except (TypeError, ValueError):
        max_size = 640

    if not default_storage.exists(post_image.image.name):
        logger.warning(
            "Skipping preview for post image %s: source file %s is missing",
            post_image.pk,
            post_image.image.name,
        )
        return ""

    try:
        post_image.image.open("rb")
    except FileNotFoundError:
        logger.warning(
            "Skipping preview for post image %s: source file %s is missing",
            post_image.pk,
            post_image.image.name,
        )
        return ""

    try:
        try:
            with Image.open(post_image.image) as source:
                image = ImageOps.exif_transpose(source)
                if image.mode != "RGB":
                    image = image.convert("RGB")
                image.thumbnail((max_size, max_size))
                buffer = BytesIO()
                image.save(buffer, format="JPEG", quality=82, optimize=True)
        except (
            UnidentifiedImageError,
            Image.DecompressionBombError,
            SyntaxError,
            ValueError,
            OSError,
        ) as exc:
            # Corrupt or unsupported uploads will not improve on retry.
            logger.warning(
                "Skipping preview for invalid post image %s: %s",
                post_image.pk,
                exc,
            )
            return ""
    finally:
        post_image.image.close()

    name = f"posts/previews/{post_image.post_id}/{post_image.pk}-{max_size}.jpg"
    if default_storage.exists(name):
        default_storage.delete(name)
    return default_storage.save(name, ContentFile(buffer.getvalue()))
