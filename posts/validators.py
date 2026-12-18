import os

from django.conf import settings
from django.core.exceptions import ValidationError

# Formats a car designer / 3D artist is likely to share.
PROJECT_FILE_EXTENSIONS = {
    ".blend", ".fbx", ".obj", ".glb", ".gltf", ".stl", ".usdz",
    ".max", ".c4d", ".ma", ".mb", ".spp", ".sbsar",
    ".zip", ".rar", ".7z",
}

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


def _extension(filename):
    return os.path.splitext(filename or "")[1].lower()


def validate_project_file(file):
    """Allow only supported project archives and cap their size."""
    ext = _extension(file.name)
    if ext not in PROJECT_FILE_EXTENSIONS:
        allowed = ", ".join(sorted(PROJECT_FILE_EXTENSIONS))
        raise ValidationError(
            f"Unsupported project file type '{ext or 'unknown'}'. Allowed: {allowed}."
        )
    if file.size > settings.MAX_PROJECT_FILE_SIZE:
        limit_mb = settings.MAX_PROJECT_FILE_SIZE // (1024 * 1024)
        raise ValidationError(f"Project files must be {limit_mb} MB or smaller.")


def validate_image_extension(file):
    ext = _extension(file.name)
    if ext not in IMAGE_EXTENSIONS:
        allowed = ", ".join(sorted(IMAGE_EXTENSIONS))
        raise ValidationError(f"Unsupported image type '{ext or 'unknown'}'. Allowed: {allowed}.")


def validate_image_size(file):
    if file.size > settings.MAX_IMAGE_SIZE:
        limit_mb = settings.MAX_IMAGE_SIZE // (1024 * 1024)
        raise ValidationError(f"Each image must be {limit_mb} MB or smaller.")
