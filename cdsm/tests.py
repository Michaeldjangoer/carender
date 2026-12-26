import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from accounts.models import Follow
from cdsm.cache_backends import ResilientRedisCache
from cdsm.caching import bump_cache_version, versioned_cache_key
from cdsm.config import database_config
from cdsm.ratelimit import client_ip
from django.test import RequestFactory
from marketplace.models import Order, Product
from posts.models import Comment, Like, Post, PostImage
from projects.models import Project

BASE_DIR = Path(settings.BASE_DIR)

SCRUB_ENV_PREFIXES = (
    "DJANGO_",
    "CELERY_",
    "RATE_LIMIT_",
    "MARKETPLACE_",
    "CACHE_",
)
SCRUB_ENV_KEYS = {
    "DATABASE_URL",
    "REDIS_URL",
    "DATABASE_CONN_MAX_AGE",
    "SECRET_KEY",
    "SECRET_KEY_FALLBACKS",
    "ALLOWED_HOSTS",
    "CSRF_TRUSTED_ORIGINS",
    "DEBUG",
    "RENDER_EXTERNAL_HOSTNAME",
    "RENDER_EXTERNAL_URL",
}


def run_django_script(script, env=None):
    """Run a small Python snippet in a clean settings environment."""
    child_env = os.environ.copy()
    for key in list(child_env):
        if key.startswith(SCRUB_ENV_PREFIXES) or key in SCRUB_ENV_KEYS:
            child_env.pop(key, None)
    child_env.update(env or {})
    return subprocess.run(
        [sys.executable, "-c", script],
        cwd=BASE_DIR,
        env=child_env,
        capture_output=True,
        text=True,
        timeout=60,
    )


PRODUCTION_ENV = {
    "DJANGO_SETTINGS_MODULE": "cdsm.settings.production",
    "SECRET_KEY": "unit-test-" + "s3cr3t" * 12,
    "ALLOWED_HOSTS": "example.com",
    "DATABASE_URL": "postgres://user:pass@localhost:5432/cdsm",
}


