import os
import uuid
from datetime import date

from django.contrib.auth.models import User
from django.core.validators import FileExtensionValidator
from django.db import models

from cdsm.validators import HTTP_URL_VALIDATOR


def avatar_upload_path(instance, filename):
    """Collision-free avatar path that keeps the original extension."""
    ext = os.path.splitext(filename)[1].lower()
    today = date.today()
    return f"avatars/{today:%Y/%m}/{uuid.uuid4().hex}{ext}"


def resume_upload_path(instance, filename):
    """Collision-free resume path; only PDF resumes are accepted by the form."""
    ext = os.path.splitext(filename)[1].lower()
    today = date.today()
    return f"resumes/{today:%Y/%m}/{uuid.uuid4().hex}{ext}"


class Profile(models.Model):
    """Extra public information about a user.

    Kept separate from Django's User model so the MVP can grow (avatar,
    links, bio) without touching auth internals.
    """

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    display_name = models.CharField(max_length=80, blank=True)
    headline = models.CharField(max_length=120, blank=True)
    bio = models.TextField(max_length=500, blank=True)
    location = models.CharField(max_length=100, blank=True)
    website = models.URLField(
        max_length=200,
        blank=True,
        validators=[HTTP_URL_VALIDATOR],
    )
    instagram_url = models.URLField(
        max_length=200,
        blank=True,
        validators=[HTTP_URL_VALIDATOR],
        help_text="Instagram profile URL, e.g. https://instagram.com/yourname.",
    )
    artstation_url = models.URLField(
        max_length=200,
        blank=True,
        validators=[HTTP_URL_VALIDATOR],
        help_text="ArtStation profile URL.",
    )
    behance_url = models.URLField(
        max_length=200,
        blank=True,
        validators=[HTTP_URL_VALIDATOR],
        help_text="Behance profile URL.",
    )
    linkedin_url = models.URLField(
        max_length=200,
        blank=True,
        validators=[HTTP_URL_VALIDATOR],
        help_text="LinkedIn profile URL.",
    )
    avatar = models.ImageField(upload_to=avatar_upload_path, blank=True)
    resume = models.TextField(
        blank=True,
        help_text="Markdown resume text (experience, skills, contact).",
    )
    resume_file = models.FileField(
        upload_to=resume_upload_path,
        blank=True,
        validators=[FileExtensionValidator(["pdf"])],
        help_text="Optional PDF resume, up to 5 MB.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.display_name or self.user.username

    @property
    def name(self):
        return self.display_name or self.user.get_full_name() or self.user.username

    @property
    def initial(self):
        return self.name[:1].upper()


class Follow(models.Model):
    follower = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="following",
    )
    following = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="followers",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["following", "-created_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["follower", "following"],
                name="unique_follow",
            ),
            models.CheckConstraint(
                condition=~models.Q(follower=models.F("following")),
                name="prevent_self_follow",
            ),
        ]

    def __str__(self):
        return f"{self.follower.username} follows {self.following.username}"
