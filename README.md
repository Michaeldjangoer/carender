# CDSM — Car Design Social Media

A social gallery for **car designers, concept artists and 3D modelers**.
Share 3D/2D renders, sketches, external videos, Markdown articles and READMEs, and
downloadable 3D files — collect them into projects, browse other designers' work, like it,
comment on it, and follow the designers you like. Phase 3 adds a small marketplace for selling 3D
files, written articles and simple video courses.

Built with **Django 5.2**, **SQLite** (swappable to PostgreSQL), **HTML + CSS + vanilla JavaScript**,
and a **Liquid Glass** (glassmorphism) interface written in pure CSS — no frameworks, no CDNs,
no web fonts. Everything is served from your own server, which keeps the app usable on slow or
unstable connections.

---

## Features (Phases 1–2)

- **Accounts & profiles** — register, log in, log out using Django's default `User` model plus a
  `Profile` with display name, bio, headline, location, website, avatar, Markdown resume and an
  optional PDF resume. Logged-in users edit only their own profile. Avatars accept
  JPG/PNG/WebP/GIF up to 2 MB; PDF resumes must have a `.pdf` extension, a `%PDF-` header and be
  up to 5 MB. Website links must start with `http://` or `https://`.
- **Profile sections/tabs** — automatically derived from the designer's content (no custom folder
  tables):
  - **Overview** (`/u/<username>/`) — visual designs (3D renders, 2D renders, sketches).
  - **Projects** (`/u/<username>/projects/`) — public projects (plus private projects for the owner).
  - **Articles** (`/u/<username>/articles/`) — Markdown articles and READMEs.
  - **Videos** (`/u/<username>/videos/`) — external video links.
  - **3D Files** (`/u/<username>/files/`) — downloadable 3D files and external 3D file links.
  - **Resume** (`/u/<username>/resume/`) — sanitized Markdown resume and PDF download link.
  Tabs show live counts, active state, and empty states (with owner shortcuts). Followers,
  following and design stats stay in the profile header.
- **Projects** — a project is a public or private collection of mixed content owned by one
  designer. Create, view, edit and delete projects at `/projects/` and `/projects/<slug>/`.
  - Unique, stable slugs generated from the title (with `-2`, `-3` suffixes on collisions).
  - Cover image derived from the first item with an image, in project order.
  - Add items directly from a project page; new items append to the project order.
  - Deleting a project deletes its items and their uploaded files.
  - **Private projects** and all their items are hidden from non-owners in the gallery, search,
    feeds, profiles, post detail, downloads, likes and comments (404/403 as appropriate). The
    owner still sees them with a **Private** badge in project and profile views.
- **Content kinds** — every `Post` has a `kind`:
  | Kind | Requirements / behaviour |
  | --- | --- |
  | **3D Render** (`render3d`) | At least one image; visual gallery/profile card. |
  | **2D Render** (`render2d`) | At least one image; visual gallery/profile card. |
  | **Sketch** (`sketch`) | At least one image; visual gallery/profile card. |
  | **Video** (`video`) | External video link only (YouTube, Vimeo, etc.), `http/https`, opens in a new tab. |
  | **Article** (`article`) | Markdown body rendered safely on the detail page. |
  | **README** (`readme`) | Markdown body rendered safely on the detail page. |
  | **3D File** (`file`) | Uploaded project file (`.blend`, `.glb`, `.fbx`, `.obj`, `.stl`, `.usdz`, `.max`, `.c4d`, `.ma`, `.mb`, `.spp`, `.sbsar`, `.zip`, `.rar`, `.7z`, `.gltf`) **or** an external download link (e.g. 3DSky). |
  Irrelevant fields are cleared on save. Images are optional covers for non-visual kinds,
  and existing images are kept on edit while newly uploaded images are appended.
- **Create, edit and delete posts** — content-type-aware form with progressive JS field
  toggling (works without JS too), client-side image previews, optional existing-image previews on
  edit, and owner-only edit/delete actions on the post detail page.
