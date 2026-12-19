"""Celery application entry point for background tasks."""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "cdsm.settings.production")

app = Celery("cdsm")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
