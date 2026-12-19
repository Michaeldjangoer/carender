"""
WSGI config for the CDSM project.

It exposes the WSGI callable as a module-level variable named ``application``.

Production is the default for WSGI servers. Set DJANGO_SETTINGS_MODULE
explicitly if you need another module.
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "cdsm.settings.production")

application = get_wsgi_application()
