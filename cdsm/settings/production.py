"""Production settings.

Security is fail-closed here:
- DEBUG is always False, even if DJANGO_DEBUG=1 is present in the environment.
- A strong SECRET_KEY, explicit ALLOWED_HOSTS and DATABASE_URL are required.
- HTTPS redirect, secure cookies and HSTS headers are enabled.
"""

import logging
import os
from urllib.parse import urlparse

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403
from cdsm.config import env_bool, env_int, env_list

DEBUG = False

if not SECRET_KEY:
    raise ImproperlyConfigured(
        "SECRET_KEY environment variable must be set when using production "
        "settings. Add SECRET_KEY in the Render Environment tab "
        "(or generate one with Django's get_random_secret_key())."
    )

if (
    SECRET_KEY.startswith("django-insecure-")
    or SECRET_KEY.startswith("dev-only")
    or len(SECRET_KEY) < 50
    or len(set(SECRET_KEY)) < 5
):
    raise ImproperlyConfigured(
        "SECRET_KEY must be a unique random value of at least 50 characters, "
        "must contain at least 5 distinct characters, and must not start "
        "with 'django-insecure-' or 'dev-only'."
    )

if not ALLOWED_HOSTS:
    raise ImproperlyConfigured(
        "ALLOWED_HOSTS environment variable must be set when using production "
        "settings (comma-separated hostnames, no scheme)."
    )

if "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured(
        "ALLOWED_HOSTS must list explicit hostnames in production; "
        "'*' is not allowed."
    )

# Always accept Render's service hostnames in production, plus the exact
# hostname Render injects. Custom domains should be listed in ALLOWED_HOSTS.
for _render_host in (
    ".onrender.com",
    os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip(),
):
    if _render_host and _render_host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_render_host)

for _origin in CSRF_TRUSTED_ORIGINS:
    _parsed = urlparse(_origin)
    if _parsed.scheme != "https" or not _parsed.netloc:
        raise ImproperlyConfigured(
            "CSRF_TRUSTED_ORIGINS entries must be absolute https:// "
            f"origins in production (invalid: {_origin!r})."
        )

if not DATABASE_URL:
    raise ImproperlyConfigured(
        "DATABASE_URL must be set when using production settings "
        "(for example a PostgreSQL connection string)."
    )

# Render terminates TLS and forwards X-Forwarded-Proto: https. Trusting it
# here lets Django see the original HTTPS request so SECURE_SSL_REDIRECT does
# not loop and secure cookies work. The proxy must strip client-supplied
# values for this header (Render does).
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

SECURE_HSTS_SECONDS = env_int("DJANGO_HSTS_SECONDS", 31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("DJANGO_HSTS_INCLUDE_SUBDOMAINS", True)
SECURE_HSTS_PRELOAD = env_bool("DJANGO_HSTS_PRELOAD", True)
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

# Media serving is opt-in in production: enable it when Gunicorn is the only
# web server (e.g. DJANGO_SERVE_MEDIA=true on Render); disable it when a CDN or
# object storage serves MEDIA_URL directly.
SERVE_MEDIA = env_bool("DJANGO_SERVE_MEDIA", False)

# Background tasks require a real broker in production (Redis by default).
CELERY_BROKER_URL = (
    os.environ.get("CELERY_BROKER_URL", "").strip()
    or os.environ.get("REDIS_URL", "").strip()
    or "redis://127.0.0.1:6379/1"
)
CELERY_TASK_ALWAYS_EAGER = env_bool("CELERY_TASK_ALWAYS_EAGER", False)
CELERY_TASK_EAGER_PROPAGATES = True

# Email defaults to SMTP in production; configure it from the environment.
EMAIL_BACKEND = os.environ.get(
    "DJANGO_EMAIL_BACKEND",
    "django.core.mail.backends.smtp.EmailBackend",
)

# Password reset and receipt emails need working SMTP. Warn clearly at startup
# instead of crashing when production is still using the localhost default.
_logger = logging.getLogger(__name__)
if "smtp" in EMAIL_BACKEND.lower():
    _smtp_host = (EMAIL_HOST or "").strip().lower()
    if not _smtp_host or _smtp_host in {"localhost", "127.0.0.1", "::1"}:
        _logger.warning(
            "SMTP email is not configured in production (DJANGO_EMAIL_HOST is "
            "unset or points to localhost). Password reset and purchase receipt "
            "emails will not be delivered until DJANGO_EMAIL_* SMTP settings "
            "are provided."
        )

# Fixed-window rate limits are enabled in production unless explicitly disabled.
RATE_LIMIT_ENABLED = env_bool("RATE_LIMIT_ENABLED", True)

# Optional secret rotation keys and trusted origins are read from env by base.
SECRET_KEY_FALLBACKS = env_list("SECRET_KEY_FALLBACKS", SECRET_KEY_FALLBACKS)