class SettingsSplitTests(SimpleTestCase):
    def test_production_settings_force_debug_off_and_hardening(self):
        env = {
            **PRODUCTION_ENV,
            "DJANGO_DEBUG": "1",
            "REDIS_URL": "redis://127.0.0.1:6379/0",
        }
        script = (
            "import json, django; from django.conf import settings; "
            "print(json.dumps({"
            "'debug': settings.DEBUG, "
            "'ssl_redirect': settings.SECURE_SSL_REDIRECT, "
            "'session_secure': settings.SESSION_COOKIE_SECURE, "
            "'csrf_secure': settings.CSRF_COOKIE_SECURE, "
            "'hsts': settings.SECURE_HSTS_SECONDS, "
            "'frame': settings.X_FRAME_OPTIONS, "
            "'nosniff': settings.SECURE_CONTENT_TYPE_NOSNIFF, "
            "'proxy_ssl': settings.SECURE_PROXY_SSL_HEADER, "
            "'session_engine': settings.SESSION_ENGINE, "
            "'cache_backend': settings.CACHES['default']['BACKEND'], "
            "'celery_eager': settings.CELERY_TASK_ALWAYS_EAGER, "
            "'email_backend': settings.EMAIL_BACKEND, "
            "'serve_media': settings.SERVE_MEDIA, "
            "'db_engine': settings.DATABASES['default']['ENGINE'], "
            "'db_conn_age': settings.DATABASES['default']['CONN_MAX_AGE'], "
            "'db_health': settings.DATABASES['default']['CONN_HEALTH_CHECKS']"
            "}))"
        )
        result = run_django_script(script, env)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertFalse(data["debug"])
        self.assertTrue(data["ssl_redirect"])
        self.assertTrue(data["session_secure"])
        self.assertTrue(data["csrf_secure"])
        self.assertGreaterEqual(data["hsts"], 31536000)
        self.assertEqual(data["frame"], "DENY")
        self.assertTrue(data["nosniff"])
        self.assertEqual(data["proxy_ssl"], ["HTTP_X_FORWARDED_PROTO", "https"])
        self.assertEqual(
            data["session_engine"],
            "django.contrib.sessions.backends.cached_db",
        )
        self.assertEqual(
            data["cache_backend"],
            "cdsm.cache_backends.ResilientRedisCache",
        )
        self.assertFalse(data["celery_eager"])
        self.assertEqual(
            data["email_backend"],
            "django.core.mail.backends.smtp.EmailBackend",
        )
        self.assertFalse(data["serve_media"])
        self.assertEqual(data["db_engine"], "django.db.backends.postgresql")
        self.assertEqual(data["db_conn_age"], 600)
        self.assertTrue(data["db_health"])

    def test_debug_false_values_apply_hardening(self):
        script = (
            "import json, django; from django.conf import settings; "
            "print(json.dumps({"
            "'debug': settings.DEBUG, "
            "'ssl_redirect': settings.SECURE_SSL_REDIRECT, "
            "'session_secure': settings.SESSION_COOKIE_SECURE, "
            "'csrf_secure': settings.CSRF_COOKIE_SECURE, "
            "'hsts': settings.SECURE_HSTS_SECONDS, "
            "'hsts_subdomains': settings.SECURE_HSTS_INCLUDE_SUBDOMAINS, "
            "'hsts_preload': settings.SECURE_HSTS_PRELOAD"
            "}))"
        )
        for env in (
            {"DJANGO_DEBUG": "0"},
            {"DJANGO_DEBUG": "false"},
            {"DEBUG": "0"},
            {"DEBUG": "false"},
        ):
            with self.subTest(env=env):
                result = run_django_script(
                    script,
                    {
                        "DJANGO_SETTINGS_MODULE": "cdsm.settings.development",
                        **env,
                    },
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                data = json.loads(result.stdout.strip().splitlines()[-1])
                self.assertFalse(data["debug"])
                self.assertTrue(data["ssl_redirect"])
                self.assertTrue(data["session_secure"])
                self.assertTrue(data["csrf_secure"])
                self.assertGreaterEqual(data["hsts"], 31536000)
                self.assertTrue(data["hsts_subdomains"])
                self.assertTrue(data["hsts_preload"])

    def test_production_always_allows_render_hosts(self):
        env = {
            **PRODUCTION_ENV,
            "ALLOWED_HOSTS": "cdsm.onrender.com,designer.example",
            "RENDER_EXTERNAL_HOSTNAME": "cdsm.onrender.com",
        }
        result = run_django_script(
            "import json, django; from django.conf import settings; "
            "print(json.dumps(settings.ALLOWED_HOSTS))",
            env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        hosts = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertIn("cdsm.onrender.com", hosts)
        self.assertIn(".onrender.com", hosts)
        self.assertIn("designer.example", hosts)

    def test_production_rejects_django_insecure_prefix(self):
        env = {
            **PRODUCTION_ENV,
            "SECRET_KEY": "django-insecure-" + "abcdefghij" * 5,
        }
        result = run_django_script(
            "import django; from django.conf import settings; print(settings.DEBUG)",
            env,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SECRET_KEY", result.stderr)

    def test_production_ignores_legacy_django_secret_key_variable(self):
        env = dict(PRODUCTION_ENV)
        env.pop("SECRET_KEY")
        env["DJANGO_SECRET_KEY"] = "unit-test-" + "s3cr3t" * 12
        result = run_django_script(
            "import django; from django.conf import settings; print(settings.DEBUG)",
            env,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SECRET_KEY", result.stderr)

    def test_manage_py_selects_production_from_debug_environment(self):
        env = {
            key: value
            for key, value in PRODUCTION_ENV.items()
            if key != "DJANGO_SETTINGS_MODULE"
        }
        script = (
            "import sys; "
            "sys.argv = ['manage.py', 'check', '--deploy', '--fail-level', 'WARNING']; "
            "import manage; manage.main()"
        )
        for debug_env in ({"DEBUG": "False"}, {"DJANGO_DEBUG": "0"}):
            with self.subTest(debug_env=debug_env):
                result = run_django_script(script, {**env, **debug_env})
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("no issues", result.stdout)

    def test_production_media_serving_is_opt_in(self):
        script = (
            "import django; from django.conf import settings; "
            "print(settings.SERVE_MEDIA)"
        )
        default = run_django_script(script, PRODUCTION_ENV)
        self.assertEqual(default.returncode, 0, default.stderr)
        self.assertEqual(default.stdout.strip().splitlines()[-1], "False")
        enabled = run_django_script(
            script,
            {**PRODUCTION_ENV, "DJANGO_SERVE_MEDIA": "true"},
        )
        self.assertEqual(enabled.returncode, 0, enabled.stderr)
        self.assertEqual(enabled.stdout.strip().splitlines()[-1], "True")

    def test_production_warns_when_smtp_is_not_configured(self):
        script = (
            "import django; from django.conf import settings; "
            "print(settings.EMAIL_BACKEND)"
        )
        result = run_django_script(script, PRODUCTION_ENV)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("smtp.EmailBackend", result.stdout)
        self.assertIn(
            "SMTP email is not configured in production", result.stderr
        )

    def test_production_configured_smtp_host_does_not_warn(self):
        script = (
            "import django; from django.conf import settings; "
            "print(settings.EMAIL_HOST)"
        )
        result = run_django_script(
            script,
            {**PRODUCTION_ENV, "DJANGO_EMAIL_HOST": "smtp.example.com"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines()[-1], "smtp.example.com"
        )
        self.assertNotIn("SMTP email is not configured", result.stderr)

    def test_production_requires_secret_allowed_hosts_and_database(self):
        script = "import django; from django.conf import settings; print(settings.DEBUG)"
        cases = [
            ("SECRET_KEY", "SECRET_KEY"),
            ("ALLOWED_HOSTS", "ALLOWED_HOSTS"),
            ("DATABASE_URL", "DATABASE_URL"),
        ]
        for env_key, expected in cases:
            with self.subTest(missing=env_key):
                env = dict(PRODUCTION_ENV)
                env.pop(env_key)
                result = run_django_script(script, env)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(expected, result.stderr)

    def test_production_rejects_development_secret(self):
        env = {
            **PRODUCTION_ENV,
            "SECRET_KEY": "dev-only-insecure-key-change-me-before-deploying",
        }
        result = run_django_script(
            "import django; from django.conf import settings; print(settings.DEBUG)",
            env,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SECRET_KEY", result.stderr)

    def test_production_rejects_wildcard_hosts_and_insecure_csrf_origins(self):
        cases = [
            ({"ALLOWED_HOSTS": "*"}, "ALLOWED_HOSTS"),
            ({"ALLOWED_HOSTS": "example.com,*"}, "ALLOWED_HOSTS"),
            (
                {"DJANGO_CSRF_TRUSTED_ORIGINS": "http://example.com"},
                "CSRF_TRUSTED_ORIGINS",
            ),
            (
                {"DJANGO_CSRF_TRUSTED_ORIGINS": "example.com"},
                "CSRF_TRUSTED_ORIGINS",
            ),
        ]
        for overrides, expected in cases:
            with self.subTest(overrides=overrides):
                env = {**PRODUCTION_ENV, **overrides}
                result = run_django_script(
                    "import django; from django.conf import settings; "
                    "print(settings.DEBUG)",
                    env,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(expected, result.stderr)

    def test_production_deploy_check_passes_for_render_environment(self):
        env = {
            **PRODUCTION_ENV,
            "ALLOWED_HOSTS": ".onrender.com,example.com",
            "DJANGO_CSRF_TRUSTED_ORIGINS": (
                "https://*.onrender.com,https://example.com"
            ),
        }
        script = (
            "import django; django.setup(); "
            "from django.core.management import call_command; "
            "call_command('check', deploy=True, fail_level='WARNING')"
        )
        result = run_django_script(script, env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("no issues", result.stdout)

    def test_development_defaults_need_no_environment(self):
        script = (
            "import json, django; from django.conf import settings; "
            "print(json.dumps({"
            "'debug': settings.DEBUG, "
            "'secret': settings.SECRET_KEY, "
            "'hosts': settings.ALLOWED_HOSTS, "
            "'cache': settings.CACHES['default']['BACKEND'], "
            "'session': settings.SESSION_ENGINE, "
            "'broker': settings.CELERY_BROKER_URL, "
            "'eager': settings.CELERY_TASK_ALWAYS_EAGER"
            "}))"
        )
        result = run_django_script(
            script,
            {"DJANGO_SETTINGS_MODULE": "cdsm.settings.development"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertTrue(data["debug"])
        self.assertTrue(data["secret"].startswith("dev-only"))
        self.assertIn("localhost", data["hosts"])
        self.assertEqual(
            data["cache"], "django.core.cache.backends.locmem.LocMemCache"
        )
        self.assertEqual(
            data["session"], "django.contrib.sessions.backends.db"
        )
        self.assertEqual(data["broker"], "memory://")
        self.assertTrue(data["eager"])


class DatabaseConfigTests(SimpleTestCase):
    def test_postgres_url_uses_persistent_health_checked_connections(self):
        config = database_config(
            "postgres://user:pass@db.example.com:5432/cdsm",
            sqlite_path=BASE_DIR / "db.sqlite3",
            conn_max_age=120,
        )
        self.assertEqual(config["ENGINE"], "django.db.backends.postgresql")
        self.assertEqual(config["NAME"], "cdsm")
        self.assertEqual(config["HOST"], "db.example.com")
        self.assertEqual(config["CONN_MAX_AGE"], 120)
        self.assertTrue(config["CONN_HEALTH_CHECKS"])

    def test_empty_url_falls_back_to_sqlite_with_timeout(self):
        config = database_config(
            "",
            sqlite_path=BASE_DIR / "local-test.sqlite3",
            sqlite_timeout=15,
        )
        self.assertEqual(config["ENGINE"], "django.db.backends.sqlite3")
        self.assertTrue(config["NAME"].endswith("local-test.sqlite3"))
        self.assertEqual(config["OPTIONS"]["timeout"], 15)
        self.assertEqual(config["CONN_MAX_AGE"], 0)
        self.assertFalse(config["CONN_HEALTH_CHECKS"])

    def test_sqlite_url_is_supported_too(self):
        config = database_config(
            "sqlite:///relative.sqlite3",
            sqlite_path=BASE_DIR / "unused.sqlite3",
        )
        self.assertEqual(config["ENGINE"], "django.db.backends.sqlite3")
        self.assertEqual(config["OPTIONS"]["timeout"], 20)


class CacheFoundationTests(SimpleTestCase):
    def test_versioned_key_changes_after_cache_invalidation(self):
        cache.clear()
        first = versioned_cache_key("test-domain", "page", 1)
        bump_cache_version("test-domain")
        second = versioned_cache_key("test-domain", "page", 1)
        self.assertNotEqual(first, second)
        cache.clear()

    def test_resilient_redis_cache_falls_back_when_redis_is_unreachable(self):
        backend = ResilientRedisCache(
            "redis://127.0.0.1:1/0",
            {
                "TIMEOUT": 30,
                "KEY_PREFIX": "fallback-test",
                "OPTIONS": {
                    "socket_connect_timeout": 0.05,
                    "socket_timeout": 0.05,
                    "FAILURE_COOLDOWN": 5,
                },
            },
        )
        with self.assertLogs("cdsm.cache_backends", level="WARNING"):
            backend.set("answer", 42, 30)
        self.assertEqual(backend.get("answer"), 42)
        self.assertTrue(backend.add("new-key", "value", 30))
        self.assertFalse(backend.add("new-key", "other", 30))
        self.assertEqual(backend.incr("answer", 1), 43)
        self.assertTrue(backend.has_key("answer"))
        backend.delete("answer")
        self.assertIsNone(backend.get("answer"))
        backend.close()

    def test_query_helpers_and_models_have_production_indexes(self):
        post_indexes = {tuple(index.fields) for index in Post._meta.indexes}
        self.assertIn(("-created_at",), post_indexes)
        self.assertIn(("author", "-created_at"), post_indexes)
        self.assertIn(("author", "kind", "-created_at"), post_indexes)
        self.assertIn(("kind", "-created_at"), post_indexes)

        image_indexes = {tuple(index.fields) for index in PostImage._meta.indexes}
        self.assertIn(("post", "order", "id"), image_indexes)

        order_indexes = {tuple(index.fields) for index in Order._meta.indexes}
        self.assertIn(("buyer", "product", "payment_status"), order_indexes)
        self.assertIn(("payment_status", "created_at"), order_indexes)

        project_indexes = {tuple(index.fields) for index in Project._meta.indexes}
        self.assertIn(("visibility", "-created_at"), project_indexes)

        follow_indexes = {tuple(index.fields) for index in Follow._meta.indexes}
        self.assertIn(("following", "-created_at"), follow_indexes)

    def test_database_override_variable_defaults(self):
        self.assertIn("timeout", settings.DATABASES["default"].get("OPTIONS", {}))


class CachedSessionTests(TestCase):
    def test_cached_db_session_backend_supports_login(self):
        user = User.objects.create_user(
            "session-user", password="StrongPass-9482"
        )
        with override_settings(
            SESSION_ENGINE="django.contrib.sessions.backends.cached_db"
        ):
            response = self.client.post(
                reverse("login"),
                {"username": user.username, "password": "StrongPass-9482"},
            )
            self.assertRedirects(response, reverse("gallery"))
            gallery = self.client.get(reverse("gallery"))
            self.assertContains(gallery, "Log out")


class ProxySSLRedirectTests(TestCase):
    @override_settings(
        ALLOWED_HOSTS=["testserver"],
        SECURE_SSL_REDIRECT=True,
        SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"),
    )
    def test_forwarded_proto_prevents_ssl_redirect_loop(self):
        insecure = self.client.get(reverse("gallery"))
        self.assertEqual(insecure.status_code, 301)
        self.assertTrue(insecure["Location"].startswith("https://"))
        secure = self.client.get(
            reverse("gallery"), HTTP_X_FORWARDED_PROTO="https"
        )
        self.assertEqual(secure.status_code, 200)


class RateLimitTests(TestCase):
    def setUp(self):
        # Freeze the fixed-window clock so requests in one test never straddle
        # a minute boundary (e.g. 1700000000 -> window ends 40s later).
        patcher = patch("cdsm.ratelimit.time.time", return_value=1_700_000_000.0)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_client_ip_can_trust_proxy_header_when_configured(self):
        request = RequestFactory().get(
            "/",
            REMOTE_ADDR="10.0.0.5",
            HTTP_X_FORWARDED_FOR="203.0.113.9, 10.0.0.5",
        )
        self.assertEqual(client_ip(request), "10.0.0.5")
        with override_settings(RATE_LIMIT_TRUST_X_FORWARDED_FOR=True):
            self.assertEqual(client_ip(request), "203.0.113.9")

    @override_settings(RATE_LIMITS={"login": "2/60"}, RATE_LIMIT_ENABLED=True)
    def test_login_is_rate_limited_and_returns_retry_after(self):
        User.objects.create_user("maya", password="design-pass-123")
        for _ in range(2):
            response = self.client.post(
                reverse("login"),
                {"username": "maya", "password": "wrong-password"},
            )
            self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse("login"),
            {"username": "maya", "password": "design-pass-123"},
        )
        self.assertEqual(response.status_code, 429)
        self.assertIn("Retry-After", response)
        self.assertContains(response, "Too many requests", status_code=429)

    @override_settings(RATE_LIMITS={"register": "2/3600"}, RATE_LIMIT_ENABLED=True)
    def test_registration_is_rate_limited(self):
        payload = {
            "username": "new-user",
            "display_name": "New",
            "email": "",
            "password1": "123",
            "password2": "123",
        }
        for _ in range(2):
            response = self.client.post(reverse("register"), payload)
            self.assertEqual(response.status_code, 200)
        response = self.client.post(reverse("register"), payload)
        self.assertEqual(response.status_code, 429)
        self.assertContains(response, "Too many requests", status_code=429)

    @override_settings(
        RATE_LIMITS={"purchase": "1/60"},
        RATE_LIMIT_ENABLED=True,
    )
    def test_purchase_is_rate_limited_per_user(self):
        seller = User.objects.create_user("seller", password="design-pass-123")
        buyer = User.objects.create_user("buyer", password="design-pass-123")
        product = Product.objects.create(
            seller=seller,
            kind=Product.Kind.COURSE,
            title="Rate limited course",
            description="A course.",
            price="15.00",
        )
        self.client.force_login(buyer)
        first = self.client.post(
            reverse("marketplace:buy", args=[product.pk])
        )
        self.assertEqual(first.status_code, 302)
        second = self.client.post(
            reverse("marketplace:buy", args=[product.pk])
        )
        self.assertEqual(second.status_code, 429)

    @override_settings(RATE_LIMITS={"upload": "1/60"}, RATE_LIMIT_ENABLED=True)
    def test_upload_views_are_rate_limited(self):
        user = User.objects.create_user("designer", password="design-pass-123")
        self.client.force_login(user)
        first = self.client.post(reverse("post_create"), {})
        self.assertEqual(first.status_code, 200)
        second = self.client.post(reverse("post_create"), {})
        self.assertEqual(second.status_code, 429)

    @override_settings(RATE_LIMITS={"like": "1/60"}, RATE_LIMIT_ENABLED=True)
    def test_like_is_rate_limited_per_user(self):
        author = User.objects.create_user("like-author", password="design-pass-123")
        fan = User.objects.create_user("like-fan", password="design-pass-123")
        post = Post.objects.create(author=author, title="Likeable design")
        self.client.force_login(fan)
        url = reverse("post_like", args=[post.pk])
        self.assertEqual(self.client.post(url).status_code, 302)
        self.assertEqual(Like.objects.filter(post=post).count(), 1)
        blocked = self.client.post(url)
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("Retry-After", blocked)
        self.assertEqual(Like.objects.filter(post=post).count(), 1)

    @override_settings(RATE_LIMITS={"comment": "1/60"}, RATE_LIMIT_ENABLED=True)
    def test_comment_is_rate_limited_per_user(self):
        author = User.objects.create_user("comment-author", password="design-pass-123")
        commenter = User.objects.create_user(
            "commenter", password="design-pass-123"
        )
        post = Post.objects.create(author=author, title="Commentable design")
        self.client.force_login(commenter)
        url = reverse("comment_create", args=[post.pk])
        self.assertEqual(self.client.post(url, {"body": "First"}).status_code, 302)
        self.assertEqual(Comment.objects.filter(post=post).count(), 1)
        blocked = self.client.post(url, {"body": "Second"})
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("Retry-After", blocked)
        self.assertEqual(Comment.objects.filter(post=post).count(), 1)

    @override_settings(RATE_LIMITS={"follow": "1/60"}, RATE_LIMIT_ENABLED=True)
    def test_follow_toggle_is_rate_limited_per_user(self):
        target = User.objects.create_user("follow-target", password="design-pass-123")
        follower = User.objects.create_user(
            "follow-fan", password="design-pass-123"
        )
        self.client.force_login(follower)
        url = reverse("toggle_follow", args=[target.username])
        self.assertEqual(self.client.post(url).status_code, 302)
        self.assertTrue(
            Follow.objects.filter(follower=follower, following=target).exists()
        )
        blocked = self.client.post(url)
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("Retry-After", blocked)
        self.assertTrue(
            Follow.objects.filter(follower=follower, following=target).exists()
        )

    @override_settings(
        RATE_LIMITS={"register": "1/3600"},
        RATE_LIMIT_ENABLED=False,
    )
    def test_rate_limiting_can_be_disabled_by_setting(self):
        payload = {
            "username": "",
            "display_name": "",
            "email": "",
            "password1": "123",
            "password2": "123",
        }
        for _ in range(2):
            response = self.client.post(reverse("register"), payload)
            self.assertEqual(response.status_code, 200)


class MediaServingTests(TestCase):
    def setUp(self):
        self._media_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._media_dir.cleanup)
        override = override_settings(
            MEDIA_ROOT=self._media_dir.name,
            SERVE_MEDIA=True,
        )
        override.enable()
        self.addCleanup(override.disable)
        self.owner = User.objects.create_user(
            "media-owner", password="design-pass-123"
        )
        self.other = User.objects.create_user(
            "media-other", password="design-pass-123"
        )

    def _post_with_image(self, *, project=None, name="cover.png", data=b"PNG-DATA"):
        post = Post.objects.create(
            author=self.owner,
            title="Media test",
            project=project,
        )
        image = PostImage.objects.create(
            post=post,
            image=SimpleUploadedFile(name, data, content_type="image/png"),
        )
        return post, image

    def test_public_post_image_is_served(self):
        _, image = self._post_with_image()
        response = self.client.get(image.image.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"PNG-DATA")
        self.assertEqual(response["Cache-Control"], "public, max-age=604800")

    def test_private_project_image_requires_owner(self):
        private = Project.objects.create(
            owner=self.owner,
            title="Private media",
            visibility=Project.Visibility.PRIVATE,
        )
        _, image = self._post_with_image(
            project=private, name="secret.png", data=b"SECRET"
        )
        self.assertEqual(self.client.get(image.image.url).status_code, 404)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(image.image.url).status_code, 404)
        self.client.force_login(self.owner)
        response = self.client.get(image.image.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"SECRET")
        self.assertEqual(response["Cache-Control"], "private, no-store")

    def test_draft_post_image_requires_owner(self):
        post, image = self._post_with_image(name="draft.png", data=b"DRAFT")
        post.is_draft = True
        post.save(update_fields=["is_draft"])
        self.assertEqual(self.client.get(image.image.url).status_code, 404)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(image.image.url).status_code, 404)
        self.client.force_login(self.owner)
        response = self.client.get(image.image.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"DRAFT")
        self.assertEqual(response["Cache-Control"], "private, no-store")

    def _post_with_thumbnail(self, *, project=None):
        post, image = self._post_with_image(project=project)
        image.thumbnail = SimpleUploadedFile(
            "cover-thumb.webp", b"THUMB-DATA", content_type="image/webp"
        )
        image.save(update_fields=["thumbnail"])
        return post, image

    def test_public_post_thumbnail_is_served_with_public_cache(self):
        _, image = self._post_with_thumbnail()
        response = self.client.get(image.thumbnail.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"THUMB-DATA")
        self.assertEqual(response["Cache-Control"], "public, max-age=604800")

    def test_private_and_draft_thumbnails_require_owner(self):
        private = Project.objects.create(
            owner=self.owner,
            title="Private thumbnails",
            visibility=Project.Visibility.PRIVATE,
        )
        _, private_image = self._post_with_thumbnail(project=private)
        draft_post, draft_image = self._post_with_thumbnail()
        draft_post.is_draft = True
        draft_post.save(update_fields=["is_draft"])

        for image in (private_image, draft_image):
            self.assertEqual(self.client.get(image.thumbnail.url).status_code, 404)
            self.client.force_login(self.other)
            self.assertEqual(self.client.get(image.thumbnail.url).status_code, 404)
            self.client.force_login(self.owner)
            response = self.client.get(image.thumbnail.url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(b"".join(response.streaming_content), b"THUMB-DATA")
            self.assertEqual(response["Cache-Control"], "private, no-store")
            self.client.logout()

    def test_project_files_never_served_by_public_media_route(self):
        post = Post.objects.create(
            author=self.owner,
            title="File post",
            kind=Post.Kind.FILE,
        )
        post.project_file = SimpleUploadedFile("model.blend", b"BLEND-DATA")
        post.save()
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(post.project_file.url).status_code, 404)
        download = self.client.get(reverse("post_download", args=[post.pk]))
        self.assertEqual(download.status_code, 200)
        self.assertEqual(b"".join(download.streaming_content), b"BLEND-DATA")

    def test_public_media_prefixes_are_served_and_unknown_paths_blocked(self):
        root = Path(settings.MEDIA_ROOT)
        for relative in (
            "avatars/2026/01/a.png",
            "resumes/2026/01/r.pdf",
            "marketplace/covers/2026/01/c.png",
        ):
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"FILE")
            response = self.client.get(f"{settings.MEDIA_URL}{relative}")
            self.assertEqual(response.status_code, 200, relative)
            self.assertEqual(b"".join(response.streaming_content), b"FILE")
        hidden = root / "private" / "secret.txt"
        hidden.parent.mkdir(parents=True, exist_ok=True)
        hidden.write_bytes(b"HIDDEN")
        response = self.client.get(f"{settings.MEDIA_URL}private/secret.txt")
        self.assertEqual(response.status_code, 404)

    @override_settings(SERVE_MEDIA=False)
    def test_media_serving_can_be_disabled(self):
        _, image = self._post_with_image()
        self.assertEqual(self.client.get(image.image.url).status_code, 404)
