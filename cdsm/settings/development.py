"""Local development settings. Never use this module in production."""

import os

from .base import *  # noqa: F401,F403
from cdsm.config import env_bool

DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
SERVE_MEDIA = env_bool("DJANGO_SERVE_MEDIA", DEBUG)

if not SECRET_KEY:
    SECRET_KEY = "dev-only-insecure-key-change-me-before-deploying"

if not ALLOWED_HOSTS:
    ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]

# No Redis needed locally: Celery uses an in-memory broker and runs tasks
# eagerly unless overridden, and the cache/session fallback is in-memory/db.
CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "").strip() or "memory://"
CELERY_TASK_ALWAYS_EAGER = os.environ.get("CELERY_TASK_ALWAYS_EAGER", "1") == "1"
CELERY_TASK_EAGER_PROPAGATES = True