- **Sanitized Markdown** — articles, READMEs and resumes use the `markdown` library with the
  `extra` and `sane_lists` extensions, then `nh3` sanitizes the HTML against a narrow allowlist.
  Scripts, styles, iframes, event handlers, dangerous attributes and non-http(s)/mailto URLs are
  stripped; safe links get `rel="noopener noreferrer"`.
- **Gallery search & filters** — search across title, description, article/README body, author
  username, display name and project title; filter by content kind; combine search + kind +
  following feed. Search queries are HTML-escaped, invalid kinds are ignored, and pagination
  preserves the active query string via Django's `{% querystring %}` tag.
- **Create a post** — title, description, ordered images, optional project file and project
  assignment. Uploads are validated by extension, size and real image bytes (Pillow).
- **Gallery** — responsive card grid, newest first, pagination, content-kind and project badges,
  and a **Latest designs / Following** feed for logged-in users.
- **Post detail** — image carousel (previous/next buttons + dots), Markdown article/README panel,
  kind-specific hero, external video/file cards, project badge, author links, like button with
  count, download button when a project file exists, and comments.
- **Likes** — one like per user per post; click again to remove it.
- **Comments** — logged-in visitors can comment on any visible post (up to 1000 characters).
  Comments are listed oldest first; the comment author and the post author can delete a comment.
- **Follow system** — follow/unfollow another designer from any profile tab. Self-follow and
  duplicate follows are prevented at both view and database levels.
- **Consistent navigation** — Gallery, Projects, Upload, Profile and auth links.
- **Responsive & accessible** — desktop/tablet/mobile layouts, visible focus rings, labelled
  controls, reduced-motion support, and forms/links that still work without JavaScript.
- **Admin** — all models are registered in Django admin (`/admin/`) for moderation and cleanup.

### 3D Experience (Phase 2, optional and lazy-loaded)

- **Self-hosted Three.js, no CDN** — Three.js r170 (MIT) is vendored under
  `static/js/vendor/three/` (`three.module.min.js`, `GLTFLoader.js`, `BufferGeometryUtils.js`,
  `LICENSE`). Classic gallery/post/profile pages never download it; it is pulled in through a tiny
  import map only when a visitor explicitly opens a 3D feature.
- **Lazy `.glb` / `.gltf` viewer** — posts with an uploaded `.glb` or `.gltf` project file show a
  **View in 3D** panel on the detail page. The viewer loads only after that button is clicked and
  fetches the model through the visibility-checked `/post/<id>/model/` endpoint (inline
  `model/gltf-binary` or `model/gltf+json`; private-project models stay owner-only). Drag to rotate,
  scroll or use the +/- buttons to zoom, arrow keys when focused, Home/Reset; pause when closed,
  scrolled away or the tab is hidden. If WebGL is unavailable or loading fails, the error is shown
  inline and the existing download button still works. External file links are not embedded in the
  viewer (CORS/availability), only uploaded files.
- **Optional 3D gallery at `/gallery-3d/`** — the classic gallery at `/` is unchanged. The 3D page
  offers a mode switcher:
  - **Classic gallery** → `/` (the original responsive card grid).
  - **Cylindrical** (`/gallery-3d/?mode=cylindrical`, default) — cover cards arranged around the
    viewer and auto-rotating like a showroom cylinder.
  - **Spherical** (`/gallery-3d/?mode=spherical`) — cover cards on the surface of a slowly rotating
    3D sphere.
  Post covers are downscaled to at most 640px in the browser before upload to the GPU, small result
  sets cycle around the shape so the stage is never empty, and pagination preserves `mode`.
  The page always renders a classic server-side card grid first; Three.js mounts over it only after
  successful initialization. Drag or use arrow keys to spin, click a card to open its post, use
  **Pause rotation** / **Simple cards**, or **Try 3D anyway** if auto-detected as a weak device.
  Weak-device detection covers missing WebGL, `saveData`, 2G connections, `deviceMemory <= 2`,
  `hardwareConcurrency <= 2` and `prefers-reduced-motion`; reduced motion stays static until the
  visitor resumes rotation, and the original cards remain if JS, WebGL or assets fail.
