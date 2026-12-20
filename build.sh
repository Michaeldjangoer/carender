#!/usr/bin/env bash
# Build script used by Render.com (and handy on any server).
# The Render blueprint sets DJANGO_SETTINGS_MODULE=cdsm.settings.production
# (and DJANGO_DEBUG=0); local builds without those use development settings.
set -o errexit

pip install --upgrade pip
pip install -r requirements.txt

python manage.py check --deploy --fail-level WARNING
python manage.py collectstatic --noinput
python manage.py migrate --noinput
