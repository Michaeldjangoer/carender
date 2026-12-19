from django.contrib.auth.models import User
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from cdsm.caching import (
    GALLERY_CACHE,
    MARKETPLACE_CACHE,
    bump_cache_version,
)

from .models import Follow, Profile


@receiver(post_save, sender=User)
def create_profile(sender, instance, created, **kwargs):
    """Every user gets a Profile automatically."""
    if created:
        Profile.objects.create(user=instance)


@receiver(post_save, sender=User)
def invalidate_user_caches(sender, instance, update_fields=None, **kwargs):
    # Login updates only last_login; it does not change visible profile data.
    if update_fields and set(update_fields) <= {"last_login"}:
        return
    bump_cache_version(GALLERY_CACHE, MARKETPLACE_CACHE)


@receiver(post_delete, sender=User)
def invalidate_user_delete_caches(sender, instance, **kwargs):
    bump_cache_version(GALLERY_CACHE, MARKETPLACE_CACHE)


@receiver([post_save, post_delete], sender=Profile)
def invalidate_profile_caches(sender, instance, **kwargs):
    bump_cache_version(GALLERY_CACHE, MARKETPLACE_CACHE)


@receiver([post_save, post_delete], sender=Follow)
def invalidate_follow_caches(sender, instance, **kwargs):
    bump_cache_version(GALLERY_CACHE)
