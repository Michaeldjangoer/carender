# Carender — Car Design Social Media

**Carender** is the active car-design product in the **Caromputer** family
(Caromputer — cars + computers + people). It is where car designers, concept artists and 3D
modelers share and sell their work. The other Caromputer brands are reserved placeholders for
future products: Carazyer, Carbuilder, Inder, Gamler, Harler, Sofer, Sier and Qumer.

A social gallery for **car designers, concept artists and 3D modelers**.
Share 3D/2D renders, sketches, external videos, Markdown articles and READMEs, and
downloadable 3D files — collect them into projects, browse other designers' work, like it,
comment on it, and follow the designers you like. Phase 3 adds a small marketplace for selling 3D
files, written articles and simple video courses, and Phase 4 adds production-ready settings,
PostgreSQL indexes, Redis caching with a memory fallback, Celery tasks, security hardening and
rate limits.

Built with **Django 5.2**, **SQLite locally / PostgreSQL in production**, **optional Redis**,
**HTML + CSS + vanilla JavaScript**, and a **Liquid Glass** (glassmorphism) interface written in
pure CSS — no frameworks, no CDNs, no web fonts. Everything is served from your own server, which
keeps the app usable on slow or unstable connections.

---

## Features (Phases 1–2)

- **Accounts & profiles** — register, log in, log out and reset a forgotten password using Django's
  default `User` model plus a `Profile` with display name, bio, headline, location, avatar, Markdown
  resume, optional PDF resume, and portfolio/social links (personal website, Instagram, ArtStation,
  Behance, LinkedIn). Password reset uses Django's built-in views at `/password-reset/` with a
  rate-limited request endpoint and a generic "check your email" confirmation that never reveals
  whether an account exists; development uses the console email backend, while production requires
  configured SMTP (a clear startup warning is logged if SMTP is missing). Logged-in users edit only
  their own profile. Avatars accept JPG/PNG/WebP/GIF up to 2 MB; PDF resumes must have a `.pdf`
  extension, a `%PDF-` header and be up to 5 MB. Website and social links must start with `http://`
  or `https://` and appear as compact, accessible link buttons (`aria-label`,
  `rel="noopener noreferrer"`) in the profile header (also shown in the Resume tab). The profile
  overview and edit page show a small "Profile completeness" checklist (avatar, display name,
  headline, bio, at least one social link, resume) with a percentage; it disappears at 100%.
- **Profile sections/tabs** — automatically derived from the designer's content (no custom folder
  tables):
  - **Overview** (`/u/<username>/`) — up to three recent projects (with a View all link) above the
    designer's visual designs (3D renders, 2D renders, sketches).
  - **Projects** (`/u/<username>/projects/`) — public projects (plus private projects for the owner).
  - **Articles** (`/u/<username>/articles/`) — Markdown articles and READMEs.
  - **Videos** (`/u/<username>/videos/`) — external video links.
  - **3D Files** (`/u/<username>/files/`) — downloadable 3D files and external 3D file links.
  - **Resume** (`/u/<username>/resume/`) — sanitized Markdown resume and PDF download link.
  Tabs show live counts, active state, and empty states (with owner shortcuts). Followers,
  following, design and project stats stay in the profile header; profile project cards omit the
  redundant owner line because every card already belongs to that designer.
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
- **About & Contact pages** — `/about/` explains Carender and links to parent brand
  Caromputer; `/contact/` stores submissions in the database (`pages.ContactMessage`),
  shows the owner email from `CONTACT_EMAIL` (safe placeholder if unset) and is rate
  limited. Footer links to both pages appear on every page.
- **Responsive & accessible** — desktop/tablet/mobile layouts, visible focus rings, labelled
  controls, reduced-motion support, and forms/links that still work without JavaScript.
- **Admin** - all models are registered in Django admin (`/admin/`) for moderation and cleanup.
- **Theme toggle** - a small button in the header switches between the default dark Liquid Glass
  theme and a light theme. The choice is client-side only and persisted in `localStorage`; no
  server-side preference, extra dependency or CDN is involved.
