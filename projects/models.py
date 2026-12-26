from django.contrib.auth.models import User
from django.db import models
from django.urls import reverse
from django.utils.text import slugify


class Project(models.Model):
    """A collection of mixed car-design content owned by one designer."""

    class Visibility(models.TextChoices):
        PUBLIC = "public", "Public"
        PRIVATE = "private", "Private"

    owner = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="projects",
    )
    title = models.CharField(max_length=160)
    slug = models.SlugField(max_length=200, unique=True, blank=True)
    summary = models.TextField(max_length=600, blank=True)
    visibility = models.CharField(
        max_length=10,
        choices=Visibility.choices,
        default=Visibility.PUBLIC,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["visibility"]),
            models.Index(fields=["owner", "visibility"]),
            models.Index(fields=["-created_at"]),
            models.Index(fields=["visibility", "-created_at"]),
            models.Index(fields=["owner", "visibility", "-created_at"]),
        ]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self._unique_slug()
        super().save(*args, **kwargs)

    def _unique_slug(self):
        base = slugify(self.title)[:180] or "project"
        slug = base
        counter = 2
        while Project.objects.filter(slug=slug).exclude(pk=self.pk).exists():
            suffix = f"-{counter}"
            slug = f"{base[:200 - len(suffix)]}{suffix}"
            counter += 1
        return slug

    def get_absolute_url(self):
        return reverse("project_detail", kwargs={"slug": self.slug})

    @property
    def is_private(self):
        return self.visibility == self.Visibility.PRIVATE

    @property
    def is_public(self):
        return self.visibility == self.Visibility.PUBLIC

    @property
    def cover_image(self):
        """First published, visible image among the project's items, in order."""
        for item in self.items.all():
            if item.is_draft or item.is_hidden:
                continue
            cover = item.cover
            if cover:
                return cover
        return None

    @property
    def cover_url(self):
        """Card cover URL; thumbnails when available, protected when private."""
        for item in self.items.all():
            if item.is_draft or item.is_hidden:
                continue
            cover = item.cover
            if cover:
                if self.is_private:
                    return reverse("post_cover", kwargs={"pk": item.pk})
                return cover.thumbnail_url
        return ""
