"""Small helpers for reading environment-driven Django settings."""

import os
from pathlib import Path

import dj_database_url


def env_bool(name, default=False):
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_debug(default=True):
    """Read DEBUG from DJANGO_DEBUG or DEBUG.

    DJANGO_DEBUG takes precedence when both are present. Only explicit false
    values disable debug mode; the default is True for local development and
    production overrides it to False.
    """
    for name in ("DJANGO_DEBUG", "DEBUG"):
        raw = os.environ.get(name)
        if raw is None or not raw.strip():
            continue
        return raw.strip().lower() in {"1", "true", "yes", "on"}
    return default


def env_int(name, default):
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer.") from exc


def env_float(name, default):
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number.") from exc


def env_list(name, default=None):
    raw = os.environ.get(name)
    if raw is None:
        return list(default or [])
    return [item.strip() for item in raw.split(",") if item.strip()]


def database_config(
    url,
    *,
    sqlite_path,
    conn_max_age=600,
    ssl_require=False,
    sqlite_timeout=20,
):
    """Build a Django DATABASES['default'] dict from DATABASE_URL.

    PostgreSQL (and any other URL supported by dj-database-url) gets persistent
    connections with health checks. Local development falls back to SQLite with
    a busy timeout so concurrent requests do not fail immediately.
    """
    if url:
        config = dj_database_url.parse(
            url,
            conn_max_age=conn_max_age,
            conn_health_checks=True,
            ssl_require=ssl_require,
        )
        if config["ENGINE"] == "django.db.backends.sqlite3":
            config["CONN_MAX_AGE"] = 0
            config["CONN_HEALTH_CHECKS"] = False
            config.setdefault("OPTIONS", {}).setdefault("timeout", sqlite_timeout)
        return config

    config = dj_database_url.parse(
        f"sqlite:///{Path(sqlite_path)}",
        conn_max_age=0,
        conn_health_checks=False,
    )
    config.setdefault("OPTIONS", {}).setdefault("timeout", sqlite_timeout)
    return config
