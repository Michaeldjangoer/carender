# CDSM — Car Design Social Media

A social gallery for **car designers, concept artists and 3D modelers**.
Share renders, sketches and project files, browse other designers' work, like it,
and download the files behind it.

Built with **Django 5.2**, **SQLite** (swappable to PostgreSQL), **HTML + CSS + vanilla JavaScript**,
and a **Liquid Glass** (glassmorphism) interface written in pure CSS — no frameworks, no CDNs,
no web fonts. Everything is served from your own server, which keeps the app usable on slow or
unstable connections.

---

## Features (Phase 1)

- **Accounts** — register, log in, log out using Django's default `User` model plus a small
  `Profile` (display name, bio, avatar). Logged-in users can edit their own profile and upload,
  replace or remove an avatar (JPG/PNG/WebP/GIF, up to 2 MB).
- **Create a post** — title, description, **one or multiple images**, and an optional **project
  file** (`.blend`, `.fbx`, `.obj`, `.glb`, `.gltf`, `.stl`, `.usdz`, `.max`, `.c4d`, `.ma`, `.mb`,
  `.spp`, `.sbsar`, `.zip`, `.rar`, `.7z`).
- **Gallery** — all posts in a responsive card grid, newest first, with pagination.
- **Post detail** — image carousel (previous / next buttons + dots) for posts with multiple images,
  author avatar and name linked to their profile, description, like button with count, a
  **Download Project File** button when a file exists, and a comments section.
- **Likes** — one like per user per post; click again to remove it.
- **Comments** — logged-in visitors can comment on any post (up to 1000 characters). Comments are
  listed oldest first; the comment author and the post's author can delete a comment. Anonymous
  visitors see a "Log in to comment" link instead of the form.
- **Follow system** — follow or unfollow another designer from their profile page. Profiles show
  follower and following counts (self-follow and duplicate follows are prevented).
- **Personal following feed** — logged-in users get **Latest designs / Following** tabs at the top of
  the gallery. The Following feed shows posts from designers they follow plus their own posts.
- **Profile edit** — `/u/<username>/edit/` lets users update their display name, bio and avatar.
  Editing someone else's profile is forbidden (403).
- **Profile** — public page listing all posts by a user, their avatar, design/follower/following
  stats, follow button (or Edit profile / New design shortcuts for the owner), and a shortcut to
  upload.
- **Consistent navigation bar** on every page: logo → Gallery, Upload, Profile, and Log in / Sign up
  or Log out.
- **Responsive** — works on desktop, tablet and mobile.
- **Admin** — all models are registered in Django admin (`/admin/`) for moderation and cleanup.

### Performance choices for slow connections

- No external requests at all — no CDN, no Google Fonts, no analytics. One small CSS file and one
  ~5 KB JS file.
- Gallery images are lazy-loaded (`loading="lazy"`) and cards are paginated (12 per page).
- On the post detail page, only the first image is loaded immediately; other carousel images are
  lazy-loaded through `data-src` only when the visitor navigates to them (plus the neighbouring
  slides are preloaded).
- The glass effect uses CSS `backdrop-filter` with a solid-colour fallback for browsers that don't
  support it, and respects `prefers-reduced-motion`.
- Every important action (like, download, upload, paginate) is a plain HTML form or link, so the
  site still works even if JavaScript fails to load.

---

## Project structure

```
cdsm/
├── manage.py
├── requirements.txt
├── build.sh                  # Render build script (install, collectstatic, migrate)
├── render.yaml               # Render.com blueprint
├── .gitignore
├── cdsm/                     # Project configuration
│   ├── settings.py           # SQLite locally, PostgreSQL via DATABASE_URL
│   ├── urls.py
│   ├── wsgi.py
│   └── asgi.py
├── accounts/                 # Users: profile, avatar, follows, registration, login/logout
│   ├── models.py             # Profile, Follow
│   ├── forms.py              # RegisterForm, StyledLoginForm, ProfileForm
│   ├── signals.py            # Auto-creates a Profile for every new User
│   ├── templates/widgets/    # avatar_input.html (custom clearable avatar widget)
│   ├── views.py
│   └── urls.py
├── posts/                    # Posts, images, likes, comments, downloads
│   ├── models.py             # Post, PostImage, Like, Comment
│   ├── validators.py         # Allowed extensions, file-size limits
│   ├── forms.py              # PostForm (multiple images + project file), CommentForm
│   ├── views.py
│   └── urls.py
├── templates/
│   ├── base.html             # Navigation bar, messages, footer
│   ├── partials/             # field.html, avatar.html, pagination.html
│   ├── posts/                # gallery, post_detail, post_create, _post_card
│   └── accounts/             # login, register, profile, profile_edit
├── static/
│   ├── css/style.css         # Liquid Glass design system
│   └── js/app.js             # Carousel, image previews, avatar preview, message fade
├── media/                    # Uploaded images/files (created at runtime, not in git)
└── db.sqlite3                # Local database (created by migrate, not in git)
```