- **Client skeletons** - non-runnable placeholder projects for future cross-platform clients live
  under `clients/android/`, `clients/ios/`, `clients/windows/` and `clients/macos/`. They contain
  no API calls, auth, uploads or marketplace logic yet; see [Client skeletons](#client-skeletons).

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
- **Optional 3D gallery at `/gallery-3d/`** — the full classic gallery at `/gallery/` is
  unchanged. The 3D page offers a mode switcher:
  - **Classic gallery** → `/gallery/` (the original responsive card grid).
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
- **Rotating 3D car background on the classic gallery hero only** — the `/gallery/` hero shows a
  **3D car background** button only when WebGL is available. Clicking it lazily imports Three.js and
  draws a small procedural low-poly car that rotates behind the hero at low pixel ratio; no other
  page includes the canvas or script. The curated landing page at `/` stays lightweight and loads
  no Three.js. Clicking again hides the canvas and pauses rendering; it also pauses off-screen/in
  hidden tabs and respects `prefers-reduced-motion` (button appears, static car, no auto-spin). With
  JavaScript disabled or an old browser it simply stays hidden.

### Curated landing page (Phase C7b)

- `/` is a lightweight, curated landing page: hero intro, latest designs/renders (up to 12),
  articles/READMEs (up to 10), videos (up to 6) and 3D files (up to 6, showing active marketplace
  listing prices when present), each with a "View all" link, plus a join CTA and the footer.
- Full lists keep their own pages: `/gallery/` (classic gallery), `/articles/`, `/videos/` and
  `/files/` — all with 12-per-page pagination, `?q=` search, `?kind=` filters, `?sort=` and the
  logged-in `?feed=following` feed.
- Old `/` gallery links with `?q=`, `?kind=`, `?feed=` (and `?sort=`/`?page=`) permanently redirect
  (`301`) to `/gallery/` with the original query string preserved.
- Landing sections cache ordered post IDs with the versioned gallery cache keys
  (`home:visual`, `home:articles`, `home:videos`, `home:files`) and hydrate fresh cards in a fixed
  number of queries using thumbnails, `loading="lazy"`/`decoding="async"`, and no Three.js or
  external requests. Post, project, profile, like/comment and marketplace signals invalidate the
  shared gallery cache version.
- Drafts, moderator-hidden posts and posts attached to private projects stay hidden from
  non-owners on the landing page and every list; owners can still see their own items (hidden
  posts carry a **Hidden by moderator** badge). Every section/page has a friendly empty state
  with upload/browse actions so a fresh install renders cleanly.

### Admin dashboard (Phase C10)

- **Staff-only `/dashboard/`** — staff and superusers see a **Dashboard** link in the nav bar;
  anonymous visitors are redirected to login and authenticated non-staff users get `403`.
  Django admin stays at `/admin/`. The dashboard uses server-rendered HTML in the same Liquid
  Glass style and responsive tables.
- **Metrics and recent activity** — cards show total users and new users in the last 7 days;
  posts (published/drafts/hidden); projects (public/private); marketplace listings
  (active/inactive); orders (pending/paid/cancelled); paid sales gross grouped by USD and TOMAN;
  total platform fees and net earnings estimate; and open contact messages. Recent lists show
  the latest 20 users, posts, orders, contact messages and paid orders with seller, platform
  fee and seller net breakdown, computed with aggregates/`select_related` to avoid N+1 queries.
- **Moderation toggles** — CSRF-protected POST endpoints let staff hide/unhide posts
  (`Post.is_hidden`), activate/deactivate listings (`Product.is_active`) and mark contact
  messages handled/open (`ContactMessage.is_handled`). Hidden posts are excluded from the
  public gallery, search, feeds, profile tabs, landing sections, 3D gallery and marketplace
  listings; only the author still sees the post with a **Hidden by moderator** badge and cannot
  un-hide it. Draft semantics are unchanged and hidden posts also use protected cover/media
  access for non-owners.
- **Contact management** — `/dashboard/contacts/` lists messages with status (`open`/`handled`),
  email/subject search and inclusive date-range filters, pagination that preserves filters,
  and links to the public `/contact/` page; `/dashboard/contacts/<id>/` shows the full message
  and a handled/unhandled toggle.
- **Read-only health diagnostics** — shows payment gateway summary and mock-only state, Redis
  cache configured (boolean), SMTP configured (boolean) and `SERVE_MEDIA` (boolean). Only
  booleans, gateway names and missing setting names are rendered; secret values and connection
  URLs are never printed.

### Marketplace (Phase 3)

- **Sell existing content or create a course** — owners can turn an eligible 3D-file post or
  article into a paid listing from the post page (**Sell this post**), or create a standalone
  video course from the seller dashboard. Private-project posts cannot be listed.
- **Marketplace browsing** — `/marketplace/` lists active products with covers, seller names,
  prices and a clear **View & buy** action. Inactive listings are hidden from the public list.
- **Checkout & payment gateways** — **Buy** creates a `pending` order and opens a checkout page that
  offers only gateways matching the order currency (`USD` or `TOMAN`). Gateways are disabled by
  default: an empty `PAYMENT_GATEWAYS_ENABLED` keeps `MockPaymentAdapter`, which marks development
  orders `paid` with a mock reference and charges no real money. Real gateway adapters (ZarinPal,
  PayPal, Crypto, IDPay, NextPay, PayPing) are safe placeholders behind the same
  `marketplace.payments.PaymentAdapter` boundary; they make no network calls and raise clear
  `GatewayNotConfigured`/`GatewayNotImplemented` errors until live APIs are implemented. See
  [Payment gateways](#payment-gateways).
- **Order snapshots** — each order stores `amount`, `currency`, `commission_rate` and
  `platform_fee` at creation time. Changing the commission percentage later never rewrites old
  orders. The default commission is **1%** and is configurable.
- **Buyer access** — after a paid order, article bodies, project-file downloads and the lazy 3D
  model viewer unlock; course lesson links are visible only to buyers and the seller. Direct
  `/post/<id>/download/` and `/post/<id>/model/` requests also enforce the entitlement.
- **Seller dashboard** — `/marketplace/seller/` lists the seller's products with sales count,
  gross sales, platform fees, net earnings, active/inactive state, recent sales, and manage links.
- **Direct-bank seller mode (opt-in)** — hidden/disabled unless `MARKETPLACE_DIRECT_BANK_ENABLED`
  is `true`; when enabled, sellers can choose `direct_bank` (0% platform commission), save
  allowed gateways and bank details in the seller dashboard, and buyers see those details on
  eligible product/checkout pages. Bank card numbers and IBANs are masked in admin and never logged.
- **Storage-ready media** — course covers and uploads use Django's default media storage alias. The
  backend and options are environment-configurable (`DJANGO_MEDIA_STORAGE_BACKEND`,
  `DJANGO_MEDIA_STORAGE_OPTIONS`, `DJANGO_MEDIA_URL`), so media can move to object storage without
  changing upload code.

### Scalability & production readiness (Phase 4)

- **Split settings & environment configuration** — `cdsm/settings/base.py` holds shared settings;
  `cdsm/settings/development.py` is the zero-config local default (SQLite, LocMem cache, memory
  Celery broker, eager tasks); `cdsm/settings/production.py` is fail-closed and used by
  `wsgi.py`/`asgi.py`. `manage.py` selects production when `DJANGO_DEBUG` or `DEBUG` is `0`/`false`
  unless `DJANGO_SETTINGS_MODULE` is set explicitly. Parsing helpers in `cdsm/config.py` read
  booleans, integers, floats and comma-separated lists from the environment.
- **PostgreSQL readiness** — `DATABASE_URL` is parsed with `dj-database-url`; PostgreSQL gets
  persistent connections (`DATABASE_CONN_MAX_AGE`, default 600s), connection health checks and
  optional TLS (`DATABASE_SSL_REQUIRE=true`). Local development still works with `db.sqlite3` and
  a busy timeout (`SQLITE_TIMEOUT`, default 20s). New composite/descending indexes cover gallery
  and feed ordering/filtering (`Post`, `PostImage`), project visibility, follows and marketplace
  order lookups.
- **Redis cache & sessions with graceful fallback** — set `CACHE_URL` or `REDIS_URL` to enable
  `cdsm.cache_backends.ResilientRedisCache`. If Redis is unreachable or fails mid-request, the
  backend logs once and serves from a process-local memory cache for a short cooldown
  (`CACHE_FAILURE_COOLDOWN`, default 30s) instead of returning errors, then recovers automatically.
  Sessions use `cached_db` when Redis is configured (DB fallback keeps logins working) and plain
  database sessions otherwise. With no Redis URL the app uses `LocMemCache` and needs no services.
- **Query caching with correct invalidation** — gallery pages (classic and 3D, including the
  following feed and search/filter variations) and marketplace listings cache only their expensive
  query result: ordered page IDs, total count and page number, keyed by a versioned per-domain key
  (`cdsm/caching.py`). Template data is fetched fresh for those IDs. Model signals in `accounts`,
  `posts`, `projects` and `marketplace` bump the relevant cache generation on post/profile/follow/
  image/like/comment/project/product writes, so changes appear immediately. Caching is tuned with
  `CACHE_TIMEOUT` (default 300s), `CACHE_PAGE_TIMEOUT` (default 60s; `0` disables page caching) and
  `CACHE_KEY_PREFIX`.
- **Celery background tasks** — `cdsm/celery.py` configures JSON-only Celery with a daily beat
  schedule. `marketplace.tasks.cancel_stale_pending_orders` cancels abandoned pending orders,
  `marketplace.tasks.send_purchase_receipt` emails a plain-text receipt after payment (queued via
  `transaction.on_commit`), and `posts.tasks.build_post_image_preview` creates a downscaled JPEG
  preview in the configured default storage. Tasks retry transient storage/database/SMTP failures
  with backoff; preview generation skips missing or corrupt source files and writes a deterministic
  per-image path, stale-order cleanup only updates still-pending orders (clamping the age argument
  to at least one hour), and receipts record `Order.receipt_sent_at` so repeated runs do not email
  twice. Development uses `memory://` and eager execution so no worker is required; production
  defaults to Redis with eager off. Configure SMTP with the `DJANGO_EMAIL_*` variables.
- **Production security hardening** - production always forces `DEBUG=False` even if
  `DJANGO_DEBUG=1` is set. `DEBUG` can be read from `DJANGO_DEBUG` or `DEBUG` (`0`/`false` disable
  it; local development defaults to on). Production requires a unique `SECRET_KEY` env var of at
  least 50 characters (not starting with `django-insecure-`), non-empty `ALLOWED_HOSTS` and
  `DATABASE_URL`, and rejects wildcard hosts and non-HTTPS `CSRF_TRUSTED_ORIGINS`. `ALLOWED_HOSTS`
  automatically includes `.onrender.com` and Render's `RENDER_EXTERNAL_HOSTNAME` (custom domains
  stay in `ALLOWED_HOSTS`). Whenever `DEBUG` is False, HTTPS redirect, `Secure` + `HttpOnly`
  cookies with `SameSite=Lax`, one-year HSTS with subdomains/preload, `X-Frame-Options: DENY`,
  `X-Content-Type-Options: nosniff` and a same-origin referrer policy are enabled automatically.
  Production also sets the `X-Forwarded-Proto` proxy header (correct for Render's TLS-terminating
  proxy, so HTTPS redirect does not loop). Optional key rotation works via `SECRET_KEY_FALLBACKS`;
  `build.sh` forces production settings and runs `check --deploy` at warning level.
- **Lightweight rate limiting** — cache-backed fixed-window limits protect `login` (10/min),
  `register` (5/hour), `like` (60/min), `comment` (20/min), `follow`/unfollow (30/min),
  `purchase` (30/min), `upload` (30/min), `contact` (5/hour) and `password_reset` (5/hour)
  endpoints, returning a styled `429.html` page with `Retry-After`. Every value is configurable
  (`RATE_LIMIT_LOGIN`, `RATE_LIMIT_REGISTER`, `RATE_LIMIT_LIKE`, `RATE_LIMIT_COMMENT`,
  `RATE_LIMIT_FOLLOW`, `RATE_LIMIT_PURCHASE`, `RATE_LIMIT_UPLOAD`, `RATE_LIMIT_CONTACT`,
  `RATE_LIMIT_PASSWORD_RESET` as `count/window_seconds`), can be disabled with
  `RATE_LIMIT_ENABLED=False`, and fails open if the cache is unavailable.
  `RATE_LIMIT_TRUST_X_FORWARDED_FOR=true` uses the first `X-Forwarded-For` IP when running behind
  a trusted proxy such as Render's load balancer (the Render blueprint enables it).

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
├── cdsm/                     # Project configuration and shared services
│   ├── settings/             # Settings package
│   │   ├── base.py           # Shared settings, DB, cache, Celery, media, rate limits
│   │   ├── development.py    # Local defaults (DEBUG on, SQLite, LocMem, eager Celery)
│   │   └── production.py     # Fail-closed production security, Redis, SMTP, HSTS
│   ├── config.py             # Environment parsing + DATABASE_URL builder
│   ├── cache_backends.py     # ResilientRedisCache with in-memory fallback
│   ├── caching.py            # Versioned cache keys, invalidation, cached pagination
│   ├── ratelimit.py          # Cache-backed fixed-window rate limiting
│   ├── celery.py             # Celery app + beat schedule
│   ├── test_runner.py        # Clears cache between tests for isolation
│   ├── validators.py         # Shared http/https URL validator
│   ├── urls.py
│   ├── wsgi.py               # Defaults to production settings
│   ├── asgi.py               # Defaults to production settings
│   └── tests.py              # Phase 4 settings/cache/DB/rate-limit tests
├── accounts/                 # Users: profile fields, resume PDF, follows, auth
│   ├── models.py             # Profile (social links, completeness), Follow
│   ├── forms.py              # RegisterForm, StyledLoginForm, StyledPasswordResetForm,
│   │                         # StyledSetPasswordForm, ProfileForm
│   ├── signals.py            # Auto-creates a Profile; invalidates caches on writes
│   ├── templates/widgets/    # avatar_input.html (custom clearable avatar/resume widget)
│   ├── views.py              # Auth + profile overview/tabs + profile edit
│   └── urls.py
├── projects/                 # Project containers with public/private visibility
│   ├── models.py             # Project (slug, visibility, cover)
│   ├── forms.py              # ProjectForm
│   ├── views.py              # CRUD + add item
│   ├── signals.py            # Cache invalidation on project writes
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
│   ├── signals.py            # Cache invalidation for posts/images/likes/comments
│   ├── tasks.py              # Celery image preview builder
│   ├── views.py              # Gallery search/filter, detail, create/edit/delete, like, comment
│   ├── urls.py
│   └── tests.py
├── marketplace/              # Phase 3: paid products, courses, mock checkout, seller dashboard
│   ├── models.py             # Product, ProductVideo, Order (fee/commission snapshots)
│   ├── payments/             # Payment adapter package: base, mock, placeholder gateways, registry
│   │   ├── base.py           # PaymentAdapter, PaymentResult, GatewayNotConfigured/NotImplemented
│   │   ├── mock.py           # MockPaymentAdapter (default when no real gateway enabled)
│   │   ├── zarinpal.py       # ZarinPalAdapter placeholder (TOMAN/IRR)
│   │   ├── paypal.py         # PayPalAdapter placeholder (USD)
│   │   ├── crypto.py         # CryptoAdapter placeholder (USD)
│   │   ├── iran_alt.py       # IDPayAdapter, NextPayAdapter, PayPingAdapter placeholders
│   │   └── registry.py       # Name→class registry, enabled gateway lookup, currency matching
│   ├── services.py           # Order creation, fee calculation, payment/cancel business logic
│   ├── access.py             # Purchase lookups and post-content entitlement helpers
│   ├── forms.py              # Post listing + video course forms/validation
│   ├── views.py              # Listings, product detail, checkout, seller dashboard, manage
│   ├── signals.py            # Cache invalidation for products/course lessons
│   ├── tasks.py              # Celery stale-order cleanup + purchase receipts
│   ├── urls.py
│   ├── migrations/
│   └── tests.py
├── templates/
│   ├── 429.html              # Rate-limited response page (styled like the rest of the site)
│   ├── base.html             # Navigation bar, messages, footer, scripts block
│   ├── partials/             # field.html, avatar.html, pagination.html, three_importmap.html
│   ├── posts/                # gallery, gallery_3d, post_detail, post_create, post_confirm_delete, _post_card
│   ├── projects/             # project_list, project_detail, project_form, confirm delete, card
│   ├── marketplace/          # product_list, product_detail, checkout, seller_dashboard, forms
│   ├── pages/                # about, contact
│   ├── registration/         # password_reset_form, done, confirm, complete, email, subject
│   └── accounts/             # login, register, profile, profile_edit, profile_projects,
│                             # profile_articles, profile_videos, profile_files, profile_resume
├── static/
│   ├── css/style.css         # Liquid Glass design system + 3D gallery/viewer/hero styles
│   └── js/
│       ├── app.js            # Carousel, previews, kind toggle, messages, theme toggle
│       ├── model-viewer.js           # Post-detail entry; imports runtime only on "View in 3D"
│       ├── model-viewer-runtime.js   # Three.js GLTFLoader scene, drag/zoom, cleanup
│       ├── gallery3d.js              # /gallery-3d/ entry, capability checks, fallback controls
│       ├── gallery3d-runtime.js      # Classic card cylinder + sphere Three.js scenes
│       ├── car-background.js         # Gallery hero opt-in entry, WebGL probe, toggle
│       ├── car-background-runtime.js # Procedural low-poly rotating car, hero background
│       └── vendor/three/             # Self-hosted Three.js r170 (module core, GLTFLoader,
│                                     # BufferGeometryUtils, MIT LICENSE) - no CDN
├── clients/                  # Non-runnable future client skeletons (Flutter/Dart placeholders)
│   ├── README.md             # Shared client plan and future API/auth boundary notes
│   ├── android/              # README.md + pubspec.yaml + lib/main.dart placeholder
│   ├── ios/                  # README.md + pubspec.yaml + lib/main.dart placeholder
│   ├── windows/              # README.md + pubspec.yaml + lib/main.dart placeholder
│   └── macos/                # README.md + pubspec.yaml + lib/main.dart placeholder
├── media/                    # Uploaded images/files/resumes (created at runtime, not in git)
└── db.sqlite3                # Local database (created by migrate, not in git)
```

### Data model

| Model | Purpose |
| --- | --- |
| `auth.User` | Django's built-in user (username, email, password). |
| `accounts.Profile` | One-to-one with `User`: `display_name`, `headline`, `bio`, `location`, `website`, `instagram_url`, `artstation_url`, `behance_url`, `linkedin_url`, `avatar`, `resume` (Markdown), `resume_file` (PDF), `payment_mode` (`platform`/`direct_bank`), `enabled_gateways` (seller preference list), `bank_account_name`, `bank_card_number`, `bank_iban` (masked in admin). Created automatically. |
| `accounts.Follow` | `follower` → `following` unique pair, with a check constraint preventing self-follow. |
| `projects.Project` | `owner`, `title`, unique `slug`, `summary`, `visibility` (`public`/`private`), timestamps. |
| `posts.Post` | `author`, `kind`, optional `project` + `order_in_project`, `title`, `description`, Markdown `body`, optional `video_url`/`external_url` (http/https only), optional `project_file` (+ original filename), `is_draft`, `is_hidden` (staff moderation; hidden posts are visible only to their author and excluded from public discovery), timestamps. |
| `posts.PostImage` | Images belonging to a post, ordered (`order`), stored in `media/posts/images/YYYY/MM/`. |
| `posts.Like` | Unique `(user, post)` pair. Like count is computed, never stored twice. |
| `posts.Comment` | `post`, `author`, `body` (max 1000 chars), timestamps; ordered oldest first. |
| `marketplace.Product` | `seller`, `kind` (`file`/`article`/`course`), optional one-to-one `post`, course `title`/`description`/`cover_image`, `price`, `currency`, `is_active`, timestamps. |
| `marketplace.ProductVideo` | Ordered lesson link (`url`, optional `title`, `order`) belonging to a course. |
| `marketplace.Order` | Buyer/seller and product snapshots, `amount`, `currency`, stored `platform_fee` and `commission_rate`, `payment_status` (`pending`/`paid`/`cancelled`), `payment_reference`, `payment_provider`, `paid_at`, `receipt_sent_at`, timestamps. |
| `pages.ContactMessage` | `name`, `email`, `subject`, `message` (max 2000 chars), `created_at`, `is_handled`. Submitted via `/contact/`. |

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

Local development needs no environment variables: `manage.py` defaults to
`cdsm.settings.development`, SQLite, LocMem cache and eager in-memory Celery tasks.

### Optional: PostgreSQL, Redis and Celery locally

SQLite works with zero setup, but you can run the production-like stack locally (for example with
Docker: `postgres:16` on port 5432 and `redis:7` on port 6379):

```powershell
# Development selection is still used unless DJANGO_DEBUG=0; set settings explicitly
$env:DJANGO_SETTINGS_MODULE = "cdsm.settings.development"
$env:DATABASE_URL = "postgres://postgres:cdsm@127.0.0.1:5432/cdsm"
$env:CACHE_URL = "redis://127.0.0.1:6379/0"
$env:CELERY_BROKER_URL = "redis://127.0.0.1:6379/1"
$env:CELERY_TASK_ALWAYS_EAGER = "0"
python manage.py migrate
python manage.py runserver
```

```bash
# Same variables on macOS/Linux
export DATABASE_URL="postgres://postgres:cdsm@127.0.0.1:5432/cdsm"
export CACHE_URL="redis://127.0.0.1:6379/0"
export CELERY_BROKER_URL="redis://127.0.0.1:6379/1"
export CELERY_TASK_ALWAYS_EAGER=0
python manage.py migrate
python manage.py runserver
```

With eager off, start a worker (and beat for the daily stale-order cleanup) in separate terminals:

```bash
celery -A cdsm worker -l info
celery -A cdsm beat -l info
```

On Windows run the worker with `--pool=solo`: `celery -A cdsm worker -l info --pool=solo`.
If Redis is down, the cache automatically falls back to in-process memory while sessions continue
through the database. To return to SQLite/LocMem, unset `DATABASE_URL`/`CACHE_URL` (and leave
`CELERY_TASK_ALWAYS_EAGER` at its development default of `1`).

### Create an admin account (optional)

```bash
python manage.py createsuperuser
```

Then visit <http://127.0.0.1:8000/admin/>.

---

## Theme toggle

The header includes a compact sun/moon button (`data-theme-toggle` in `templates/base.html`).
`static/js/app.js` flips `data-theme="light"` on `<html>`, updates the `theme-color` meta tag and
button labels, and saves the choice under the `carender-theme` key in `localStorage`. Dark remains
the default when nothing is stored. The light palette is a compact override block at the end of
`static/css/style.css` built on the existing design tokens; the dark Liquid Glass look is
unchanged. With JavaScript disabled the button is inert and the dark theme still renders normally.

---

## Client skeletons

`clients/` contains minimal, **non-runnable** Flutter/Dart skeletons for future Carender clients:

| Folder | Future platform | Future stack |
| --- | --- | --- |
| `clients/android/` | Android phones/tablets | Flutter (Dart) |
| `clients/ios/` | iPhone/iPad | Flutter (Dart) |
| `clients/windows/` | Windows desktop | Flutter (Dart) desktop |
| `clients/macos/` | macOS desktop | Flutter (Dart) desktop |

Each folder has a `README.md` describing the intended stack and how it will later consume
Carender's Django API/auth, plus a minimal `pubspec.yaml` and placeholder `lib/main.dart`. There is
intentionally **no API/auth code, no Marketplace logic, no uploads and no 3D viewer** yet. The
existing web app does not depend on these folders, and `clients/README.md` summarizes the shared
plan for the future API/auth boundary.

---

## Pages and URLs

| URL | Page | Access |
| --- | --- | --- |
| `/` | Curated landing page: hero, latest designs/renders (12), articles/READMEs (10), videos (6) and 3D files (6) with links to full lists; lightweight, no Three.js | Public; drafts/private-project items hidden |
| `/gallery/` | Full classic gallery (12/page) with `?q=` search, `?kind=` filter, `?sort=` and `?feed=following`; optional 3D car hero background | Public; drafts/private-project items hidden |
| `/articles/` | Full articles and READMEs list (12/page) with search, kind filter, sorting and following feed | Public; drafts/private-project items hidden |
| `/videos/` | Full videos list (12/page) with search, sorting and following feed | Public; drafts/private-project items hidden |
| `/files/` | Full 3D files list (12/page) with search, sorting and following feed | Public; drafts/private-project items hidden |
| `/?q=...`, `/?kind=...`, `/?feed=following` (also `sort`/`page`) | `301` redirect to `/gallery/` preserving the query string | Public |
| `/gallery-3d/?mode=classic` | Redirects to the classic gallery `/gallery/` | Public |
| `/gallery-3d/` and `?mode=cylindrical` | Optional 3D cylindrical gallery (auto-rotation) with classic fallback | Public; private-project items hidden |
| `/gallery-3d/?mode=spherical` | Optional 3D spherical gallery (auto-rotation) with classic fallback | Public; private-project items hidden |
| `/gallery/?feed=following` | Personal following feed (falls back to Latest for guests) | Logged in |
| `/post/new/` | Create new post (kind-aware form) | Logged in (otherwise redirected to login) |
| `/post/<id>/` | Post detail (images/carousel, Markdown, links, optional lazy 3D model viewer, likes, comments) | Public; private-project items owner only |
| `/post/<id>/cover/` | Visibility-checked cover image stream (GET only; used for private-project covers) | Same visibility as the post |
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
| `/u/<username>/` | Profile overview: recent projects + visual designs + section tabs | Public |
| `/u/<username>/projects/` | Profile projects tab | Public (private only for owner) |
| `/u/<username>/articles/` | Profile articles/READMEs tab | Public |
| `/u/<username>/videos/` | Profile videos tab | Public |
| `/u/<username>/files/` | Profile 3D files tab | Public |
| `/u/<username>/resume/` | Profile resume tab (Markdown + PDF) | Public |
| `/u/<username>/edit/` | Edit own profile, social links, avatar, resume and PDF | Owner only |
| `/u/<username>/follow/` | Toggle follow (POST; self-follow rejected) | Logged in |
| `/login/` | Log in | Public |
| `/register/` | Register | Public |
| `/logout/` | Log out (POST) | Logged in |
| `/password-reset/` | Request a password reset email (rate limited) | Public |
| `/password-reset/done/` | Generic "check your email" confirmation | Public |
| `/reset/<uidb64>/<token>/` | Choose a new password from an emailed link | Public |
| `/reset/done/` | Password updated confirmation | Public |
| `/about/` | About Carender and parent brand Caromputer | Public |
| `/contact/` | Contact form (stored in DB, rate limited) and direct contact email | Public |
| `/marketplace/` | Marketplace listings (active products) | Public |
| `/marketplace/p/<uuid>/` | Product detail, preview, buy button and purchased content | Public; inactive listing owner/buyer only |
| `/marketplace/p/<uuid>/buy/` | Create or reuse a pending order (POST) | Logged in |
| `/marketplace/orders/<uuid>/checkout/` | Checkout page with currency-matched gateways or direct-bank details | Buyer only |
| `/marketplace/orders/<uuid>/pay/` | Complete payment (POST) | Buyer only |
| `/marketplace/orders/<uuid>/cancel/` | Cancel a pending order (POST) | Buyer only |
| `/marketplace/seller/` | Seller dashboard: listings, sales, fees, earnings, payment options (when direct-bank enabled) | Logged in |
| `/marketplace/seller/payment-options/` | Save seller payment mode, allowed gateways and bank details (POST; disabled unless direct-bank flag is on) | Logged in |
| `/marketplace/sell/post/<id>/` | List own eligible 3D file or article | Owner only |
| `/marketplace/sell/course/new/` | Create a video course | Logged in |
| `/marketplace/manage/<uuid>/` | Edit own listing or course lessons | Owner only |
| `/dashboard/` | Staff admin dashboard: metrics, recent activity, moderation toggles, contact inbox link, health diagnostics | Staff (anonymous redirected to login; non-staff 403) |
| `/dashboard/posts/<id>/toggle-hidden/` | Toggle `Post.is_hidden` (POST + CSRF) | Staff |
| `/dashboard/products/<uuid>/toggle-active/` | Toggle `Product.is_active` (POST + CSRF) | Staff |
| `/dashboard/contacts/` | Contact messages list with status, email/subject search and date-range filters (GET) | Staff |
| `/dashboard/contacts/<id>/` | Contact message detail with full message and handled toggle | Staff |
| `/dashboard/contacts/<id>/toggle-handled/` | Toggle `ContactMessage.is_handled` (POST + CSRF) | Staff |
| `/admin/` | Django admin | Staff |

---

## Running tests

```bash
python manage.py test
```

Test count: **374 tests** cover registration, login/logout, password reset and safe `next`
redirects; gallery listing, empty states, search, content-kind filters, combined filters, query
escaping and pagination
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
state, classic-gallery car background markup only on `/gallery/` (the `/` landing stays
lightweight), and self-hosted Three.js asset presence with no external CDN references in our
templates/scripts. Phase C7b adds 10 landing-page tests: curated homepage sections and per-section
limits, thumbnail/`loading="lazy"` output, old `/` gallery query `301` redirects preserving
parameters, draft/private-project hiding for non-owners on `/` and every full list, homepage cache
invalidation when posts or marketplace listings change, `/gallery/` search/filter/sort/pagination,
`/gallery-3d/` classic link to `/gallery/`, empty states on all pages, and `/articles/`,
`/videos/`, `/files/` filtering/pagination. Phase 3 adds 29 marketplace tests: listing
creation for files/articles and courses, private/unsellable post rejection, lesson URL validation,
pending order creation, 1% fee snapshots and commission-change history, mock payment, duplicate
purchase prevention, seller self-purchase rejection, cancellation, payment adapter failure,
buyer/owner access to article bodies, file downloads and 3D models, hidden course lessons,
inactive-listing access, seller dashboard stats and owner-only listing management. Phase 4 adds 30
tests: development/production settings selection and fail-closed validation (DEBUG forced off in
production, required secret/hosts/database, security headers), `DATABASE_URL` SQLite/PostgreSQL
configuration, production index presence, cache versioning/invalidation and query-count reduction
for cached gallery/3D gallery/marketplace pages, Redis-unavailable in-memory fallback and
`cached_db` sessions, per-action rate limits (login, register, purchase, upload, 429/`Retry-After`,
proxy-aware client IP, disable switch), Celery stale-order cancellation, receipt emails and image
preview generation. Tests use a temporary media directory and never touch your real `media/`
folder; the custom test runner clears the cache before every test so cached pages cannot leak
between tests. The hardening pass adds protected-cover visibility tests (anonymous/other 404,
owner-only stream, template URLs), like/comment/follow rate-limit tests, production wildcard-host,
non-HTTPS CSRF-origin, deploy-check and proxy-redirect-loop tests, and Celery missing/corrupt-file
and idempotency tests. Media-serving tests cover public post images, private-project image
visibility/cache headers, public media allow-list prefixes, blocked unknown paths and that project
files are never exposed by the media route; production tests also confirm production media serving
is opt-in. Creator-profile tests cover saving and displaying the five social/portfolio links as
accessible buttons with `aria-label` and `rel="noopener noreferrer"` on the profile header and
Resume tab, rejecting non-http(s) social URLs, profile completeness (shown for incomplete profiles
on overview/edit, hidden at 100%, PDF resume counted), and showing up to three visible recent
projects on the overview while hiding private projects from non-owners. Password-reset tests cover
the request email and token (locmem backend), generic done message that never reveals whether an
account exists, confirm/new-password flow, invalid-token error, invalid email validation, shared
auth layout and the rate-limited request endpoint (429 + `Retry-After`); settings tests confirm
production logs a clear startup warning when SMTP is not configured. Marketing-page tests cover
`/about/` copy, `/contact/` form rendering and validation, valid submissions with PRG success
messages, the contact rate limit, footer About/Contact links on home and post detail, the admin
mark-handled action, and the safe `CONTACT_EMAIL` fallback. Payment-gateway tests (Phase C13)
cover the mock-only default registry, enabled-gateway missing-key `GatewayNotConfigured`
logging/status display, placeholder `GatewayNotImplemented`, TOMAN/USD gateway currency matching,
per-seller allowed-gateway restriction, direct-bank visibility/0% commission flag behavior, seller
payment-option validation, and admin bank-detail masking plus gateway status. Phase C10 adds 34
admin-dashboard tests: anonymous login redirects, non-staff 403s and staff-only navbar link,
staff/superuser access, CSRF and POST-only toggle enforcement, known-fixture metric values
(including USD/TOMAN gross sales, fees and net estimate), bounded-query dashboard rendering,
recent lists limited to 20, recent paid orders with seller/fee/net breakdown, contact status,
search, date-range filters, detail view and handled toggles, read-only health booleans with no
secret leakage, and post moderation: hidden posts excluded from gallery/search/feeds/profile
tabs/landing/3D gallery/private covers/marketplace with non-owner 404s and owner-only
**Hidden by moderator** visibility.

> On Windows PowerShell the test command may exit with code 1 because Django prints a Whitenoise
> warning about the missing `staticfiles/` directory; the test summary still reports `OK` once
> `collectstatic` has not been run.

---

## Secrets

Never commit real credentials or secret values. Keep `.env` files, API keys, private keys,
database dumps, uploaded media and logs out of Git — `.gitignore` and `.opencodeignore` cover
these paths. Use `.env.example` as a names-only template with safe placeholders, and configure
production secrets such as `SECRET_KEY`, `DATABASE_URL` and SMTP passwords in Render's Environment
settings. If a secret is ever exposed, rotate it immediately.

## Configuration (environment variables)

All settings have safe local defaults; nothing needs to be configured for development.
Settings are split into `cdsm/settings/base.py` (shared), `development.py` (local defaults) and
`production.py` (fail-closed production). `manage.py` uses development unless
`DJANGO_DEBUG`/`DEBUG` is `0`/`false` or an explicit `DJANGO_SETTINGS_MODULE` is set;
`wsgi.py`/`asgi.py` default to production. Production refuses to start without a unique
`SECRET_KEY` (50+ characters), `ALLOWED_HOSTS` and `DATABASE_URL`, and always forces
`DEBUG=False`.

### Core, security and rate limits

| Variable | Default | Purpose |
| --- | --- | --- |
| `DJANGO_SETTINGS_MODULE` | `cdsm.settings.development` via `manage.py`; production via `wsgi.py`/`asgi.py` | Explicit settings module (`cdsm.settings.development` or `cdsm.settings.production`). |
| `DEBUG` / `DJANGO_DEBUG` | `1` (development) | `0`/`false` disables debug and makes `manage.py` choose production; production forces `DEBUG=False` regardless. |
| `SECRET_KEY` | dev-only key | **Required in production** - unique random string, at least 50 characters, not prefixed `django-insecure-`. |
| `SECRET_KEY_FALLBACKS` | _(empty)_ | Comma-separated previous secret keys for session rotation. |
| `ALLOWED_HOSTS` (`DJANGO_ALLOWED_HOSTS` alias) | `localhost,127.0.0.1,[::1]` | Comma-separated hostnames; **required in production**. `.onrender.com` and `RENDER_EXTERNAL_HOSTNAME` are added automatically; add custom domains here. |
| `CSRF_TRUSTED_ORIGINS` (`DJANGO_CSRF_TRUSTED_ORIGINS` alias) | _(empty)_ | Comma-separated origins, e.g. `https://carender.onrender.com`. |
| `DJANGO_SECURE_SSL_REDIRECT` | `1` (production) | Redirect HTTP requests to HTTPS. |
| `DJANGO_HSTS_SECONDS` | `31536000` (production) | HSTS max-age; set `0` to disable the header. |
| `DJANGO_HSTS_INCLUDE_SUBDOMAINS` | `1` (production) | Add `includeSubDomains` to HSTS. |
| `DJANGO_HSTS_PRELOAD` | `1` (production) | Add `preload` to HSTS. |
| `RATE_LIMIT_ENABLED` | `1` | Enable/disable cache-backed rate limits (fails open if cache is down). |
| `RATE_LIMIT_TRUST_X_FORWARDED_FOR` | `0` | Use the first `X-Forwarded-For` IP; enable on Render/behind a trusted proxy. |
| `RATE_LIMIT_LOGIN` | `10/60` | Login POST limit: requests/window in seconds. |
| `RATE_LIMIT_REGISTER` | `5/3600` | Registration POST limit. |
| `RATE_LIMIT_LIKE` | `60/60` | Like/unlike POST limit per user/IP. |
| `RATE_LIMIT_COMMENT` | `20/60` | Comment POST limit per user/IP. |
| `RATE_LIMIT_FOLLOW` | `30/60` | Follow/unfollow POST limit per user/IP. |
| `RATE_LIMIT_PURCHASE` | `30/60` | Buy/pay POST limit per user/IP. |
| `RATE_LIMIT_UPLOAD` | `30/60` | Post/project/profile/course/listing mutation limit per user/IP. |
| `RATE_LIMIT_CONTACT` | `5/3600` | Contact form POST limit per user/IP. |
| `RATE_LIMIT_PASSWORD_RESET` | `5/3600` | Password reset request POST limit per user/IP. |

### Database

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | local `db.sqlite3` (dev); **required in production** | Any URL supported by `dj-database-url`, e.g. `postgres://user:pass@host:5432/dbname`. |
| `DATABASE_CONN_MAX_AGE` | `600` | Persistent PostgreSQL connection lifetime in seconds (SQLite uses 0). |
| `DATABASE_SSL_REQUIRE` | `0` | Force TLS on the database connection (`?sslmode=require` also works via the URL). |
| `SQLITE_TIMEOUT` | `20` | SQLite busy timeout in seconds. |

### Cache and sessions

| Variable | Default | Purpose |
| --- | --- | --- |
| `CACHE_URL` or `REDIS_URL` | _(empty)_ | Redis URL, e.g. `redis://127.0.0.1:6379/0`; `CACHE_URL` wins. Empty uses LocMem + DB sessions. |
| `CACHE_TIMEOUT` | `300` | Default cache entry timeout in seconds. |
| `CACHE_PAGE_TIMEOUT` | `60` | Gallery/marketplace query-cache timeout; `0` disables page caching. |
| `CACHE_KEY_PREFIX` | `cdsm` | Prefix for all cache keys. |
| `DJANGO_CACHE_BACKEND` | `cdsm.cache_backends.ResilientRedisCache` when a Redis URL is set | Cache backend class. |
| `CACHE_SOCKET_CONNECT_TIMEOUT` | `1.0` | Redis connect timeout in seconds before falling back. |
| `CACHE_SOCKET_TIMEOUT` | `1.0` | Redis operation timeout in seconds before falling back. |
| `CACHE_FAILURE_COOLDOWN` | `30` | Seconds to use the in-memory fallback before retrying Redis. |
| `DJANGO_SESSION_ENGINE` | `cached_db` with Redis; `db` without | Session backend; `cached_db` keeps DB fallback working. |

### Celery and email

| Variable | Default | Purpose |
| --- | --- | --- |
| `CELERY_BROKER_URL` | `memory://` (dev); `REDIS_URL` or `redis://127.0.0.1:6379/1` (prod) | Celery broker. Development runs eagerly with no worker. |
| `CELERY_RESULT_BACKEND` | _(none)_ | Optional result backend URL (tasks ignore results unless set). |
| `CELERY_TASK_ALWAYS_EAGER` | `1` (dev), `0` (prod) | Run tasks inline during requests in development/tests. |
| `DJANGO_EMAIL_BACKEND` | console (dev); SMTP (prod) | Email backend for password reset and purchase receipt emails. |
| `DJANGO_EMAIL_HOST` | `localhost` | SMTP host. Required in production unless another email backend is configured. |
| `DJANGO_EMAIL_PORT` | `25` | SMTP port. |
| `DJANGO_EMAIL_HOST_USER` | _(empty)_ | SMTP username. |
| `DJANGO_EMAIL_HOST_PASSWORD` | _(empty)_ | SMTP password. |
| `DJANGO_EMAIL_USE_TLS` | `0` | Use STARTTLS. |
| `DJANGO_EMAIL_USE_SSL` | `0` | Use implicit TLS (usually port 465). |
| `DJANGO_EMAIL_TIMEOUT` | `10` | SMTP timeout in seconds. |
| `DJANGO_DEFAULT_FROM_EMAIL` | `Carender <no-reply@carender.local>` | From address for password reset and receipt emails. |
| `CONTACT_EMAIL` | _(empty -> `contact@carender.example`)_ | Public contact address shown on `/contact/`. Not a secret. |

Password reset emails (`/password-reset/`) use Django's console email backend in development, so
the message and reset link are printed in the terminal. Production uses the configured SMTP backend
through the `DJANGO_EMAIL_*` variables; configure `DJANGO_EMAIL_HOST` (plus port, credentials and
TLS/SSL as needed) and `DJANGO_DEFAULT_FROM_EMAIL` to deliver password reset and purchase receipt
emails. If production starts with the default SMTP backend but no SMTP host configured, it logs a
clear startup warning instead of crashing, and emails are not delivered until SMTP is configured.

### Media and marketplace

| Variable | Default | Purpose |
| --- | --- | --- |
| `DJANGO_MEDIA_ROOT` | `./media` | Where uploaded images, project files and resumes are stored. |
| `DJANGO_MEDIA_URL` | `media/` | Public base URL for uploaded media. |
| `DJANGO_SERVE_MEDIA` | `1` (dev); `0` (production) | Serve uploaded media through Django's media route (allow-listed, permission-checked; project files stay behind download endpoints). `render.yaml` sets `DJANGO_SERVE_MEDIA=true` for a single Render web service. |
| `DJANGO_MEDIA_STORAGE_BACKEND` | `django.core.files.storage.FileSystemStorage` | Storage backend for all media; point at an object-storage backend without changing upload code. |
| `DJANGO_MEDIA_STORAGE_OPTIONS` | `{}` | JSON options passed to the media storage backend. |
| `MARKETPLACE_COMMISSION_RATE` | `0.01` | Decimal fraction kept by the platform (0.01 = 1%). Orders snapshot the rate and fee. |
| `MARKETPLACE_DEFAULT_CURRENCY` | `USD` | Initial currency for listing forms (`USD` or `TOMAN`). |
| `MARKETPLACE_PAYMENT_ADAPTER` | `marketplace.payments.MockPaymentAdapter` | Legacy dotted path to a `PaymentAdapter` implementation, used only while `PAYMENT_GATEWAYS_ENABLED` is empty. |
| `PAYMENT_GATEWAYS_ENABLED` | _(empty)_ | Comma-separated real gateway names to enable; empty keeps mock-only checkout. |

### Payment gateways

Payment gateways are **disabled by default**. With `PAYMENT_GATEWAYS_ENABLED` empty, the registry
returns only `MockPaymentAdapter` so development checkout and the existing tests keep working with
no network calls. Real gateway adapters live in `marketplace/payments/` as placeholders behind the
`PaymentAdapter` boundary (no HTTP calls or new dependencies yet).

To enable a gateway, list its name in `PAYMENT_GATEWAYS_ENABLED` **and** fill in every required
setting below. Enabling a gateway with missing keys logs and raises `GatewayNotConfigured` (an
`ImproperlyConfigured` subclass) showing only the missing setting names; checkout, seller and admin
screens display that safe error/status. When keys are present, calling the placeholder still raises
`GatewayNotImplemented` until the live API integration is written, so no order is falsely marked
paid. Gateways are matched to the order currency: USD offers `paypal` and `crypto`; TOMAN/IRR offers
`zarinpal`, `idpay`, `nextpay` and `payping`. Per-seller `enabled_gateways` can further restrict
offerings (empty means the platform default).

| Variable | Default | Required for | Purpose |
| --- | --- | --- | --- |
| `PAYMENT_GATEWAYS_ENABLED` | _(empty)_ | — | Comma-separated gateway names: `zarinpal`, `paypal`, `crypto`, `idpay`, `nextpay`, `payping`. Empty = mock only. |
| `ZARINPAL_MERCHANT_ID` | _(empty)_ | `zarinpal` | ZarinPal merchant ID. |
| `ZARINPAL_CALLBACK_URL` | _(empty)_ | `zarinpal` (future) | Callback URL for ZarinPal. |
| `ZARINPAL_SANDBOX` | `1` | `zarinpal` | Use ZarinPal sandbox. |
| `PAYPAL_CLIENT_ID` | _(empty)_ | `paypal` | PayPal REST client ID. |
| `PAYPAL_CLIENT_SECRET` | _(empty)_ | `paypal` | PayPal REST client secret (secret). |
| `PAYPAL_MODE` | `sandbox` | `paypal` | `sandbox` or `live`. |
| `CRYPTO_PROVIDER` | _(empty)_ | `crypto` | Crypto provider name (e.g. NowPayments/CoinPayments style). |
| `CRYPTO_API_KEY` | _(empty)_ | `crypto` | Crypto provider API key (secret). |
| `CRYPTO_IPN_SECRET` | _(empty)_ | `crypto` | Crypto IPN/signature secret (secret). |
| `IDPAY_API_KEY` | _(empty)_ | `idpay` | IDPay API key (secret). |
| `IDPAY_SANDBOX` | `1` | `idpay` | Use IDPay sandbox. |
| `NEXTPAY_API_KEY` | _(empty)_ | `nextpay` | NextPay API key (secret). |
| `PAYPING_API_KEY` | _(empty)_ | `payping` | PayPing API key (secret). |
| `MARKETPLACE_DIRECT_BANK_ENABLED` | `0` | — | Opt-in seller `direct_bank` mode (0% platform commission, bank details shown to buyers and masked in admin). Hidden/disabled unless `true`/`1`. |

**Never commit real gateway keys, merchant IDs, IPN secrets or bank details to Git.** Keep them in
untracked `.env` files or Render's Environment settings; `.env.example` only lists names with safe
empty placeholders. If a key is exposed, rotate it immediately.

Upload limits live in `cdsm/settings/base.py`:
`MAX_PROJECT_FILE_SIZE` (200 MB), `MAX_IMAGE_SIZE` (15 MB per image, max 10 per upload),
`MAX_AVATAR_SIZE` (2 MB) and `MAX_RESUME_SIZE` (5 MB), plus Django's request limits
`DATA_UPLOAD_MAX_MEMORY_SIZE=250 MB`, `FILE_UPLOAD_MAX_MEMORY_SIZE=10 MB` and
`DATA_UPLOAD_MAX_NUMBER_FIELDS=1000`. On Render's free tier, upload images and the project
file separately (add the project file later via **Edit post**) to avoid proxy timeouts; see
`DEPLOY.md`.

### Switching to PostgreSQL

1. Create a PostgreSQL database (Render, Neon, Supabase, a VPS…).
2. Set `DATABASE_URL=postgres://USER:PASSWORD@HOST:5432/DBNAME` (add `?sslmode=require` or set
   `DATABASE_SSL_REQUIRE=1` if your provider needs TLS).
3. Run `python manage.py migrate`.

No code changes are needed — `cdsm/config.py` reads `DATABASE_URL` through `dj-database-url`,
enables persistent health-checked connections for PostgreSQL, and keeps SQLite as the zero-config
local fallback. The same migrations and composite/descending indexes work on both backends.

---

## Deploying to Render.com

See `DEPLOY.md` for the exact Render setup runbook.

The repo is ready for Render:

1. Push the project to GitHub.
2. In Render: **New → Blueprint**, select the repository. Render reads `render.yaml`, creates the
   `carender-db` PostgreSQL database and the `carender` web service, wires `DATABASE_URL` from the
   database automatically, generates a secret key, installs dependencies, runs `collectstatic` and
   `migrate`, and starts Gunicorn using production settings (`wsgi.py` defaults to
   `cdsm.settings.production`, `build.sh` forces production settings, and
   `DJANGO_DEBUG=0`/`DEBUG=0` selects it for management commands). The blueprint targets
   `carender.onrender.com`, automatically accepts `.onrender.com`, trusts `https://*.onrender.com`
   for CSRF, and enables `DJANGO_SERVE_MEDIA=true`; if you attach a custom domain, add it to
   `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` too.
3. Render's **Free Postgres** database expires 30 days after creation (and free web services spin
   down after 15 minutes of inactivity). Upgrade the database plan before expiry if you need it to
   persist; the database schema is recreated automatically by `migrate` on each deploy.
