"""Lightweight fixed-window rate limiting backed by Django's cache."""

import time
from functools import wraps

from django.conf import settings
from django.core.cache import cache
from django.shortcuts import render


def _parse_limit(raw):
    """Parse '<count>/<window_seconds>' (or a tuple/list) into a pair."""
    if isinstance(raw, (tuple, list)) and len(raw) == 2:
        try:
            return int(raw[0]), int(raw[1])
        except (TypeError, ValueError):
            return None
    if not isinstance(raw, str):
        return None
    try:
        count, window = raw.split("/", 1)
        count, window = int(count.strip()), int(window.strip())
    except (ValueError, AttributeError):
        return None
    if count <= 0 or window <= 0:
        return None
    return count, window


def get_rate_limit(action):
    raw = getattr(settings, "RATE_LIMITS", {}).get(action)
    return _parse_limit(raw)


def client_ip(request):
    if getattr(settings, "RATE_LIMIT_TRUST_X_FORWARDED_FOR", False):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "") or "unknown"


def _scope_for(request, action):
    ip = client_ip(request)
    if action in {"login", "register"}:
        return ip
    if request.user.is_authenticated:
        return f"{ip}:u{request.user.pk}"
    return f"{ip}:anonymous"


def check_rate_limit(request, action):
    """Return ``(allowed, retry_after_seconds)`` for an action."""
    if not getattr(settings, "RATE_LIMIT_ENABLED", True):
        return True, 0
    parsed = get_rate_limit(action)
    if parsed is None:
        return True, 0

    limit, window = parsed
    now = int(time.time())
    window_id = now // window
    key = f"ratelimit:{action}:{_scope_for(request, action)}:{window_id}"
    try:
        added = cache.add(key, 1, timeout=window + 1)
        if added:
            count = 1
        else:
            try:
                count = cache.incr(key)
            except ValueError:
                cache.set(key, 1, timeout=window + 1)
                count = 1
    except Exception:
        # Fail open: cache outages must not lock users out of the site.
        return True, 0

    if count <= limit:
        return True, 0
    retry_after = max(1, window - (now % window))
    return False, retry_after


def rate_limit_response(request, retry_after):
    response = render(
        request,
        "429.html",
        {
            "message": "Too many requests. Please wait a little and try again.",
        },
        status=429,
    )
    response["Retry-After"] = str(retry_after)
    return response


def rate_limit(action, methods=("POST",)):
    """Decorator applying a named rate limit to matching HTTP methods."""

    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if request.method.upper() in {method.upper() for method in methods}:
                allowed, retry_after = check_rate_limit(request, action)
                if not allowed:
                    return rate_limit_response(request, retry_after)
            return view_func(request, *args, **kwargs)

        return wrapped

    return decorator
