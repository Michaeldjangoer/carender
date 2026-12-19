"""Versioned cache helpers and cached pagination support."""

import hashlib
import math
import time

from django.conf import settings
from django.core.cache import cache
from django.core.paginator import Paginator

GALLERY_CACHE = "gallery"
MARKETPLACE_CACHE = "marketplace"


def _version_key(domain):
    return f"cdsm:{domain}:version"


def get_cache_version(domain):
    """Return a monotonically increasing generation number for a domain."""
    key = _version_key(domain)
    try:
        value = cache.get(key)
        if value is None:
            cache.add(key, 1, None)
            value = cache.get(key)
        return int(value or 1)
    except Exception:
        return 1


def bump_cache_version(*domains):
    """Invalidate every cached query in the given domains."""
    for domain in domains:
        key = _version_key(domain)
        try:
            try:
                cache.add(key, 1, None)
                cache.incr(key)
            except ValueError:
                # Key vanished between add/incr or backend does not support incr.
                cache.set(key, int(time.time() * 1000), None)
        except Exception:
            # Cache is an optimisation; writes must never fail because of it.
            pass


def versioned_cache_key(domain, *parts):
    raw = "|".join(str(part) for part in parts)
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()
    return f"cdsm:{domain}:v{get_cache_version(domain)}:{digest}"


def page_cache_timeout():
    return max(0, int(getattr(settings, "CACHE_PAGE_TIMEOUT", 60)))


class CachedPaginator(Paginator):
    """Paginator that trusts a cached total count without hitting the DB."""

    def __init__(self, total, per_page, orphans=0):
        super().__init__([], per_page, orphans=orphans)
        self._cached_total = int(total)

    @property
    def count(self):
        return self._cached_total

    @property
    def num_pages(self):
        if self._cached_total == 0 and not self.allow_empty_first_page:
            return 0
        hits = max(1, self.per_page - self.orphans)
        return max(1, math.ceil(self._cached_total / hits))

    @property
    def page_range(self):
        return range(1, self.num_pages + 1)