4. After the first deploy, open the Render Shell and create an admin user:
   `python manage.py createsuperuser`.

Or create the Web Service manually:

- **Build command:** `bash build.sh`
- **Start command:** `gunicorn cdsm.wsgi:application --bind 0.0.0.0:$PORT --workers 1 --timeout 300 --graceful-timeout 60`

**Optional Redis cache/sessions.** Create a Render Redis instance and set `REDIS_URL` (or
`CACHE_URL`) to its connection string. Sessions switch to `cached_db`, gallery/marketplace query
caching uses Redis, and the Celery broker falls back to `REDIS_URL` unless `CELERY_BROKER_URL` is
set. Without Redis the app still runs with LocMem cache and database sessions. If Redis is
temporarily unavailable, `ResilientRedisCache` falls back to process memory for the cooldown period
instead of erroring.

**Optional background worker and scheduler.** With Redis configured, add a Render Background Worker
from the same repository using build command `bash build.sh` and start command
`celery -A cdsm worker -l info`, plus a separate scheduler/cron running
`celery -A cdsm beat -l info` (or schedule `python manage.py shell -c` calls to the tasks if you
prefer Render Cron Jobs). Give them the same `SECRET_KEY`, `ALLOWED_HOSTS`,
`DATABASE_URL` and `REDIS_URL`/`CELERY_BROKER_URL` values. Without a worker, tasks queue until one
starts; development runs tasks eagerly with no worker.

