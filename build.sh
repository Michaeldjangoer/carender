#!/usr/bin/env bash
# Build script used by Render.com (and handy on any server).
set -o errexit

pip install --upgrade pip
pip install -r requirements.txt

python manage.py collectstatic --noinput
python manage.py migrate --noinput
