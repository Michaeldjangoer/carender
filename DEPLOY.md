# Deploying CDSM to Render

Step-by-step runbook for deploying `Michaeldjangoer/cdsm` on Render. See
`README.md` ("Deploying to Render.com" and "Configuration") for the full
environment-variable reference.

## What Render runs

- **Build command:** `bash build.sh`
  - installs `requirements.txt`
  - runs `python manage.py check --deploy --fail-level WARNING` with production settings
  - runs `python manage.py collectstatic --noinput` (served by WhiteNoise)
  - runs `python manage.py migrate --noinput`
- **Start command:**
  `gunicorn cdsm.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 120`
- **Settings:** `DJANGO_SETTINGS_MODULE=cdsm.settings.production` and `DJANGO_DEBUG=0`.
  Production is fail-closed: it will not start without a unique 50+ character
  `DJANGO_SECRET_KEY`, explicit `DJANGO_ALLOWED_HOSTS`, valid `DATABASE_URL` and
  `https://`-only `DJANGO_CSRF_TRUSTED_ORIGINS`.
- **Media:** `render.yaml` sets `DJANGO_SERVE_MEDIA=true` so one Render web service can
  serve avatars, resumes, marketplace covers and visible post images. Project files are
  never served by that route; they stay behind `/post/<id>/download/` and
  `/post/<id>/model/`. Leave `DJANGO_SERVE_MEDIA` off only when a CDN/object storage
  serves media directly.

## Before you start

1. Push `main` to `https://github.com/Michaeldjangoer/cdsm` (Render deploys from GitHub).
2. Create a **Render PostgreSQL** instance: Dashboard → **New → Postgres**. Choose a
   region and plan, create it, then copy its **Internal Database URL** (or External URL
   if connecting from outside Render). It starts with `postgres://`.
3. Decide where uploads will live. Render's free web instance has an ephemeral disk, so
   uploaded files disappear on every deploy/restart. For real content:
   - **Paid Render Disk (simplest):** attach a disk mounted at `/var/data` (requires a
     paid instance plan) and set `DJANGO_MEDIA_ROOT=/var/data/media`. Because a disk is
     attached to one instance, keep the web service at one instance.
   - **Object storage (best for scaling):** point `DJANGO_MEDIA_STORAGE_BACKEND` and
     `DJANGO_MEDIA_STORAGE_OPTIONS` at an S3-compatible backend (add that backend package
     to `requirements.txt` first) and set `DJANGO_SERVE_MEDIA=false`.
   - Keeping the free plan is fine for a test, but uploaded media and local SQLite data
     will not survive a redeploy.

## Option A — new service with the Blueprint (recommended)

1. In Render: **New → Blueprint**.
2. Connect GitHub and select `Michaeldjangoer/cdsm` (branch `main`).
3. Render reads `render.yaml` and shows the `cdsm` web service. When prompted, paste the
   PostgreSQL **Internal Database URL** into `DATABASE_URL`. Leave optional prompts
   (`REDIS_URL`, `CELERY_BROKER_URL`, `DJANGO_MEDIA_ROOT`) blank unless you are using
   them.
4. Click **Apply**. Render creates the service and starts the first build.
5. Check the service URL. The blueprint defaults to `https://cdsm.onrender.com`. If the
   service got a different hostname (Render hostnames are globally unique), open
   **Environment** and set:
   - `DJANGO_ALLOWED_HOSTS=<your-host>.onrender.com` — comma-separated, no scheme, no `*`
   - `DJANGO_CSRF_TRUSTED_ORIGINS=https://<your-host>.onrender.com` — absolute `https://`
   Save; Render redeploys automatically. If you later add a custom domain, add it to both
   values too (comma-separated: e.g. `cdsm.onrender.com,yourdomain.com` and
   `https://cdsm.onrender.com,https://yourdomain.com`).
6. Watch the deploy log until `check --deploy` reports no issues, `collectstatic` and
   `migrate` finish, and Gunicorn is listening.
7. Create the Django admin user: service → **Shell** →
   `python manage.py createsuperuser`.

## Option B — connect an existing Render service

1. Dashboard → your service → **Settings**:
   - **Repository:** `Michaeldjangoer/cdsm`, branch `main`
   - **Build Command:** `bash build.sh`
   - **Start Command:**
     `gunicorn cdsm.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 120`
