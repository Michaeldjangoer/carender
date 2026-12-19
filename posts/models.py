import os
import uuid
from datetime import date

from django.conf import settings
from django.contrib.auth.models import User
from django.db import models

from .validators import validate_project_file


def _safe_upload_path(instance, filename, folder):
    """Return a collision-free path that keeps the original extension."""
    ext = os.path.splitext(filename)[1].lower()
    today = date.today()
    return f"posts/{folder}/{today:%Y/%m}/{uuid.uuid4().hex}{ext}"


def post_image_path(instance, filename):
    return _safe_upload_path(instance, filename, "images")


def post_file_path(instance, filename):
    return _safe_upload_path(instance, filename, "files")


class Post(models.Model):
    author = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="posts",
    )
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    project_file = models.FileField(
        upload_to=post_file_path,
        blank=True,
        validators=[validate_project_file],
        help_text="Optional: .blend, .fbx, .obj, .glb, .zip and more.",
    )
    # Files are stored under a random name to avoid collisions, but the
    # designer's original filename is what people should see/download.
    project_file_original_name = models.CharField(max_length=255, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if self.project_file and not self.project_file_original_name:
            self.project_file_original_name = os.path.basename(
                self.project_file.name.replace("\\", "/")
            )
        super().save(*args, **kwargs)

    @property
    def cover(self):
        """First image in the gallery, or None."""
        images = list(self.images.all())
        return images[0] if images else None

    @property
    def project_file_name(self):
        if not self.project_file:
            return ""
        return self.project_file_original_name or os.path.basename(self.project_file.name)

    @property
    def project_file_extension(self):
        return os.path.splitext(self.project_file.name)[1].lower()


class PostImage(models.Model):
    post = models.ForeignKey(
        Post,
        on_delete=models.CASCADE,
        related_name="images",
    )
    image = models.ImageField(upload_to=post_image_path)
    order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"Image {self.order} of {self.post.title}"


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
