"""Celery tasks for post media processing."""

import logging
from io import BytesIO
from urllib.parse import urlparse

from celery import shared_task
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from PIL import Image, ImageOps, UnidentifiedImageError, features

from .models import PostImage

logger = logging.getLogger(__name__)

# Gallery cards display at most ~640px wide, so 640px thumbnails stay sharp on
# high-density screens without shipping the full-size original to lists.
POST_IMAGE_PREVIEW_MAX_SIZE = 640
PREVIEW_QUALITY = 82


def _encode_preview(image):
    """Return ``(bytes, extension)`` for the card thumbnail format."""
    buffer = BytesIO()
    if features.check("webp"):
        image.save(buffer, format="WEBP", quality=PREVIEW_QUALITY, method=4)
        return buffer.getvalue(), ".webp"
    image.save(buffer, format="JPEG", quality=PREVIEW_QUALITY, optimize=True)
    return buffer.getvalue(), ".jpg"


@shared_task(
    autoretry_for=(OSError,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=3,
)
def build_post_image_preview(image_id, max_size=POST_IMAGE_PREVIEW_MAX_SIZE):
    """Create a downscaled thumbnail for an uploaded post image.

    Stores the preview on ``PostImage.thumbnail`` and returns its stored name
    (or "" when the image no longer exists, its source file is missing or the
    upload is not a readable image). Uploaded originals are left untouched;
    post detail pages keep serving them directly while list/card templates use
    the thumbnail. Re-running the task for the same image and size
    deterministically overwrites the same preview file.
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
        max_size = POST_IMAGE_PREVIEW_MAX_SIZE

    if not default_storage.exists(post_image.image.name):
        logger.warning(
            "Skipping preview for post image %s: source file %s is missing",
            post_image.pk,
            post_image.image.name,
        )
        return ""

    try:
        post_image.image.open("rb")
    except OSError:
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
                image.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
                preview_bytes, extension = _encode_preview(image)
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

    name = (
        f"posts/previews/{post_image.post_id}/{post_image.pk}"
        f"-{max_size}{extension}"
    )
    old_thumbnail = post_image.thumbnail.name if post_image.thumbnail else ""
    if default_storage.exists(name):
        default_storage.delete(name)
    stored_name = default_storage.save(name, ContentFile(preview_bytes))
    PostImage.objects.filter(pk=post_image.pk).update(thumbnail=stored_name)
    if old_thumbnail and old_thumbnail != stored_name:
        try:
            if default_storage.exists(old_thumbnail):
                default_storage.delete(old_thumbnail)
        except OSError:
            logger.warning(
                "Could not remove outdated preview %s for post image %s",
                old_thumbnail,
                post_image.pk,
            )
    return stored_name


def _run_post_image_preview(image_id, max_size):
    """Run the preview task in-process, never raising to the upload flow."""
    try:
        return build_post_image_preview.apply(args=[image_id, max_size]).get()
    except Exception:
        logger.exception("Could not build preview for post image %s", image_id)
        return ""


def schedule_post_image_preview(image_id, max_size=POST_IMAGE_PREVIEW_MAX_SIZE):
    """Queue thumbnail creation, falling back to synchronous work if needed.

    Celery is used when a real broker is configured. Development/tests run
    eagerly, and single-service production deploys without Redis point at the
    localhost fallback broker with no worker, so those run the task inline
    instead of stalling the upload. Thumbnail failures never break an upload.
    """
    broker = (getattr(settings, "CELERY_BROKER_URL", "") or "").strip()
    host = urlparse(broker).hostname if broker else ""
    inline = (
        getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False)
        or not broker
        or broker == "memory://"
        or host in {"localhost", "127.0.0.1", "::1"}
    )
    if inline:
        return _run_post_image_preview(image_id, max_size)
    try:
        build_post_image_preview.apply_async(
            args=[image_id],
            kwargs={"max_size": max_size},
            retry=False,
        )
    except Exception:
        logger.warning(
            "Could not queue preview for post image %s; building it inline.",
            image_id,
        )
        return _run_post_image_preview(image_id, max_size)
    return ""
