from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from cdsm.caching import GALLERY_CACHE, MARKETPLACE_CACHE, bump_cache_version

from .models import Product, ProductVideo


@receiver([post_save, post_delete], sender=Product)
def invalidate_product_caches(sender, instance, **kwargs):
    # Product changes update marketplace pages and homepage file/video cards.
    bump_cache_version(GALLERY_CACHE, MARKETPLACE_CACHE)


@receiver([post_save, post_delete], sender=ProductVideo)
def invalidate_course_caches(sender, instance, **kwargs):
    bump_cache_version(GALLERY_CACHE, MARKETPLACE_CACHE)