### Data model

| Model | Purpose |
| --- | --- |
| `auth.User` | Django's built-in user (username, email, password). |
| `accounts.Profile` | One-to-one with `User`: `display_name`, `bio`, `avatar`. Created automatically. |
| `accounts.Follow` | `follower` → `following` unique pair, with a check constraint preventing self-follow. |
| `posts.Post` | `author`, `title`, `description`, optional `project_file` (+ original filename). |
| `posts.PostImage` | Images belonging to a post, ordered (`order`), stored in `media/posts/images/YYYY/MM/`. |
| `posts.Like` | Unique `(user, post)` pair. Like count is computed, never stored twice. |
| `posts.Comment` | `post`, `author`, `body` (max 1000 chars), timestamps; newest models ordered oldest first. |

Avatars are stored under `media/avatars/YYYY/MM/` with collision-free random names. The original
filename extension is preserved and checked against a narrow image allowlist.

Uploaded files get a random name on disk (so two designers can both upload `car.blend` without
clashing), while the original filename is kept for display and for the download header.

---

## Run locally

Requires **Python 3.11+** (developed and tested on Python 3.13).

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Then open <http://127.0.0.1:8000/>.

> If PowerShell blocks the activation script, either run
> `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` first, or skip activation and use
> `.\.venv\Scripts\python.exe manage.py runserver` directly.

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

### Create an admin account (optional)

```bash
python manage.py createsuperuser
```

Then visit <http://127.0.0.1:8000/admin/>.

---

## Pages and URLs

| URL | Page | Access |
| --- | --- | --- |
| `/` | Home / Gallery | Public |
| `/post/<id>/` | Post detail | Public |
| `/post/new/` | Create new post | Logged in (otherwise redirected to login) |
| `/?feed=following` | Personal following feed (falls back to Latest for guests) | Logged in |
| `/post/<id>/like/` | Toggle like (POST) | Logged in |
| `/post/<id>/comment/` | Add a comment (POST) | Logged in |
| `/comment/<id>/delete/` | Delete a comment (POST; comment author or post author) | Logged in |
| `/post/<id>/download/` | Download project file | Public |
| `/u/<username>/` | User profile | Public |
| `/u/<username>/edit/` | Edit own profile (display name, bio, avatar) | Owner only |
| `/u/<username>/follow/` | Toggle follow (POST; self-follow rejected) | Logged in |
| `/login/` | Log in | Public |
| `/register/` | Register | Public |
| `/logout/` | Log out (POST) | Logged in |
| `/admin/` | Django admin | Staff |

---

## Running tests

```bash
python manage.py test
```

71 tests cover registration, login/logout and safe `next` redirects, gallery listing and empty
state, navigation links, post detail content, carousel controls, likes (toggle, anonymous redirect,
method restriction), project-file download headers, upload validation (missing images, too many
images, unsupported project file, fake image bytes), profiles, original-filename preservation,
comments (create, empty/too-long rejection, chronological order, delete permissions, login
prompts), follows (toggle, self-follow blocked, duplicate DB constraint, follower counts, profile
button states), the personal following feed (followed + own posts, unfollowing, anonymous
fallback), profile editing (owner-only 403, validation), and avatar upload/replace/remove
(fake image, narrow extension allowlist, size limit, display on profiles and posts).
Tests use a temporary media directory and never touch your real `media/` folder.

---

## Configuration (environment variables)

All settings have safe local defaults; nothing needs to be configured for development.

| Variable | Default | Purpose |
| --- | --- | --- |
| `DJANGO_DEBUG` | `1` | Set to `0` in production. |
| `DJANGO_SECRET_KEY` | dev-only key | **Required in production** — use a long random string. |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1,[::1]` | Comma-separated hostnames. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | _(empty)_ | Comma-separated origins, e.g. `https://cdsm.onrender.com`. |
| `DATABASE_URL` | local `db.sqlite3` | Any URL supported by `dj-database-url`, e.g. `postgres://user:pass@host:5432/dbname`. |
| `DJANGO_MEDIA_ROOT` | `./media` | Where uploaded images and project files are stored. |