- **Rotating 3D car background on the landing hero only** — the `/` hero shows a **3D car
  background** button only when WebGL is available. Clicking it lazily imports Three.js and draws a
  small procedural low-poly car that rotates behind the hero at low pixel ratio; no other page
  includes the canvas or script. Clicking again hides the canvas and pauses rendering; it also
  pauses off-screen/in hidden tabs and respects `prefers-reduced-motion` (button appears, static
  car, no auto-spin). With JavaScript disabled or an old browser it simply stays hidden.

### Marketplace (Phase 3)

- **Sell existing content or create a course** — owners can turn an eligible 3D-file post or
  article into a paid listing from the post page (**Sell this post**), or create a standalone
  video course from the seller dashboard. Private-project posts cannot be listed.
- **Marketplace browsing** — `/marketplace/` lists active products with covers, seller names,
  prices and a clear **View & buy** action. Inactive listings are hidden from the public list.
- **Mock checkout** — **Buy** creates a `pending` order and opens a checkout page. The mock
  gateway marks it `paid` and stores a payment reference; buyers can also cancel a pending order.
  No real money is charged. The payment adapter is isolated behind
  `marketplace.payments.PaymentAdapter`, so a real gateway can replace the mock later.
- **Order snapshots** — each order stores `amount`, `currency`, `commission_rate` and
  `platform_fee` at creation time. Changing the commission percentage later never rewrites old
  orders. The default commission is **1%** and is configurable.
- **Buyer access** — after a paid order, article bodies, project-file downloads and the lazy 3D
  model viewer unlock; course lesson links are visible only to buyers and the seller. Direct
  `/post/<id>/download/` and `/post/<id>/model/` requests also enforce the entitlement.
- **Seller dashboard** — `/marketplace/seller/` lists the seller's products with sales count,
  gross sales, platform fees, net earnings, active/inactive state, recent sales, and manage links.
- **Storage-ready media** — course covers use Django's default media storage alias. The backend
  and options are environment-configurable (`DJANGO_MEDIA_STORAGE_BACKEND`,
  `DJANGO_MEDIA_STORAGE_OPTIONS`, `DJANGO_MEDIA_URL`), so Phase 4 can move media to object storage
  without changing upload code.

### Performance choices for slow connections

- No external requests at all — no CDN, no Google Fonts, no analytics. Classic pages load one CSS
  file and a small (~6 KB) vanilla JS file; Three.js (about 0.8 MB of vendored source total) lives
  in separate lazy chunks and is not requested until a visitor clicks a 3D control.
- Gallery and profile cards are paginated (12 per page); gallery images are lazy-loaded.
- On the post detail page, only the first image is loaded immediately; other carousel images are
  lazy-loaded through `data-src` only when the visitor navigates to them (plus neighbouring slides).
- The glass effect uses CSS `backdrop-filter` with a solid-colour fallback, and respects
  `prefers-reduced-motion`.
