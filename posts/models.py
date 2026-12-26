import os
import uuid
from datetime import date

from django.conf import settings
from django.contrib.auth.models import User
from django.db import models
from django.urls import reverse

from cdsm.validators import HTTP_URL_VALIDATOR

from .validators import validate_project_file


def _safe_upload_path(instance, filename, folder):
    """Return a collision-free path that keeps the original extension."""
    ext = os.path.splitext(filename)[1].lower()
    today = date.today()
    return f"posts/{folder}/{today:%Y/%m}/{uuid.uuid4().hex}{ext}"


def post_image_path(instance, filename):
    return _safe_upload_path(instance, filename, "images")


def post_thumbnail_path(instance, filename):
    return _safe_upload_path(instance, filename, "previews")


def post_file_path(instance, filename):
    return _safe_upload_path(instance, filename, "files")


class Post(models.Model):
    """An atomic content item: a render, sketch, video link, article or 3D file."""

    class Kind(models.TextChoices):
        RENDER_3D = "render3d", "3D Render"
        RENDER_2D = "render2d", "2D Render"
        SKETCH = "sketch", "Sketch"
        VIDEO = "video", "Video"
        ARTICLE = "article", "Article"
        README = "readme", "README"
        FILE = "file", "3D File"

    # Visual kinds need at least one uploaded image.
    VISUAL_KINDS = frozenset({Kind.RENDER_3D, Kind.RENDER_2D, Kind.SKETCH})
    # Long-form kinds render their Markdown body on the detail page.
    BODY_KINDS = frozenset({Kind.ARTICLE, Kind.README})

    author = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="posts",
    )
    kind = models.CharField(
        max_length=20,
        choices=Kind.choices,
        default=Kind.RENDER_3D,
    )
    project = models.ForeignKey(
        "projects.Project",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="items",
    )
    order_in_project = models.PositiveIntegerField(default=0)
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    body = models.TextField(
        blank=True,
        help_text="Markdown for articles and READMEs.",
    )
    project_file = models.FileField(
        upload_to=post_file_path,
        blank=True,
        validators=[validate_project_file],
        help_text="Optional: .blend, .fbx, .obj, .glb, .zip and more.",
    )
    video_url = models.URLField(
        max_length=500,
        blank=True,
        validators=[HTTP_URL_VALIDATOR],
        help_text="External video link (YouTube, Vimeo, etc.).",
    )
    external_url = models.URLField(
        max_length=500,
        blank=True,
        validators=[HTTP_URL_VALIDATOR],
        help_text="External link, e.g. a 3D model on 3DSky.",
    )
    # Files are stored under a random name to avoid collisions, but the
    # designer's original filename is what people should see/download.
    project_file_original_name = models.CharField(max_length=255, blank=True, editable=False)
    is_draft = models.BooleanField(
        default=False,
        help_text="Drafts are only visible to their author until published.",
    )
    is_hidden = models.BooleanField(
        default=False,
        help_text=(
            "Hidden by staff moderation. Hidden posts stay visible only to "
            "their author and are excluded from public discovery."
        ),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["kind"]),
            models.Index(fields=["project", "order_in_project"]),
            models.Index(fields=["-created_at"]),
            models.Index(fields=["author", "-created_at"]),
            models.Index(fields=["author", "kind", "-created_at"]),
            models.Index(fields=["kind", "-created_at"]),
        ]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.project_file:
            self.project_file_original_name = ""
        elif not self.project_file_original_name or not getattr(
            self.project_file, "_committed", True
        ):
            # New uploads are uncommitted until the model saves them; replacing
            # or clearing a project file must not keep the old display name.
            self.project_file_original_name = os.path.basename(
                self.project_file.name.replace("\\", "/")
            )
        super().save(*args, **kwargs)

    @property
    def is_visual(self):
        return self.kind in self.VISUAL_KINDS

    @property
    def is_long_form(self):
        return self.kind in self.BODY_KINDS

    @property
    def is_in_private_project(self):
        return bool(self.project_id and self.project.is_private)

    @property
    def cover(self):
        """First image in the gallery, or None."""
        images = list(self.images.all())
        return images[0] if images else None

    @property
    def cover_url(self):
        """Card cover URL; thumbnails when available, protected for private/draft/hidden."""
        cover = self.cover
        if cover is None:
            return ""
        if self.is_in_private_project or self.is_draft or self.is_hidden:
            return reverse("post_cover", kwargs={"pk": self.pk})
        return cover.thumbnail_url

    @property
    def project_file_name(self):
        if not self.project_file:
            return ""
        return self.project_file_original_name or os.path.basename(self.project_file.name)

    @property
    def project_file_extension(self):
        return os.path.splitext(self.project_file.name)[1].lower()

    @property
    def is_viewable_model(self):
        return (
            bool(self.project_file)
            and self.project_file_extension in {".glb", ".gltf"}
        )


class PostImage(models.Model):
    post = models.ForeignKey(
        Post,
        on_delete=models.CASCADE,
        related_name="images",
    )
    image = models.ImageField(upload_to=post_image_path)
    # Downscaled card thumbnail generated from the upload; empty for legacy
    # images or when the task skipped a missing/corrupt source. Templates fall
    # back to ``image`` through ``thumbnail_url``.
    thumbnail = models.ImageField(
        upload_to=post_thumbnail_path,
        blank=True,
        editable=False,
    )
    order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]
        indexes = [
            models.Index(fields=["post", "order", "id"]),
        ]

    def __str__(self):
        return f"Image {self.order} of {self.post.title}"

    @property
    def thumbnail_url(self):
        """Card-sized image URL, falling back to the original upload."""
        if self.thumbnail:
            return self.thumbnail.url
        return self.image.url if self.image else ""


class Like(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="post_likes",
    )
    post = models.ForeignKey(
        Post,
        on_delete=models.CASCADE,
        related_name="likes",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "post"], name="unique_like_per_user_post")
        ]
        indexes = [models.Index(fields=["post"])]

    def __str__(self):
        return f"{self.user.username} likes {self.post.title}"


class Comment(models.Model):
    post = models.ForeignKey(
        Post,
        on_delete=models.CASCADE,
        related_name="comments",
    )
    author = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="comments",
    )
    body = models.TextField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["post", "created_at"])]

    def __str__(self):
        return f"Comment by {self.author.username} on {self.post.title}"
