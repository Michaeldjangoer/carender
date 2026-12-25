import os

from PIL import Image, UnidentifiedImageError
from django.conf import settings
from django.core.exceptions import ValidationError

# Formats a car designer / 3D artist is likely to share.
PROJECT_FILE_EXTENSIONS = {
    ".blend", ".fbx", ".obj", ".glb", ".gltf", ".stl", ".usdz",
    ".max", ".c4d", ".ma", ".mb", ".spp", ".sbsar",
    ".zip", ".rar", ".7z",
}

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
IMAGE_FORMATS = {"JPEG", "PNG", "WEBP", "GIF"}
MAX_IMAGE_DIMENSION = 12000
MAX_IMAGE_PIXELS = 50_000_000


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


def validate_image_content(file):
    """Verify the bytes are a supported image and small enough to decode safely."""
    file.seek(0)
    try:
        with Image.open(file) as img:
            if img.format not in IMAGE_FORMATS:
                raise ValidationError(
                    "Unsupported image format. Allowed: JPG, PNG, WebP, GIF."
                )
            width, height = img.size
            if (
                max(width, height) > MAX_IMAGE_DIMENSION
                or width * height > MAX_IMAGE_PIXELS
            ):
                raise ValidationError(
                    f"Image is too large ({width} x {height} pixels). "
                    f"Maximum is {MAX_IMAGE_DIMENSION} px per side and "
                    f"{MAX_IMAGE_PIXELS // 1_000_000} megapixels."
                )
            # Parses the file structure without decoding every pixel.
            img.verify()
    except Image.DecompressionBombError as exc:
        raise ValidationError("Image dimensions are too large to process safely.") from exc
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValidationError("this does not look like a valid image file.") from exc
    finally:
        file.seek(0)