- Search/filter is a plain GET form; pagination and tabs are regular links; likes, comments,
  follows and deletions are plain HTML forms.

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
│   ├── settings.py           # SQLite locally, PostgreSQL via DATABASE_URL, upload limits
│   ├── validators.py         # Shared http/https URL validator
│   ├── urls.py
│   ├── wsgi.py
│   └── asgi.py
├── accounts/                 # Users: profile fields, resume PDF, follows, auth
│   ├── models.py             # Profile, Follow
│   ├── forms.py              # RegisterForm, StyledLoginForm, ProfileForm
│   ├── signals.py            # Auto-creates a Profile for every new User
│   ├── templates/widgets/    # avatar_input.html (custom clearable avatar/resume widget)
│   ├── views.py              # Auth + profile overview/tabs + profile edit
│   └── urls.py
├── projects/                 # Project containers with public/private visibility
│   ├── models.py             # Project (slug, visibility, cover)
│   ├── forms.py              # ProjectForm
│   ├── views.py              # CRUD + add item
│   ├── urls.py
│   └── tests.py
├── posts/                    # Content items, images, likes, comments, downloads
│   ├── models.py             # Post (kind, project, Markdown, links, file), PostImage, Like, Comment
│   ├── access.py             # Visibility helpers: visible_posts/projects, can_view_*
│   ├── validators.py         # Allowed extensions, file-size limits
│   ├── forms.py              # PostForm (content kinds + images + project), CommentForm
│   ├── templatetags/
│   │   └── cdsm_markdown.py  # Sanitized Markdown template filter
│   ├── utils.py              # File cleanup on delete
│   ├── views.py              # Gallery search/filter, detail, create/edit/delete, like, comment
│   ├── urls.py
│   └── tests.py
├── marketplace/              # Phase 3: paid products, courses, mock checkout, seller dashboard
│   ├── models.py             # Product, ProductVideo, Order (fee/commission snapshots)
│   ├── payments.py           # PaymentAdapter boundary + MockPaymentAdapter
│   ├── services.py           # Order creation, fee calculation, payment/cancel business logic
│   ├── access.py             # Purchase lookups and post-content entitlement helpers
│   ├── forms.py              # Post listing + video course forms/validation
│   ├── views.py              # Listings, product detail, checkout, seller dashboard, manage
│   ├── urls.py
│   ├── migrations/
│   └── tests.py
├── templates/
│   ├── base.html             # Navigation bar, messages, footer, scripts block
│   ├── partials/             # field.html, avatar.html, pagination.html, three_importmap.html
│   ├── posts/                # gallery, gallery_3d, post_detail, post_create, post_confirm_delete, _post_card
│   ├── projects/             # project_list, project_detail, project_form, confirm delete, card
│   ├── marketplace/          # product_list, product_detail, checkout, seller_dashboard, forms
│   └── accounts/             # login, register, profile, profile_edit, profile_projects,
│                             # profile_articles, profile_videos, profile_files, profile_resume
├── static/
│   ├── css/style.css         # Liquid Glass design system + 3D gallery/viewer/hero styles
│   └── js/
│       ├── app.js            # Carousel, image preview, kind field toggle, avatar preview, messages
│       ├── model-viewer.js           # Post-detail entry; imports runtime only on "View in 3D"
│       ├── model-viewer-runtime.js   # Three.js GLTFLoader scene, drag/zoom, cleanup
│       ├── gallery3d.js              # /gallery-3d/ entry, capability checks, fallback controls
│       ├── gallery3d-runtime.js      # Classic card cylinder + sphere Three.js scenes
│       ├── car-background.js         # Landing hero opt-in entry, WebGL probe, toggle
│       ├── car-background-runtime.js # Procedural low-poly rotating car, hero background
│       └── vendor/three/             # Self-hosted Three.js r170 (module core, GLTFLoader,
│                                     # BufferGeometryUtils, MIT LICENSE) — no CDN
├── media/                    # Uploaded images/files/resumes (created at runtime, not in git)
└── db.sqlite3                # Local database (created by migrate, not in git)
```

### Data model

| Model | Purpose |
| --- | --- |
| `auth.User` | Django's built-in user (username, email, password). |
| `accounts.Profile` | One-to-one with `User`: `display_name`, `headline`, `bio`, `location`, `website`, `avatar`, `resume` (Markdown), `resume_file` (PDF). Created automatically. |
| `accounts.Follow` | `follower` → `following` unique pair, with a check constraint preventing self-follow. |
| `projects.Project` | `owner`, `title`, unique `slug`, `summary`, `visibility` (`public`/`private`), timestamps. |
| `posts.Post` | `author`, `kind`, optional `project` + `order_in_project`, `title`, `description`, Markdown `body`, optional `video_url`/`external_url` (http/https only), optional `project_file` (+ original filename), timestamps. |
| `posts.PostImage` | Images belonging to a post, ordered (`order`), stored in `media/posts/images/YYYY/MM/`. |
| `posts.Like` | Unique `(user, post)` pair. Like count is computed, never stored twice. |
| `posts.Comment` | `post`, `author`, `body` (max 1000 chars), timestamps; ordered oldest first. |
| `marketplace.Product` | `seller`, `kind` (`file`/`article`/`course`), optional one-to-one `post`, course `title`/`description`/`cover_image`, `price`, `currency`, `is_active`, timestamps. |
| `marketplace.ProductVideo` | Ordered lesson link (`url`, optional `title`, `order`) belonging to a course. |
| `marketplace.Order` | Buyer/seller and product snapshots, `amount`, `currency`, stored `platform_fee` and `commission_rate`, `payment_status` (`pending`/`paid`/`cancelled`), `payment_reference`, `payment_provider`, `paid_at`, timestamps. |

Avatars are stored under `media/avatars/YYYY/MM/` and resumes under `media/resumes/YYYY/MM/` with
collision-free random names. Original extensions are validated against narrow allowlists (and
resume PDFs are checked for a `%PDF-` header).

Uploaded post files get a random name on disk (so two designers can both upload `car.blend`
without clashing), while the original filename is kept for display and the download header.
Deleting a post or project removes its uploaded image/file files from storage as well.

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
| `/` | Home / Classic gallery with `?q=` search and `?kind=` filter; optional 3D car hero background | Public |
| `/gallery-3d/?mode=classic` | Redirects to the classic gallery `/` | Public |
| `/gallery-3d/` and `?mode=cylindrical` | Optional 3D cylindrical gallery (auto-rotation) with classic fallback | Public; private-project items hidden |
| `/gallery-3d/?mode=spherical` | Optional 3D spherical gallery (auto-rotation) with classic fallback | Public; private-project items hidden |
| `/?feed=following` | Personal following feed (falls back to Latest for guests) | Logged in |
| `/post/new/` | Create new post (kind-aware form) | Logged in (otherwise redirected to login) |
| `/post/<id>/` | Post detail (images/carousel, Markdown, links, optional lazy 3D model viewer, likes, comments) | Public; private-project items owner only |
| `/post/<id>/edit/` | Edit own post | Owner only |
| `/post/<id>/delete/` | Confirm/delete own post | Owner only |
| `/post/<id>/like/` | Toggle like (POST) | Logged in |
| `/post/<id>/comment/` | Add a comment (POST) | Logged in |
| `/comment/<id>/delete/` | Delete a comment (POST; comment author or post author) | Logged in |
| `/post/<id>/download/` | Download project file | Public; private-project items owner only |
| `/post/<id>/model/` | Inline `.glb`/`.gltf` stream for the lazy viewer (GET only) | Same visibility as download; private-project items owner only |
| `/projects/` | Project list (public + own private) | Public |
| `/projects/new/` | Create project | Logged in |
| `/projects/<slug>/` | Project detail with ordered items | Public; private projects owner only |
| `/projects/<slug>/edit/` | Edit own project | Owner only |
| `/projects/<slug>/delete/` | Confirm/delete own project and its item files | Owner only |
| `/projects/<slug>/add/` | Add an item to own project | Owner only |
| `/u/<username>/` | Profile overview: visual designs + section tabs | Public |
| `/u/<username>/projects/` | Profile projects tab | Public (private only for owner) |
| `/u/<username>/articles/` | Profile articles/READMEs tab | Public |
| `/u/<username>/videos/` | Profile videos tab | Public |
| `/u/<username>/files/` | Profile 3D files tab | Public |
| `/u/<username>/resume/` | Profile resume tab (Markdown + PDF) | Public |
| `/u/<username>/edit/` | Edit own profile, avatar, resume and PDF | Owner only |
| `/u/<username>/follow/` | Toggle follow (POST; self-follow rejected) | Logged in |
| `/login/` | Log in | Public |
| `/register/` | Register | Public |
| `/logout/` | Log out (POST) | Logged in |
| `/marketplace/` | Marketplace listings (active products) | Public |
| `/marketplace/p/<uuid>/` | Product detail, preview, buy button and purchased content | Public; inactive listing owner/buyer only |
| `/marketplace/p/<uuid>/buy/` | Create or reuse a pending order (POST) | Logged in |
| `/marketplace/orders/<uuid>/checkout/` | Mock checkout page | Buyer only |
| `/marketplace/orders/<uuid>/pay/` | Complete mock payment (POST) | Buyer only |
| `/marketplace/orders/<uuid>/cancel/` | Cancel a pending order (POST) | Buyer only |
| `/marketplace/seller/` | Seller dashboard: listings, sales, fees and earnings | Logged in |
| `/marketplace/sell/post/<id>/` | List own eligible 3D file or article | Owner only |
| `/marketplace/sell/course/new/` | Create a video course | Logged in |
| `/marketplace/manage/<uuid>/` | Edit own listing or course lessons | Owner only |
| `/admin/` | Django admin | Staff |

---

## Running tests

```bash
python manage.py test
```

Test count: **202 tests** cover registration, login/logout and safe `next` redirects; gallery
listing, empty states, search, content-kind filters, combined filters, query escaping and pagination
query preservation; post detail content, kind-specific hero/link rendering, carousel controls; likes
(toggle, anonymous redirect, method restriction); project-file download headers; upload validation
(missing images, too many images, unsupported project file, fake image bytes); all content kinds
and their field validation; Markdown sanitization (XSS, `script`/`style`/`iframe`, event handlers,
`javascript:`/`data:` URLs, safe links); post editing/deletion and file cleanup; projects CRUD,
unique slugs, covers, adding items, deletion cleanup, and public/private visibility (including
search, profile tabs, feeds, likes/comments/download 404s and owner-only 403s); profiles, original
filename preservation; comments (create, empty/too-long rejection, chronological order, delete
permissions, login prompts); follows (toggle, self-follow blocked, duplicate DB constraint,
follower counts, profile button states); the personal following feed; profile editing (owner-only
403, validation, headline/location/website/resume, Markdown sanitization, PDF upload
extension/header/size checks, resume removal); avatar upload/replace/remove; profile tabs with
counts, active states, empty states and owner/other visibility; and Phase 2: lazy `.glb`/`.gltf`
viewer markup/scripts, inline model endpoint content types/bytes, GET-only restriction, 404s for
non-models/missing/private-project models, owner-only private model access, `/gallery-3d/` default
cylindrical/spherical mode switching, classic redirect, invalid-mode fallback, image-only cards,
server-rendered classic fallback, private-project visibility, mode-preserving pagination, empty
state, landing-hero car background markup only on `/`, and self-hosted Three.js asset presence with
no external CDN references in our templates/scripts. Phase 3 adds 29 marketplace tests: listing
creation for files/articles and courses, private/unsellable post rejection, lesson URL validation,
pending order creation, 1% fee snapshots and commission-change history, mock payment, duplicate
purchase prevention, seller self-purchase rejection, cancellation, payment adapter failure,
buyer/owner access to article bodies, file downloads and 3D models, hidden course lessons,
inactive-listing access, seller dashboard stats and owner-only listing management. Tests use a
temporary media directory and never touch your real `media/` folder.

> On Windows PowerShell the test command may exit with code 1 because Django prints a Whitenoise
> warning about the missing `staticfiles/` directory; the test summary still reports `OK` once
> `collectstatic` has not been run.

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
| `DJANGO_MEDIA_ROOT` | `./media` | Where uploaded images, project files and resumes are stored. |
| `DJANGO_MEDIA_URL` | `media/` | Public base URL for uploaded media. |
| `DJANGO_MEDIA_STORAGE_BACKEND` | `django.core.files.storage.FileSystemStorage` | Storage backend for all media; point at an object-storage backend in Phase 4. |
| `DJANGO_MEDIA_STORAGE_OPTIONS` | `{}` | JSON options passed to the media storage backend. |
| `MARKETPLACE_COMMISSION_RATE` | `0.01` | Decimal fraction kept by the platform (0.01 = 1%). Orders snapshot the rate and fee. |
| `MARKETPLACE_DEFAULT_CURRENCY` | `USD` | Initial currency for listing forms (`USD` or `TOMAN`). |
| `MARKETPLACE_PAYMENT_ADAPTER` | `marketplace.payments.MockPaymentAdapter` | Dotted path to a `PaymentAdapter` implementation. |

Upload limits live in `cdsm/settings.py`:
`MAX_PROJECT_FILE_SIZE` (200 MB), `MAX_IMAGE_SIZE` (15 MB per image, max 10 per upload),
`MAX_AVATAR_SIZE` (2 MB) and `MAX_RESUME_SIZE` (5 MB).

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
   secret key, installs dependencies (`markdown` and `nh3` are in `requirements.txt`), runs
   `collectstatic` and `migrate`, and starts Gunicorn.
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

In production Django does not serve `/media/` itself by default; configure your web server or
object storage to serve uploaded files, and keep private-project files protected at that layer
too. Uploaded `.glb`/`.gltf` previews are streamed through the protected `/post/<id>/model/` view;
classic and 3D gallery cards still load their cover image URLs directly, so the same private-media
protection applies to them. `collectstatic` copies and (with Manifest/compressed storage) compresses
the vendored Three.js files alongside the rest of `static/`. When `DJANGO_DEBUG=0`, settings also
enable secure cookies, SSL redirect (configurable via `DJANGO_SECURE_SSL_REDIRECT`),
`X_FRAME_OPTIONS=DENY`, and optional HSTS via `DJANGO_HSTS_SECONDS`.

---

## Design notes

- **Liquid Glass** is implemented in `static/css/style.css`: layered radial-gradient background,
  translucent panels with `backdrop-filter: blur(20px) saturate(150%)`, 1px light borders, inner
  top highlight, soft deep shadows and pill-shaped controls. A `@supports not` fallback swaps the
  translucency for solid panels on browsers without `backdrop-filter`.
- **Icons** are inline SVG (no icon font).
- **Typography** uses the operating system's UI font, so no font files are downloaded.
- **Accessibility**: visible `:focus-visible` rings, labelled controls, `aria-pressed` on the like
  button, `aria-current="page"` on active tabs/links, `aria-live` on the image counter and messages,
  keyboard arrows on the image carousel, and `prefers-reduced-motion` disables transitions.
- **Security**: server-side ownership/visibility checks on every mutation and detail/download/like/
  comment route; CSRF protection on all POST forms; autoescaping plus `nh3` Markdown sanitization;
  strict `http/https` URL validation; upload extension/size/content checks; private projects return
  404 to non-owners; cross-user edits return 403.

### Deliberately out of scope so far

Kept out to stay small and reliable:

- Notifications, password reset emails, full-text search engine.
- Real-time upload progress bars / chunked uploads (useful for large `.blend` files on unstable
  connections).
- Custom profile folders/ordering — profile sections are derived automatically from post kinds and
  projects.
- Draco/Meshopt-compressed glTF decoding and `.blend`/`.fbx` in-browser rendering — the self-hosted
  viewer loads standard uploaded `.glb`/`.gltf` files with Three.js `GLTFLoader`; external model
  URLs are not embedded because of CORS and availability.
- A fixed uploaded car GLB for the landing hero — the background car is a tiny procedural
  Three.js mesh, opt-in per visit, so it adds no model download.
- 3D gallery cards show posts that have a cover image (as the visible classic gallery cards do);
  pagination is 12 per page and animation runs only while the stage is on screen.

### Where future features plug in

- **Marketplace** → replace `MockPaymentAdapter` with a real gateway implementing `charge(order)`;
  add refunds/payouts on top of the stored order snapshots, and point media storage at object
  storage in Phase 4.
- **Richer 3D viewer** → bundle Three.js `DRACOLoader`/`MeshoptDecoder` next to the vendored core and
  serve compressed uploads through `post_model`; the detail template already emits the protected
  model URL, and `model-viewer-runtime.js` is isolated from the classic gallery.
- **Notifications** → hook into `Follow`, `Like` and `Comment` model creation or views and add a
  notification model/inbox page.
