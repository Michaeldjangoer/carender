#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
import sys


def main():
    """Run administrative tasks."""
    if not os.environ.get("DJANGO_SETTINGS_MODULE"):
        # Preserve the old DJANGO_DEBUG=0 switch while keeping explicit
        # settings modules available for real deployments.
        debug = os.environ.get("DJANGO_DEBUG", "1") == "1"
        default_module = (
            "cdsm.settings.development" if debug else "cdsm.settings.production"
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
