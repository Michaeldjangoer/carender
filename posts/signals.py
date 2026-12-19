from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from cdsm.caching import (
    GALLERY_CACHE,
    MARKETPLACE_CACHE,
    bump_cache_version,
)

from .models import Comment, Like, Post, PostImage


@receiver([post_save, post_delete], sender=Post)
def invalidate_post_caches(sender, instance, **kwargs):
    # Posts appear in the gallery and can also back marketplace listings.
    bump_cache_version(GALLERY_CACHE, MARKETPLACE_CACHE)


@receiver([post_save, post_delete], sender=PostImage)
def invalidate_image_caches(sender, instance, **kwargs):
    bump_cache_version(GALLERY_CACHE, MARKETPLACE_CACHE)


@receiver([post_save, post_delete], sender=Like)
def invalidate_like_caches(sender, instance, **kwargs):
    bump_cache_version(GALLERY_CACHE)


@receiver([post_save, post_delete], sender=Comment)
def invalidate_comment_caches(sender, instance, **kwargs):
    bump_cache_version(GALLERY_CACHE)