**Important — persistent storage.** Render's free instance has an ephemeral filesystem, so uploaded
media and any local `db.sqlite3` disappear whenever the service redeploys or restarts. For real use:

- The Blueprint creates a Render **PostgreSQL** database (`carender-db`) and supplies `DATABASE_URL`
  automatically; production settings require it. If you create services manually, create a Render
  PostgreSQL instance and paste its Internal Database URL into `DATABASE_URL`. If you explicitly
  prefer SQLite on a persistent disk, set `DATABASE_URL=sqlite:////var/data/db.sqlite3` (four
  slashes for an absolute path). Note that PostgreSQL is recommended for concurrent production
  traffic.
- Attach a **persistent disk** (Render paid feature) mounted at, for example, `/var/data`, then set
  `DJANGO_MEDIA_ROOT=/var/data/media`, or point `DJANGO_MEDIA_STORAGE_BACKEND` and
  `DJANGO_MEDIA_STORAGE_OPTIONS` at an object-storage backend.

In production Django serves `/media/` only when `DJANGO_SERVE_MEDIA=true` (set by `render.yaml`
for a single Render web service); leave it off when object storage/CDN serves media directly. The
media route is allow-listed to avatars, resumes, marketplace covers and post images. Post images
are visibility-checked per request (private-project images return 404 to non-owners and are
sent `Cache-Control: private, no-store`). Project files are never exposed by the media route:
downloads stay behind `/post/<id>/download/` and `.glb`/`.gltf` previews stay behind
`/post/<id>/model/` (visibility/purchase-checked), and private-project post covers continue to
stream through `/post/<id>/cover/`. For higher traffic, point `DJANGO_MEDIA_STORAGE_BACKEND` /
`DJANGO_MEDIA_STORAGE_OPTIONS` at object storage and disable `DJANGO_SERVE_MEDIA`. `collectstatic`
copies and (with Manifest/compressed storage) compresses the vendored Three.js files alongside the
rest of `static/`.

