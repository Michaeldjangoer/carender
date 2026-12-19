"""Celery tasks for post media processing."""

from io import BytesIO

from celery import shared_task
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from PIL import Image, ImageOps

from .models import PostImage


@shared_task
def build_post_image_preview(image_id, max_size=640):
    """Create a downscaled JPEG preview for an uploaded post image.

    Returns the stored preview name (or "" when the image no longer exists).
    Uploaded originals are left untouched; templates can adopt this preview
    URL later without changing the storage backend.
    """
    try:
        post_image = PostImage.objects.get(pk=image_id)
    except PostImage.DoesNotExist:
        return ""
    if not post_image.image:
        return ""

    max_size = max(64, int(max_size))
    post_image.image.open("rb")
    try:
        with Image.open(post_image.image) as source:
            image = ImageOps.exif_transpose(source)
            if image.mode not in ("RGB", "L"):
                image = image.convert("RGB")
            else:
                image = image.convert("RGB")
            image.thumbnail((max_size, max_size))
            buffer = BytesIO()
            image.save(buffer, format="JPEG", quality=82, optimize=True)
    finally:
        post_image.image.close()

    name = f"posts/previews/{post_image.post_id}/{post_image.pk}-{max_size}.jpg"
    if default_storage.exists(name):
        default_storage.delete(name)
    return default_storage.save(name, ContentFile(buffer.getvalue()))
