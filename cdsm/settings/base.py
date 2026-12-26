"""Shared settings for every CDSM environment.

Pick an explicit module for deployments:
  cdsm.settings.development  - local development and the test suite
  cdsm.settings.production   - deployed servers (DEBUG is always off)

Environment-specific files add defaults and security hardening; secrets are
only read from environment variables.
"""
import json
import os
from pathlib import Path

from celery.schedules import crontab

from cdsm.config import (
    database_config,
    env_bool,
    env_debug,
    env_float,
    env_int,
    env_list,
)

BASE_DIR = Path(__file__).resolve().parents[2]

# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------

# Secrets are read only from unprefixed environment variables so they match
# Render's dashboard names. Production validates the value below.
SECRET_KEY = os.environ.get("SECRET_KEY", "").strip()
SECRET_KEY_FALLBACKS = env_list("SECRET_KEY_FALLBACKS")

# DEBUG is enabled by default for local development. Production overrides this
# to False; setting DJANGO_DEBUG=0 or DEBUG=0 selects production in manage.py.
DEBUG = env_debug(default=True)

ALLOWED_HOSTS = list(
    dict.fromkeys(env_list("DJANGO_ALLOWED_HOSTS") + env_list("ALLOWED_HOSTS"))
)
CSRF_TRUSTED_ORIGINS = list(
    dict.fromkeys(
        env_list("DJANGO_CSRF_TRUSTED_ORIGINS")
        + env_list("CSRF_TRUSTED_ORIGINS")
    )
)