The production settings module always enforces `DEBUG=False`, HTTPS redirect
(`DJANGO_SECURE_SSL_REDIRECT`), `Secure` + `HttpOnly` + `SameSite=Lax` session/CSRF cookies,
one-year HSTS with subdomains/preload (`DJANGO_HSTS_SECONDS`, `DJANGO_HSTS_INCLUDE_SUBDOMAINS`,
`DJANGO_HSTS_PRELOAD`), `X_FRAME_OPTIONS=DENY`, `X-Content-Type-Options: nosniff`, a same-origin
referrer policy and the `X-Forwarded-Proto` proxy header. It also refuses wildcard
`ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` entries that are not absolute `https://` URLs.
Rate limiting is enabled by default; `render.yaml` sets `RATE_LIMIT_TRUST_X_FORWARDED_FOR=true`
so limits apply per client IP behind Render's proxy rather than sharing the proxy address.
Configure SMTP with the `DJANGO_EMAIL_*` variables to deliver purchase receipts, and run
`python manage.py check --deploy --fail-level WARNING` with your production environment to
review the security checks (the same command runs in `build.sh`).

---

## Design notes

- **Liquid Glass** is implemented in `static/css/style.css`: layered radial-gradient background,
  translucent panels with `backdrop-filter: blur(20px) saturate(150%)`, 1px light borders, inner
  top highlight, soft deep shadows and pill-shaped controls. A `@supports not` fallback swaps the
  translucency for solid panels on browsers without `backdrop-filter`. Three slow CSS-drifting
  ambient orbs sit behind the page (skipped in print) and gently follow the pointer on fine-pointer
  desktops via CSS custom properties updated in `static/js/app.js` (never on coarse pointers or
  data-saver connections).