### Switching to PostgreSQL

1. Create a PostgreSQL database (Render, Neon, Supabase, a VPS…).
2. Set `DATABASE_URL=postgres://USER:PASSWORD@HOST:5432/DBNAME` (add `?sslmode=require` if your
   provider needs it).
3. Run `python manage.py migrate`.

No code changes are needed — `settings.py` reads `DATABASE_URL` through `dj-database-url`.

---

## Deploying to Render.com

The repo is ready for Render:

1. Push the project to GitHub.
2. In Render: **New → Blueprint**, select the repository. Render reads `render.yaml`, generates a
   secret key, installs dependencies, runs `collectstatic` and `migrate`, and starts Gunicorn.
3. After the first deploy, open the Render Shell and create an admin user:
   `python manage.py createsuperuser`.

Or create the Web Service manually:

- **Build command:** `bash build.sh`
- **Start command:** `gunicorn cdsm.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 120`

**Important — persistent storage.** Render's free instance has an ephemeral filesystem, so uploaded
media and `db.sqlite3` disappear whenever the service redeploys or restarts. For real use:

- Attach a **persistent disk** (Render paid feature) mounted at, for example, `/var/data`, then set
  `DJANGO_MEDIA_ROOT=/var/data/media`. To also keep SQLite on the disk, set
  `DATABASE_URL=sqlite:////var/data/db.sqlite3` (four slashes for an absolute path).
- Or create a Render **PostgreSQL** instance and set `DATABASE_URL` to its connection string, and
  keep media on a persistent disk (or move to object storage later).

Large uploads: the app accepts images up to 15 MB each (max 10 per post), avatars up to 2 MB and
project files up to 200 MB. Set `MAX_PROJECT_FILE_SIZE` / `MAX_IMAGE_SIZE` / `MAX_AVATAR_SIZE` in
`cdsm/settings.py` if you need different limits.

---

## Design notes

- **Liquid Glass** is implemented in `static/css/style.css`: layered radial-gradient background,
  translucent panels with `backdrop-filter: blur(20px) saturate(150%)`, 1px light borders, inner
  top highlight, soft deep shadows and pill-shaped controls. A `@supports not` fallback swaps the
  translucency for solid panels on browsers without `backdrop-filter`.
- **Icons** are inline SVG (no icon font).
- **Typography** uses the operating system's UI font, so no font files are downloaded.
- **Accessibility**: skip-free simple layout, visible `:focus-visible` rings, labelled controls,
  `aria-pressed` on the like button, `aria-live` on the image counter and messages, keyboard arrows
  work on the image carousel, and `prefers-reduced-motion` disables transitions.

### Deliberately not in Phase 1

Kept out to stay small and reliable:

- Notifications, full-text search, gallery filters, password reset emails.
- **Phase 1.5 (next):** Projects with mixed content (3D/2D renders, sketches, videos, articles,
  `.blend`/`.glb` files or external links), `Post.kind`, Markdown articles/READMEs (sanitized with
  `nh3`), and profile sections/tabs (Projects, 3D Files, Articles, Videos, Resume).
- Marketplace / paid files and a 3D viewer. Three.js is part of the roadmap: the plan is to add a
  **lazy-loaded** viewer on the post detail page for `.glb`/`.gltf` files — serving the library from
  our own static files (not a CDN) and only downloading it when a visitor clicks "View in 3D", so
  gallery and detail pages stay fast on slow connections.
- Real-time upload progress bars/chunked uploads (useful for large `.blend` files on unstable links).

### Where future features plug in

- **Projects / content kinds** → a new `projects` app plus additive `Post` fields (`kind`, `project`
  FK, `order_in_project`, Markdown `body`, `video_url`, `external_url`).
- **Profile sections** → extend `Profile` with headline/location/website/resume fields and derive
  profile tabs from the user's projects and classified posts.
- **Marketplace** → add `price`/`is_for_sale` fields to `Post` or a `Listing` model pointing at
  `Post`; the existing download view is the natural place to add entitlement checks.
- **3D viewer** → extend `post_detail` context with the file URL and add a small module to
  `static/js/`; the detail template already exposes the project file name and extension.
