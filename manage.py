#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
import sys


def _debug_enabled():
    """Read DEBUG from DJANGO_DEBUG or DEBUG without importing Django/cdsm."""
    for name in ("DJANGO_DEBUG", "DEBUG"):
        raw = os.environ.get(name)
        if raw is None or not raw.strip():
            continue
        return raw.strip().lower() in {"1", "true", "yes", "on"}
    return True


def main():
    """Run administrative tasks."""
    if not os.environ.get("DJANGO_SETTINGS_MODULE"):
        # Development is the default; DJANGO_DEBUG=0 / DEBUG=0 (or an explicit
        # settings module) selects production.
        default_module = (
            "cdsm.settings.development"
            if _debug_enabled()
            else "cdsm.settings.production"
        )
        os.environ["DJANGO_SETTINGS_MODULE"] = default_module
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