- **Icons** are inline SVG (no icon font).
- **Typography** uses the operating system's UI font, so no font files are downloaded.
- **Motion**: hover/press transitions use shared easing tokens, above-the-fold page heads fade up on
  load, and below-the-fold cards/panels are revealed with `IntersectionObserver` so nothing flashes
  before JS runs. On narrow screens the nav links become a single horizontally scrollable row
  instead of wrapping, and hover lifts are disabled on touch devices.
- **Accessibility**: visible `:focus-visible` rings, labelled controls, `aria-pressed` on the like
  button and theme toggle, `aria-current="page"` on active tabs/links, `aria-live` on the image counter and messages,
  keyboard arrows on the image carousel, and `prefers-reduced-motion` disables transitions,
  animations, scroll reveals and pointer-parallax.
- **Security**: server-side ownership/visibility checks on every mutation and detail/download/like/
  comment route; CSRF protection on all POST forms; autoescaping plus `nh3` Markdown sanitization;
  strict `http/https` URL validation; upload extension/size/content checks; private projects return
  404 to non-owners; cross-user edits return 403.

### Deliberately out of scope so far

Kept out to stay small and reliable:

- Notifications, full-text search engine.
- Real-time upload progress bars / chunked uploads (useful for large `.blend` files on unstable
  connections).