# Whenever debug is disabled (production, or a local production-like run),
# apply the security defaults automatically so deploy checks stay clean.
if not DEBUG:
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    CSRF_COOKIE_SAMESITE = "Lax"
    SECURE_HSTS_SECONDS = env_int("DJANGO_HSTS_SECONDS", 31536000)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool(
        "DJANGO_HSTS_INCLUDE_SUBDOMAINS", True
    )
    SECURE_HSTS_PRELOAD = env_bool("DJANGO_HSTS_PRELOAD", True)
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "same-origin"
    X_FRAME_OPTIONS = "DENY"

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    # Local apps
    "accounts",
    "projects",
    "posts",
    "marketplace",
    "pages",
    "dashboard",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "cdsm.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "cdsm.wsgi.application"

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
DATABASES = {
    "default": database_config(
        DATABASE_URL,
        sqlite_path=BASE_DIR / "db.sqlite3",
        conn_max_age=env_int("DATABASE_CONN_MAX_AGE", 600),
        ssl_require=env_bool("DATABASE_SSL_REQUIRE", False),
        sqlite_timeout=env_int("SQLITE_TIMEOUT", 20),
    )
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
TEST_RUNNER = "cdsm.test_runner.CDSMTestRunner"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ---------------------------------------------------------------------------
# Internationalization
# ---------------------------------------------------------------------------

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# Static and media files
# ---------------------------------------------------------------------------

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = os.environ.get("DJANGO_MEDIA_URL", "media/")
# Override with DJANGO_MEDIA_ROOT in production (e.g. a Render persistent disk).
MEDIA_ROOT = Path(os.environ.get("DJANGO_MEDIA_ROOT", BASE_DIR / "media"))
# Serve uploaded media through Django's media URL when no external web server
# or object storage does it. Disabled by default in production; the Render
# blueprint enables it so a single web service works out of the box.
SERVE_MEDIA = env_bool("DJANGO_SERVE_MEDIA", False)

# Media is served through the named "default" storage alias. Point
# DJANGO_MEDIA_STORAGE_BACKEND (and optional JSON options) at S3/object storage
# without changing upload code. Local development keeps FileSystemStorage.
STORAGES = {
    "default": {
        "BACKEND": os.environ.get(
            "DJANGO_MEDIA_STORAGE_BACKEND",
            "django.core.files.storage.FileSystemStorage",
        ),
        "OPTIONS": json.loads(os.environ.get("DJANGO_MEDIA_STORAGE_OPTIONS", "{}")),
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

# ---------------------------------------------------------------------------
# Auth and sessions
# ---------------------------------------------------------------------------

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "gallery"
LOGOUT_REDIRECT_URL = "gallery"

# ---------------------------------------------------------------------------
# Cache / Redis
# ---------------------------------------------------------------------------

CACHE_URL = (
    os.environ.get("CACHE_URL")
    or os.environ.get("REDIS_URL")
    or ""
).strip()
CACHE_TIMEOUT = env_int("CACHE_TIMEOUT", 300)
CACHE_PAGE_TIMEOUT = env_int("CACHE_PAGE_TIMEOUT", 60)
CACHE_KEY_PREFIX = os.environ.get("CACHE_KEY_PREFIX", "cdsm")

if CACHE_URL:
    CACHES = {
        "default": {
            "BACKEND": os.environ.get(
                "DJANGO_CACHE_BACKEND",
                "cdsm.cache_backends.ResilientRedisCache",
            ),
            "LOCATION": CACHE_URL,
            "TIMEOUT": CACHE_TIMEOUT,
            "KEY_PREFIX": CACHE_KEY_PREFIX,
            "OPTIONS": {
                "socket_connect_timeout": env_float(
                    "CACHE_SOCKET_CONNECT_TIMEOUT", 1.0
                ),
                "socket_timeout": env_float("CACHE_SOCKET_TIMEOUT", 1.0),
                "FAILURE_COOLDOWN": env_float("CACHE_FAILURE_COOLDOWN", 30.0),
            },
        }
    }
    # Sessions are written to the database and mirrored in Redis. If Redis is
    # unreachable the resilient cache falls back to memory and DB sessions
    # keep working.
    SESSION_ENGINE = os.environ.get(
        "DJANGO_SESSION_ENGINE",
        "django.contrib.sessions.backends.cached_db",
    )
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "cdsm-local",
            "TIMEOUT": CACHE_TIMEOUT,
            "KEY_PREFIX": CACHE_KEY_PREFIX,
        }
    }
    SESSION_ENGINE = os.environ.get(
        "DJANGO_SESSION_ENGINE",
        "django.contrib.sessions.backends.db",
    )

# ---------------------------------------------------------------------------
# Rate limiting (fixed-window cache counters)
# ---------------------------------------------------------------------------

RATE_LIMIT_ENABLED = env_bool("RATE_LIMIT_ENABLED", True)
RATE_LIMIT_TRUST_X_FORWARDED_FOR = env_bool("RATE_LIMIT_TRUST_X_FORWARDED_FOR", False)
RATE_LIMITS = {
    # Format: "<max requests>/<window in seconds>"
    "login": os.environ.get("RATE_LIMIT_LOGIN", "10/60"),
    "register": os.environ.get("RATE_LIMIT_REGISTER", "5/3600"),
    "like": os.environ.get("RATE_LIMIT_LIKE", "60/60"),
    "comment": os.environ.get("RATE_LIMIT_COMMENT", "20/60"),
    "follow": os.environ.get("RATE_LIMIT_FOLLOW", "30/60"),
    "purchase": os.environ.get("RATE_LIMIT_PURCHASE", "30/60"),
    "upload": os.environ.get("RATE_LIMIT_UPLOAD", "30/60"),
    "contact": os.environ.get("RATE_LIMIT_CONTACT", "5/3600"),
    "password_reset": os.environ.get(
        "RATE_LIMIT_PASSWORD_RESET", "5/3600"
    ),
}

# ---------------------------------------------------------------------------
# Background tasks (Celery)
# ---------------------------------------------------------------------------

CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "").strip()
CELERY_RESULT_BACKEND = os.environ.get("CELERY_RESULT_BACKEND", "").strip() or None
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_IGNORE_RESULT = CELERY_RESULT_BACKEND is None
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_BEAT_SCHEDULE = {
    "cancel-stale-pending-orders": {
        "task": "marketplace.tasks.cancel_stale_pending_orders",
        "schedule": crontab(hour=3, minute=0),
    },
}

# ---------------------------------------------------------------------------
# Email (notification tasks; override with provider settings in production)
# ---------------------------------------------------------------------------

EMAIL_BACKEND = os.environ.get(
    "DJANGO_EMAIL_BACKEND",
    "django.core.mail.backends.console.EmailBackend",
)
EMAIL_HOST = os.environ.get("DJANGO_EMAIL_HOST", "localhost")
EMAIL_PORT = env_int("DJANGO_EMAIL_PORT", 25)
EMAIL_HOST_USER = os.environ.get("DJANGO_EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("DJANGO_EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("DJANGO_EMAIL_USE_TLS", False)
EMAIL_USE_SSL = env_bool("DJANGO_EMAIL_USE_SSL", False)
EMAIL_TIMEOUT = env_int("DJANGO_EMAIL_TIMEOUT", 10)
DEFAULT_FROM_EMAIL = os.environ.get(
    "DJANGO_DEFAULT_FROM_EMAIL",
    "Carender <no-reply@carender.local>",
)
# Public contact address shown on /contact/. Empty falls back to a safe
# placeholder in pages.views; this is display information, not a credential.
CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "").strip()