2. **Environment** → add the required variables:

   | Variable | Value |
   | --- | --- |
   | `DJANGO_SETTINGS_MODULE` | `cdsm.settings.production` |
   | `DJANGO_DEBUG` | `0` |
   | `DJANGO_SECRET_KEY` | Unique random string, at least 50 characters (use Render's Generate button) |
   | `DJANGO_ALLOWED_HOSTS` | Exact service hostname, e.g. `cdsm.onrender.com` (no `https://`, no `*`) |
   | `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://<your-host>.onrender.com` (must be `https://`) |
   | `DATABASE_URL` | PostgreSQL Internal Database URL from the database page |
   | `PYTHON_VERSION` | `3.13.7` |
   | `RATE_LIMIT_TRUST_X_FORWARDED_FOR` | `true` |
   | `DJANGO_SERVE_MEDIA` | `true` (unless object storage/CDN serves media) |

3. **Save Changes** → **Manual Deploy → Deploy latest commit** (use **Clear build cache &
   deploy** if the first build picked up old settings).
4. Open **Shell** and run `python manage.py createsuperuser`.
5. If you need persistent uploads, attach a disk to `/var/data` and set
   `DJANGO_MEDIA_ROOT=/var/data/media`, then redeploy.

## Optional: Redis, background worker and email

These are not required for the site to start, but production background tasks need them.

1. **Redis:** Dashboard → **New → Redis**, copy the Internal URL, and set `REDIS_URL` on
   the web service. Cache/sessions use Redis with a resilient in-memory fallback.
2. **Worker** (processes image previews, purchase receipts and cleanup): New → **Background
   Worker** from the same repo.
   - Build Command: `bash build.sh`
   - Start Command: `celery -A cdsm worker -l info`
   - Copy the web service's `DJANGO_SETTINGS_MODULE`, `DJANGO_SECRET_KEY`,
     `DJANGO_ALLOWED_HOSTS`, `DATABASE_URL`, `REDIS_URL` and `CELERY_BROKER_URL`.
3. **Scheduler:** a second background worker or Render Cron Job running
   `celery -A cdsm beat -l info` (with the same Redis/env) for scheduled cleanup. Without
   a worker, Celery tasks stay queued until a worker starts.
4. **Receipt emails:** set `DJANGO_EMAIL_HOST`, `DJANGO_EMAIL_PORT`, `DJANGO_EMAIL_HOST_USER`,
   `DJANGO_EMAIL_HOST_PASSWORD`, `DJANGO_EMAIL_USE_TLS=1` (or `DJANGO_EMAIL_USE_SSL=1`)
   and `DJANGO_DEFAULT_FROM_EMAIL`.

## Verify the deploy as a real user

1. Open `https://<your-host>.onrender.com/` — the gallery loads over HTTPS; `http://`
   redirects to `https://`. Response headers include `Strict-Transport-Security`,
   `X-Content-Type-Options: nosniff` and `X-Frame-Options: DENY`.
2. **Register** a new account, **log out**, and **log in** with those credentials.
3. **Create a 3D render post with 1–2 images.** The post detail page and gallery card
   show the uploaded images, and clicking an image opens it.
4. **Create a 3D file post** with a small `.blend`/`.zip` upload, then click **Download**
   — the file downloads as an attachment. (For a marketplace listing, only the seller and
   buyers can download.)
5. Open **Seller dashboard → Create video course**, add a title, description, price and
   at least one video link, publish, and confirm the listing page renders.
6. Open **Profile → Edit profile**, add website/Instagram/ArtStation/Behance/LinkedIn links,
   headline and resume text, save, then confirm the link buttons appear in the profile header,
   recent projects appear on the overview, and the Resume tab renders.
7. Optional check in **Shell**:
   `python manage.py check --deploy --fail-level WARNING` should report no issues.

## Common failures

| Symptom | Fix |
| --- | --- |
| Build fails with `ImproperlyConfigured: DATABASE_URL must be set` | Set `DATABASE_URL` on the service and redeploy. |
| Build fails with `DJANGO_SECRET_KEY` / `DJANGO_ALLOWED_HOSTS` / `DJANGO_CSRF_TRUSTED_ORIGINS` | Check each required value: secret 50+ chars, explicit hosts (no `*`), CSRF origins absolute `https://`. |
| `DisallowedHost` / 400 at the service URL | Set `DJANGO_ALLOWED_HOSTS` to the exact hostname shown by Render. |
| `403 CSRF verification failed` on forms | Set `DJANGO_CSRF_TRUSTED_ORIGINS=https://<exact-host>`. |
| Uploaded images 404 or disappear after deploy | On the free plan the disk is ephemeral. Attach a disk and set `DJANGO_MEDIA_ROOT`, or configure object storage; ensure `DJANGO_SERVE_MEDIA=true` when Django serves media. |
| Images still 404 after pointing `DJANGO_MEDIA_ROOT` at the disk | Files uploaded before the change lived in the old root; upload them again. |
| Project-file download returns 403 | Expected when the file is sold through a marketplace listing and the requester is not the seller or a buyer. |
| Purchase receipts never arrive | Configure `DJANGO_EMAIL_*` and run a Celery worker with Redis. |
