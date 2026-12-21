#!/usr/bin/env bash
# Build script used by Render.com (and handy on any server).
# Always use production settings for deployment builds; set DEBUG=0 and the
# required SECRET_KEY, ALLOWED_HOSTS and DATABASE_URL in the service env.
set -o errexit

export DJANGO_SETTINGS_MODULE="${DJANGO_SETTINGS_MODULE:-cdsm.settings.production}"
export DJANGO_DEBUG="${DJANGO_DEBUG:-0}"

pip install --upgrade pip
pip install -r requirements.txt

python manage.py check --deploy --fail-level WARNING
python manage.py collectstatic --noinput
python manage.py migrate --noinput
