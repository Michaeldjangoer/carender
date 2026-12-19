"""Cache backend that uses Redis when available and falls back gracefully.

Point ``CACHES["default"]["BACKEND"]`` at
``cdsm.cache_backends.ResilientRedisCache``. Django's Redis backend is used
normally. If Redis cannot be reached (or raises mid-request), operations are
served by a process-local memory cache for a short cooldown period instead of
returning a 500 error. This keeps caches optional: a site can boot and serve
requests while Redis is down, and recovers automatically when Redis returns.
"""

import logging
import time

from django.core.cache.backends.locmem import LocMemCache
from django.core.cache.backends.redis import RedisCache, RedisCacheClient
from django.utils.functional import cached_property

logger = logging.getLogger(__name__)


class _ResilientRedisClient:
    def __init__(self, servers, options, failure_cooldown):
        self._primary = RedisCacheClient(servers, **options)
        self._fallback = LocMemCache(
            "cdsm-fallback",
            {
                "TIMEOUT": 300,
                "KEY_PREFIX": "",
                "VERSION": 1,
            },
        )
        self._failure_cooldown = max(float(failure_cooldown), 1.0)
        self._fallback_until = 0.0

    def _call(self, method, *args, **kwargs):
        now = time.monotonic()
        if now >= self._fallback_until:
            try:
                result = getattr(self._primary, method)(*args, **kwargs)
            except Exception as exc:  # redis errors, connection/socket errors, etc.
                self._fallback_until = now + self._failure_cooldown
                logger.warning(
                    "Redis cache unavailable (%s); using in-memory fallback for %.0fs.",
                    exc,
                    self._failure_cooldown,
                )
            else:
                self._fallback_until = 0.0
                return result
        return getattr(self._fallback, method)(*args, **kwargs)

    def get(self, key, default=None):
        return self._call("get", key, default)

    def set(self, key, value, timeout):
        return self._call("set", key, value, timeout)

    def add(self, key, value, timeout):
        return self._call("add", key, value, timeout)

    def touch(self, key, timeout):
        return self._call("touch", key, timeout)

    def delete(self, key):
        return self._call("delete", key)

    def get_many(self, keys):
        return self._call("get_many", keys)

    def has_key(self, key):
        return self._call("has_key", key)

    def incr(self, key, delta):
        return self._call("incr", key, delta)

    def set_many(self, data, timeout):
        return self._call("set_many", data, timeout)

    def delete_many(self, keys):
        return self._call("delete_many", keys)

    def clear(self):
        return self._call("clear")

    def close(self, **kwargs):
        # Closing is best-effort; never raise during request teardown.
        try:
            self._call("close", **kwargs)
        except Exception:
            pass


class ResilientRedisCache(RedisCache):
    """Redis cache with a per-process fallback when Redis is unavailable."""

    def __init__(self, server, params):
        params = dict(params or {})
        options = dict(params.get("OPTIONS") or {})
        self._failure_cooldown = float(options.pop("FAILURE_COOLDOWN", 30.0))
        params["OPTIONS"] = options
        super().__init__(server, params)

    @cached_property
    def _cache(self):
        return _ResilientRedisClient(
            self._servers,
            self._options,
            self._failure_cooldown,
        )