- Custom profile folders/ordering — profile sections are derived automatically from post kinds and
  projects.
- Draco/Meshopt-compressed glTF decoding and `.blend`/`.fbx` in-browser rendering — the self-hosted
  viewer loads standard uploaded `.glb`/`.gltf` files with Three.js `GLTFLoader`; external model
  URLs are not embedded because of CORS and availability.
- A fixed uploaded car GLB for the classic gallery hero — the background car is a tiny procedural
  Three.js mesh, opt-in per visit, so it adds no model download and the `/` landing never loads it.
- 3D gallery cards show posts that have a cover image (as the visible classic gallery cards do);
  pagination is 12 per page and animation runs only while the stage is on screen.

### Where future features plug in

- **Marketplace** → real gateways plug into the existing placeholder adapters in `marketplace/payments/`
  (`ZarinPalAdapter`, `PayPalAdapter`, `CryptoAdapter`, `IDPayAdapter`, `NextPayAdapter`,
  `PayPingAdapter`) behind `PaymentAdapter`; enable a gateway only after implementing its live API
  calls, verifying keys and testing callbacks. Add refunds/payouts on top of the stored order
  snapshots. Media already uses Django's storage alias, so `DJANGO_MEDIA_STORAGE_BACKEND` can be
  pointed at object storage without code changes.
- **Scaling** → Celery tasks and beat schedule are wired up; replace the memory broker only in
  development, add more tasks as needed, and point the cache/session backend at Redis in
  production (`CACHE_URL`/`REDIS_URL`). Query caching and invalidation live in `cdsm/caching.py`
  and the app signal modules.
- **Richer 3D viewer** → bundle Three.js `DRACOLoader`/`MeshoptDecoder` next to the vendored core and
  serve compressed uploads through `post_model`; the detail template already emits the protected
  model URL, and `model-viewer-runtime.js` is isolated from the classic gallery.
- **Notifications** → hook into `Follow`, `Like` and `Comment` model creation or views and add a
  notification model/inbox page.