# ---------------------------------------------------------------------------
# Uploads
# ---------------------------------------------------------------------------

# Large enough for a 200 MB project file plus multipart overhead in one request,
# while still bounding memory use for non-file form fields. Render's free proxy
# can still cut very slow/large POSTs before Django sees them, so images and
# project files are uploaded separately in the UI.
DATA_UPLOAD_MAX_MEMORY_SIZE = 250 * 1024 * 1024  # 250 MB
# Files over this size stream to a temporary file instead of staying in RAM.
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024  # 10 MB
# Render/Chrome multipart forms include CSRF, fields and file metadata; keep a
# generous field-count cap so they are not mistaken for a form-spam attack.
DATA_UPLOAD_MAX_NUMBER_FIELDS = 1000

# Safety valve so a broken form cannot post thousands of files.
DATA_UPLOAD_MAX_NUMBER_FILES = 30

# Applied by posts.validators.validate_project_file.
MAX_PROJECT_FILE_SIZE = 200 * 1024 * 1024  # 200 MB
MAX_IMAGE_SIZE = 15 * 1024 * 1024  # 15 MB per image
MAX_AVATAR_SIZE = 2 * 1024 * 1024  # 2 MB per avatar
MAX_RESUME_SIZE = 5 * 1024 * 1024  # 5 MB per resume PDF

# ---------------------------------------------------------------------------
# Marketplace
# ---------------------------------------------------------------------------

# Decimal fraction of each sale kept by the platform (0.01 = 1%). Orders store
# their own fee snapshot, so changing this never rewrites past orders.
MARKETPLACE_COMMISSION_RATE = os.environ.get("MARKETPLACE_COMMISSION_RATE", "0.01")
MARKETPLACE_DEFAULT_CURRENCY = os.environ.get("MARKETPLACE_DEFAULT_CURRENCY", "USD")
# Legacy custom adapter override used only when PAYMENT_GATEWAYS_ENABLED is empty.
# Real gateway placeholders are resolved through marketplace.payments.registry.
MARKETPLACE_PAYMENT_ADAPTER = os.environ.get(
    "MARKETPLACE_PAYMENT_ADAPTER", "marketplace.payments.MockPaymentAdapter"
)

# Payment gateway placeholders: disabled by default. A gateway must be listed
# in PAYMENT_GATEWAYS_ENABLED AND have its required settings set before the
# registry will offer it. Empty PAYMENT_GATEWAYS_ENABLED keeps MockPaymentAdapter.
PAYMENT_GATEWAYS_ENABLED = os.environ.get("PAYMENT_GATEWAYS_ENABLED", "")

ZARINPAL_MERCHANT_ID = os.environ.get("ZARINPAL_MERCHANT_ID", "")
ZARINPAL_CALLBACK_URL = os.environ.get("ZARINPAL_CALLBACK_URL", "")
ZARINPAL_SANDBOX = env_bool("ZARINPAL_SANDBOX", True)

PAYPAL_CLIENT_ID = os.environ.get("PAYPAL_CLIENT_ID", "")
PAYPAL_CLIENT_SECRET = os.environ.get("PAYPAL_CLIENT_SECRET", "")
PAYPAL_MODE = os.environ.get("PAYPAL_MODE", "sandbox")

CRYPTO_PROVIDER = os.environ.get("CRYPTO_PROVIDER", "")
CRYPTO_API_KEY = os.environ.get("CRYPTO_API_KEY", "")
CRYPTO_IPN_SECRET = os.environ.get("CRYPTO_IPN_SECRET", "")

IDPAY_API_KEY = os.environ.get("IDPAY_API_KEY", "")
IDPAY_SANDBOX = env_bool("IDPAY_SANDBOX", True)
NEXTPAY_API_KEY = os.environ.get("NEXTPAY_API_KEY", "")
PAYPING_API_KEY = os.environ.get("PAYPING_API_KEY", "")

# Direct bank transfer is hidden/disabled unless explicitly enabled.
MARKETPLACE_DIRECT_BANK_ENABLED = env_bool(
    "MARKETPLACE_DIRECT_BANK_ENABLED", False
)
