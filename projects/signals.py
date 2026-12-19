from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from cdsm.caching import (
    GALLERY_CACHE,
    MARKETPLACE_CACHE,
    bump_cache_version,
)

from .models import Project


@receiver([post_save, post_delete], sender=Project)
def invalidate_project_caches(sender, instance, **kwargs):
    # Visibility, title and owner changes affect galleries and public listings.
    bump_cache_version(GALLERY_CACHE, MARKETPLACE_CACHE)
