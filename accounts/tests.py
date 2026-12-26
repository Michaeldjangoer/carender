import re
import shutil
import tempfile
from io import BytesIO
from urllib.parse import urlsplit
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from PIL import Image

from posts.models import Post
from projects.models import Project

from .models import Follow


def make_avatar(name="avatar.png", size=(80, 80), color=(120, 90, 255)):
    buffer = BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class RegistrationTests(TestCase):
    def test_register_creates_user_profile_and_logs_in(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "sara",
                "display_name": "Sara K.",
                "email": "sara@example.com",
                "password1": "StrongPass-9482",
                "password2": "StrongPass-9482",
            },
        )
        self.assertRedirects(response, reverse("gallery"))
        user = User.objects.get(username="sara")
        self.assertEqual(user.email, "sara@example.com")
        self.assertEqual(user.profile.display_name, "Sara K.")
        self.assertEqual(user.profile.name, "Sara K.")
        self.assertEqual(user.profile.initial, "S")

        # Session is authenticated now.
        gallery = self.client.get(reverse("gallery"))
        self.assertContains(gallery, "Log out")
        self.assertContains(gallery, reverse("profile", args=["sara"]))

    def test_display_name_falls_back_to_username(self):
        self.client.post(
            reverse("register"),
            {
                "username": "ali",
                "display_name": "",
                "email": "",
                "password1": "StrongPass-9482",
                "password2": "StrongPass-9482",
            },
        )
        user = User.objects.get(username="ali")
        self.assertEqual(user.profile.name, "ali")

    def test_mismatched_passwords_do_not_create_user(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "sara",
                "display_name": "Sara",
                "email": "",
                "password1": "StrongPass-9482",
                "password2": "DifferentPass-1111",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "The two password fields didn")
        self.assertFalse(User.objects.filter(username="sara").exists())

    def test_short_password_is_rejected(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "sara",
                "display_name": "Sara",
                "email": "",
                "password1": "123",
                "password2": "123",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="sara").exists())


class LoginLogoutTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("maya", password="design-pass-123")

    def test_login_with_valid_credentials(self):
        response = self.client.post(
            reverse("login"),
            {"username": "maya", "password": "design-pass-123"},
        )
        self.assertRedirects(response, reverse("gallery"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_login_honours_safe_next_parameter(self):
        next_url = reverse("post_create")
        response = self.client.post(
            reverse("login") + f"?next={next_url}",
            {"username": "maya", "password": "design-pass-123", "next": next_url},
        )
        self.assertRedirects(response, next_url)

    def test_login_ignores_external_next_parameter(self):
        response = self.client.post(
            reverse("login"),
            {"username": "maya", "password": "design-pass-123", "next": "https://evil.example/"},
        )
        self.assertRedirects(response, reverse("gallery"))

    def test_login_with_wrong_password_shows_error(self):
        response = self.client.post(
            reverse("login"),
            {"username": "maya", "password": "wrong-password"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_requires_post_and_clears_session(self):
        self.client.force_login(self.user)

        get_response = self.client.get(reverse("logout"))
        self.assertEqual(get_response.status_code, 405)

        post_response = self.client.post(reverse("logout"))
        self.assertRedirects(post_response, reverse("gallery"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_page_forgot_password_link(self):
        response = self.client.get(reverse("login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Forgot your password?")
        self.assertContains(response, reverse("password_reset"))
        self.assertContains(response, 'class="auth-card glass"')

    def test_logged_in_user_is_redirected_away_from_login_page(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("login"))
        self.assertEqual(response.status_code, 302)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class PasswordResetTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            "maya", email="maya@example.com", password="design-pass-123"
        )

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        mail.outbox = []

    def request_reset(self, email="maya@example.com"):
        return self.client.post(reverse("password_reset"), {"email": email})

    def reset_path_from_email(self, message):
        match = re.search(r"https?://[^\s]+/reset/[^\s]+", message.body)
        self.assertIsNotNone(match, message.body)
        return urlsplit(match.group(0)).path

    def test_reset_request_sends_email_with_token_and_redirects(self):
        response = self.request_reset()
        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["maya@example.com"])
        self.assertIn("Reset your Carender password", message.subject)
        self.assertIn("maya", message.body)
        path = self.reset_path_from_email(message)
        self.assertTrue(path.startswith("/reset/"))

        done = self.client.get(reverse("password_reset_done"))
        self.assertEqual(done.status_code, 200)
        self.assertContains(done, "Check your email")
        self.assertContains(done, "If an account exists for the email address")

    def test_reset_confirm_sets_new_password(self):
        self.request_reset()
        path = self.reset_path_from_email(mail.outbox[0])

        initial = self.client.get(path)
        self.assertEqual(initial.status_code, 302)
        set_password_path = initial["Location"]
        self.assertTrue(set_password_path.endswith("/set-password/"))

        form_page = self.client.get(set_password_path)
        self.assertEqual(form_page.status_code, 200)
        self.assertContains(form_page, "Choose a new password")
        self.assertContains(form_page, 'name="new_password1"')
        self.assertContains(form_page, 'name="new_password2"')
        self.assertContains(form_page, 'class="field-input"')

        new_password = "Cobalt-Fender-9482"
        response = self.client.post(
            set_password_path,
            {"new_password1": new_password, "new_password2": new_password},
        )
        self.assertRedirects(response, reverse("password_reset_complete"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))
        self.assertFalse(self.user.check_password("design-pass-123"))

        complete = self.client.get(reverse("password_reset_complete"))
        self.assertContains(complete, "Password updated")
        login = self.client.post(
            reverse("login"),
            {"username": "maya", "password": new_password},
        )
        self.assertRedirects(login, reverse("gallery"))

    def test_invalid_reset_token_shows_error_and_keeps_password(self):
        uidb64 = urlsafe_base64_encode(force_bytes(self.user.pk))
        invalid = self.client.get(
            reverse(
                "password_reset_confirm",
                kwargs={"uidb64": uidb64, "token": "invalid-token"},
            )
        )
        self.assertEqual(invalid.status_code, 200)
        self.assertFalse(invalid.context["validlink"])
        self.assertIsNone(invalid.context["form"])
        self.assertContains(invalid, "invalid or has expired")

        malformed = self.client.get(
            reverse(
                "password_reset_confirm",
                kwargs={"uidb64": "not-a-uid", "token": "bad-token"},
            )
        )
        self.assertEqual(malformed.status_code, 200)
        self.assertContains(malformed, "invalid or has expired")

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("design-pass-123"))

    def test_done_message_does_not_reveal_account_existence(self):
        existing = self.request_reset("maya@example.com")
        self.assertRedirects(existing, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)

        mail.outbox = []
        unknown = self.request_reset("nobody@example.com")
        self.assertRedirects(unknown, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

        done = self.client.get(reverse("password_reset_done"))
        self.assertContains(done, "If an account exists for the email address")
        self.assertNotContains(done, "No account")
        self.assertNotContains(done, "not found")

    def test_reset_request_invalid_email_shows_error(self):
        response = self.request_reset("not-an-email")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter a valid email address.")
        self.assertEqual(len(mail.outbox), 0)

    @override_settings(
        RATE_LIMITS={"password_reset": "1/3600"},
        RATE_LIMIT_ENABLED=True,
    )
    def test_reset_request_is_rate_limited(self):
        with patch("cdsm.ratelimit.time.time", return_value=1_700_000_000.0):
            first = self.request_reset()
            self.assertRedirects(first, reverse("password_reset_done"))
            self.assertEqual(len(mail.outbox), 1)

            blocked = self.request_reset()
            self.assertEqual(blocked.status_code, 429)
            self.assertIn("Retry-After", blocked)
            self.assertContains(blocked, "Too many requests", status_code=429)
            self.assertEqual(len(mail.outbox), 1)

            # The GET form still works for non-POST requests.
            self.assertEqual(
                self.client.get(reverse("password_reset")).status_code, 200
            )

    def test_reset_pages_share_the_auth_layout(self):
        form_page = self.client.get(reverse("password_reset"))
        self.assertEqual(form_page.status_code, 200)
        self.assertContains(form_page, 'class="auth-wrap"')
        self.assertContains(form_page, 'class="auth-card glass"')
        self.assertContains(form_page, 'name="email"')
        self.assertContains(form_page, 'class="field-input"')

        for url_name in ("password_reset_done", "password_reset_complete"):
            with self.subTest(url_name=url_name):
                page = self.client.get(reverse(url_name))
                self.assertEqual(page.status_code, 200)
                self.assertContains(page, 'class="auth-wrap"')
                self.assertContains(page, 'class="auth-card glass"')


class FollowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.maya = User.objects.create_user("maya", password="design-pass-123")
        cls.maya.profile.display_name = "Maya Designs"
        cls.maya.profile.save()
        cls.reza = User.objects.create_user("reza", password="design-pass-123")
        cls.reza.profile.display_name = "Reza K."
        cls.reza.profile.save()
        cls.sara = User.objects.create_user("sara", password="design-pass-123")

    def test_toggle_requires_login_and_post(self):
        url = reverse("toggle_follow", args=["reza"])
        anon = self.client.post(url)
        self.assertEqual(anon.status_code, 302)
        self.assertIn(reverse("login"), anon["Location"])

        self.client.force_login(self.maya)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(Follow.objects.count(), 0)

    def test_toggle_follows_then_unfollows(self):
        self.client.force_login(self.maya)
        url = reverse("toggle_follow", args=["reza"])

        response = self.client.post(url)
        self.assertRedirects(response, reverse("profile", args=["reza"]))
        self.assertTrue(
            Follow.objects.filter(follower=self.maya, following=self.reza).exists()
        )

        profile = self.client.get(reverse("profile", args=["reza"]))
        self.assertContains(profile, "Unfollow")
        self.assertEqual(profile.context["followers_count"], 1)
        self.assertEqual(profile.context["following_count"], 0)
        self.assertTrue(profile.context["is_following"])

        self.client.post(url)
        self.assertFalse(
            Follow.objects.filter(follower=self.maya, following=self.reza).exists()
        )
        profile = self.client.get(reverse("profile", args=["reza"]))
        self.assertNotContains(profile, "Unfollow")
        self.assertContains(profile, "Follow")
        self.assertEqual(profile.context["followers_count"], 0)

    def test_cannot_follow_self(self):
        self.client.force_login(self.maya)
        response = self.client.post(
            reverse("toggle_follow", args=["maya"]), follow=True
        )
        self.assertRedirects(response, reverse("profile", args=["maya"]))
        self.assertContains(response, "You cannot follow yourself")
        self.assertEqual(Follow.objects.count(), 0)

    def test_own_profile_has_no_follow_controls(self):
        self.client.force_login(self.maya)
        profile = self.client.get(reverse("profile", args=["maya"]))
        self.assertTrue(profile.context["is_self"])
        self.assertNotContains(profile, "Log in to follow")
        self.assertNotContains(profile, reverse("toggle_follow", args=["maya"]))

    def test_anonymous_sees_login_to_follow(self):
        profile = self.client.get(reverse("profile", args=["reza"]))
        self.assertContains(profile, "Log in to follow")
        self.assertContains(
            profile,
            reverse("login") + "?next=" + reverse("profile", args=["reza"]),
        )
        self.assertEqual(profile.context["followers_count"], 0)

    def test_profile_follower_and_following_counts(self):
        Follow.objects.create(follower=self.reza, following=self.maya)
        Follow.objects.create(follower=self.sara, following=self.maya)
        Follow.objects.create(follower=self.maya, following=self.reza)

        profile = self.client.get(reverse("profile", args=["maya"]))
        self.assertEqual(profile.context["followers_count"], 2)
        self.assertEqual(profile.context["following_count"], 1)
        self.assertContains(profile, "<span>followers</span>", html=True)
        self.assertContains(profile, "<span>following</span>", html=True)

    def test_database_prevents_duplicate_and_self_follows(self):
        Follow.objects.create(follower=self.maya, following=self.reza)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Follow.objects.create(follower=self.maya, following=self.reza)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Follow.objects.create(follower=self.maya, following=self.maya)

    def test_follow_migration_removes_stale_unique_follow_relation(self):
        from importlib import import_module
        from types import SimpleNamespace

        from django.db import connection

        migration = import_module("accounts.migrations.0002_follow")
        with connection.cursor() as cursor:
            cursor.execute(
                "CREATE TABLE follow_migration_probe (a integer, b integer)"
            )
            cursor.execute(
                "CREATE UNIQUE INDEX unique_follow "
                "ON follow_migration_probe (a, b)"
            )
        try:
            migration.drop_stale_unique_follow(
                None, SimpleNamespace(connection=connection)
            )
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT COUNT(*) FROM sqlite_master "
                    "WHERE type = 'index' AND name = 'unique_follow'"
                )
                self.assertEqual(cursor.fetchone()[0], 0)
        finally:
            with connection.cursor() as cursor:
                cursor.execute("DROP TABLE IF EXISTS follow_migration_probe")


class ProfileEditTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls._media_dir = tempfile.mkdtemp(prefix="cdsm-test-avatars-")
        cls._override = override_settings(MEDIA_ROOT=cls._media_dir)
        cls._override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._override.disable()
        shutil.rmtree(cls._media_dir, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        cls.maya = User.objects.create_user("maya", password="design-pass-123")
        cls.maya.profile.display_name = "Maya Designs"
        cls.maya.profile.save()
        cls.reza = User.objects.create_user("reza", password="design-pass-123")
        cls.maya_post = Post.objects.create(author=cls.maya, title="Maya coupe")

    def edit_url(self, username="maya"):
        return reverse("profile_edit", args=[username])

    def test_anonymous_is_redirected_to_login(self):
        response = self.client.get(self.edit_url())
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])
        self.assertIn("next=", response["Location"])

    def test_cannot_edit_another_users_profile(self):
        self.client.force_login(self.reza)
        self.assertEqual(self.client.get(self.edit_url("maya")).status_code, 403)
        response = self.client.post(
            self.edit_url("maya"), {"display_name": "Hacked", "bio": ""}
        )
        self.assertEqual(response.status_code, 403)
        self.maya.profile.refresh_from_db()
        self.assertEqual(self.maya.profile.display_name, "Maya Designs")

    def test_edit_page_renders_expected_fields(self):
        self.client.force_login(self.maya)
        response = self.client.get(self.edit_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertContains(response, 'id="id_display_name"')
        self.assertContains(response, 'id="id_bio"')
        self.assertContains(response, 'id="id_avatar"')
        self.assertContains(response, "Save changes")
        self.assertContains(response, "Back to profile")
        self.assertContains(response, "Choose image")
        self.assertContains(response, "avatar-preview")

    def test_update_display_name_and_bio(self):
        self.client.force_login(self.maya)
        response = self.client.post(
            self.edit_url(),
            {
                "display_name": "Maya F.",
                "bio": "Concept car artist based in Tehran.",
            },
        )
        self.assertRedirects(response, reverse("profile", args=["maya"]))
        self.maya.profile.refresh_from_db()
        self.assertEqual(self.maya.profile.display_name, "Maya F.")
        self.assertEqual(self.maya.profile.bio, "Concept car artist based in Tehran.")

        profile = self.client.get(reverse("profile", args=["maya"]))
        self.assertContains(profile, "Maya F.")
        self.assertContains(profile, "Concept car artist based in Tehran.")
        self.assertContains(profile, "Maya F. (@maya)")

    def test_blank_bio_is_allowed(self):
        self.client.force_login(self.maya)
        self.client.post(self.edit_url(), {"display_name": "Maya Designs", "bio": ""})
        self.maya.profile.refresh_from_db()
        self.assertEqual(self.maya.profile.bio, "")

    def test_too_long_bio_is_rejected(self):
        self.client.force_login(self.maya)
        response = self.client.post(
            self.edit_url(), {"display_name": "Maya Designs", "bio": "x" * 501}
        )
        self.assertEqual(response.status_code, 200)
        self.maya.profile.refresh_from_db()
        self.assertEqual(self.maya.profile.bio, "")

    def test_uploading_avatar_saves_and_displays_it(self):
        self.client.force_login(self.maya)
        response = self.client.post(
            self.edit_url(),
            {"display_name": "Maya Designs", "bio": "", "avatar": make_avatar()},
        )
        self.assertRedirects(response, reverse("profile", args=["maya"]))

        self.maya.profile.refresh_from_db()
        self.assertTrue(self.maya.profile.avatar)
        self.assertTrue(self.maya.profile.avatar.name.startswith("avatars/"))
        self.assertTrue(self.maya.profile.avatar.name.endswith(".png"))
        avatar_url = self.maya.profile.avatar.url

        profile = self.client.get(reverse("profile", args=["maya"]))
        self.assertContains(profile, avatar_url)
        self.assertContains(profile, "avatar-img")
        self.assertContains(profile, f'<img src="{avatar_url}"')

        detail = self.client.get(reverse("post_detail", args=[self.maya_post.pk]))
        self.assertContains(detail, avatar_url)

    def test_fake_image_is_rejected(self):
        self.client.force_login(self.maya)
        fake = SimpleUploadedFile("fake.png", b"not an image", content_type="image/png")
        response = self.client.post(
            self.edit_url(),
            {"display_name": "Maya Designs", "bio": "", "avatar": fake},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Upload a valid image")
        self.maya.profile.refresh_from_db()
        self.assertFalse(self.maya.profile.avatar)

    def test_unsupported_avatar_extension_is_rejected(self):
        self.client.force_login(self.maya)
        # Pillow knows .psd, so Django's image validator accepts it;
        # our narrower avatar allowlist must still reject it.
        upload = make_avatar(name="avatar.psd")
        response = self.client.post(
            self.edit_url(),
            {"display_name": "Maya Designs", "bio": "", "avatar": upload},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Unsupported avatar file type")
        self.maya.profile.refresh_from_db()
        self.assertFalse(self.maya.profile.avatar)

    @override_settings(MAX_AVATAR_SIZE=64)
    def test_avatar_over_size_limit_is_rejected(self):
        self.client.force_login(self.maya)
        response = self.client.post(
            self.edit_url(),
            {"display_name": "Maya Designs", "bio": "", "avatar": make_avatar()},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Avatars must be")
        self.maya.profile.refresh_from_db()
        self.assertFalse(self.maya.profile.avatar)

    def test_remove_current_avatar(self):
        self.client.force_login(self.maya)
        self.client.post(
            self.edit_url(),
            {"display_name": "Maya Designs", "bio": "", "avatar": make_avatar()},
        )
        self.maya.profile.refresh_from_db()
        self.assertTrue(self.maya.profile.avatar)

        response = self.client.post(
            self.edit_url(),
            {"display_name": "Maya Designs", "bio": "", "avatar-clear": "on"},
        )
        self.assertRedirects(response, reverse("profile", args=["maya"]))
        self.maya.profile.refresh_from_db()
        self.assertFalse(self.maya.profile.avatar)

        profile = self.client.get(reverse("profile", args=["maya"]))
        self.assertNotContains(profile, "avatar-img")

    def test_edit_button_only_shows_on_own_profile(self):
        self.client.force_login(self.maya)
        own = self.client.get(reverse("profile", args=["maya"]))
        self.assertContains(own, self.edit_url("maya"))

        other = self.client.get(reverse("profile", args=["reza"]))
        self.assertNotContains(other, self.edit_url("maya"))
        self.assertNotContains(other, self.edit_url("reza"))

    def test_edit_page_renders_new_profile_fields(self):
        self.client.force_login(self.maya)
        response = self.client.get(self.edit_url())
        for field_id in (
            "id_headline",
            "id_location",
            "id_website",
            "id_instagram_url",
            "id_artstation_url",
            "id_behance_url",
            "id_linkedin_url",
            "id_resume",
            "id_resume_file",
        ):
            self.assertContains(response, f'id="{field_id}"')
        self.assertContains(response, "Portfolio &amp; social links")
        self.assertContains(response, "Resume PDF")
        self.assertContains(response, "Choose PDF")

    def test_update_headline_location_website_and_resume(self):
        self.client.force_login(self.maya)
        response = self.client.post(
            self.edit_url(),
            {
                "display_name": "Maya F.",
                "headline": "Concept car designer & 3D artist",
                "bio": "Based in Tehran.",
                "location": "Tehran, Iran",
                "website": "https://maya.example/portfolio",
                "resume": "## Experience\n\n**Blender** modeling and Cycles lighting.",
            },
        )
        self.assertRedirects(response, reverse("profile", args=["maya"]))
        self.maya.profile.refresh_from_db()
        self.assertEqual(self.maya.profile.headline, "Concept car designer & 3D artist")
        self.assertEqual(self.maya.profile.location, "Tehran, Iran")
        self.assertEqual(self.maya.profile.website, "https://maya.example/portfolio")
        self.assertIn("## Experience", self.maya.profile.resume)

        overview = self.client.get(reverse("profile", args=["maya"]))
        self.assertContains(overview, "Concept car designer &amp; 3D artist")
        self.assertContains(overview, "Tehran, Iran")
        self.assertContains(overview, 'href="https://maya.example/portfolio"')
        self.assertContains(overview, 'rel="noopener noreferrer"')
        self.assertContains(overview, reverse("profile_resume", args=["maya"]))

        resume = self.client.get(reverse("profile_resume", args=["maya"]))
        self.assertContains(resume, "<h2>Experience</h2>")
        self.assertContains(resume, "<strong>Blender</strong>")
        self.assertTrue(resume.context["has_resume"])

    def test_resume_markdown_is_sanitized(self):
        self.client.force_login(self.maya)
        self.client.post(
            self.edit_url(),
            {
                "display_name": "Maya Designs",
                "resume": "## Skills\n\n<script>alert('xss')</script>\n\n- Blender",
            },
        )
        resume = self.client.get(reverse("profile_resume", args=["maya"]))
        self.assertContains(resume, "<h2>Skills</h2>")
        self.assertContains(resume, "<li>Blender</li>")
        self.assertNotContains(resume, "<script>alert")
        self.assertNotContains(resume, "alert(")

    def test_website_requires_http_or_https(self):
        self.client.force_login(self.maya)
        for bad in ("ftp://maya.example", "javascript:alert(1)"):
            with self.subTest(url=bad):
                response = self.client.post(
                    self.edit_url(),
                    {"display_name": "Maya Designs", "website": bad},
                )
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "valid URL")
                self.maya.profile.refresh_from_db()
                self.assertEqual(self.maya.profile.website, "")

    def test_update_social_links_and_show_them_on_profile(self):
        self.client.force_login(self.maya)
        response = self.client.post(
            self.edit_url(),
            {
                "display_name": "Maya Designs",
                "website": "https://maya.example/portfolio",
                "instagram_url": "https://instagram.com/mayadesigns",
                "artstation_url": "https://www.artstation.com/mayadesigns",
                "behance_url": "https://www.behance.net/mayadesigns",
                "linkedin_url": "https://www.linkedin.com/in/mayadesigns",
            },
        )
        self.assertRedirects(response, reverse("profile", args=["maya"]))
        self.maya.profile.refresh_from_db()
        expected = {
            "website": "https://maya.example/portfolio",
            "instagram_url": "https://instagram.com/mayadesigns",
            "artstation_url": "https://www.artstation.com/mayadesigns",
            "behance_url": "https://www.behance.net/mayadesigns",
            "linkedin_url": "https://www.linkedin.com/in/mayadesigns",
        }
        for field_name, value in expected.items():
            self.assertEqual(getattr(self.maya.profile, field_name), value)

        profile = self.client.get(reverse("profile", args=["maya"]))
        self.assertContains(profile, 'class="profile-links"')
        for field_name, label in (
            ("website", "Website"),
            ("instagram_url", "Instagram"),
            ("artstation_url", "ArtStation"),
            ("behance_url", "Behance"),
            ("linkedin_url", "LinkedIn"),
        ):
            self.assertContains(profile, f'href="{expected[field_name]}"')
            self.assertContains(profile, label)
        self.assertContains(profile, 'rel="noopener noreferrer"')

        # Links stay visible on every profile tab via the shared header.
        projects_tab = self.client.get(reverse("profile_projects", args=["maya"]))
        self.assertContains(
            projects_tab, 'href="https://www.artstation.com/mayadesigns"'
        )

    def test_social_links_are_accessible_buttons_on_header_and_resume(self):
        self.client.force_login(self.maya)
        response = self.client.post(
            self.edit_url(),
            {
                "display_name": "Maya Designs",
                "website": "https://maya.example/portfolio",
                "instagram_url": "https://instagram.com/mayadesigns",
                "artstation_url": "https://www.artstation.com/mayadesigns",
                "behance_url": "https://www.behance.net/mayadesigns",
                "linkedin_url": "https://www.linkedin.com/in/mayadesigns",
            },
        )
        self.assertRedirects(response, reverse("profile", args=["maya"]))

        for url_name in ("profile", "profile_resume"):
            with self.subTest(url_name=url_name):
                page = self.client.get(reverse(url_name, args=["maya"]))
                self.assertEqual(page.status_code, 200)
                self.assertContains(page, 'class="profile-link"', count=5)
                self.assertContains(page, 'aria-label="Website (opens in a new tab)"')
                self.assertContains(page, 'aria-label="Instagram (opens in a new tab)"')
                self.assertContains(page, 'rel="noopener noreferrer"')
                self.assertContains(page, 'target="_blank"')

    def test_social_links_require_http_or_https(self):
        self.client.force_login(self.maya)
        fields = (
            "instagram_url",
            "artstation_url",
            "behance_url",
            "linkedin_url",
        )
        for field_name in fields:
            for bad in ("ftp://maya.example", "javascript:alert(1)"):
                with self.subTest(field=field_name, url=bad):
                    response = self.client.post(
                        self.edit_url(),
                        {"display_name": "Maya Designs", field_name: bad},
                    )
                    self.assertEqual(response.status_code, 200)
                    self.assertContains(response, "valid URL")
                    self.maya.profile.refresh_from_db()
                    self.assertEqual(getattr(self.maya.profile, field_name), "")

    def test_headline_over_max_length_rejected(self):
        self.client.force_login(self.maya)
        response = self.client.post(
            self.edit_url(),
            {"display_name": "Maya Designs", "headline": "x" * 121},
        )
        self.assertEqual(response.status_code, 200)
        self.maya.profile.refresh_from_db()
        self.assertEqual(self.maya.profile.headline, "")

    def test_upload_pdf_resume_and_show_on_resume_tab(self):
        self.client.force_login(self.maya)
        pdf = SimpleUploadedFile(
            "maya-resume.pdf",
            b"%PDF-1.4\n%fake test pdf\n%%EOF\n",
            content_type="application/pdf",
        )
        response = self.client.post(
            self.edit_url(),
            {"display_name": "Maya Designs", "resume_file": pdf},
        )
        self.assertRedirects(response, reverse("profile", args=["maya"]))
        self.maya.profile.refresh_from_db()
        self.assertTrue(self.maya.profile.resume_file)
        self.assertTrue(self.maya.profile.resume_file.name.startswith("resumes/"))
        self.assertTrue(self.maya.profile.resume_file.name.endswith(".pdf"))

        resume = self.client.get(reverse("profile_resume", args=["maya"]))
        self.assertContains(resume, "Download resume (PDF)")
        self.assertContains(resume, self.maya.profile.resume_file.url)
        self.assertTrue(resume.context["has_resume"])

        edit_page = self.client.get(self.edit_url())
        self.assertContains(edit_page, "Current resume PDF")
        self.assertContains(edit_page, "Remove current resume PDF")

    def test_non_pdf_resume_extension_rejected(self):
        self.client.force_login(self.maya)
        upload = SimpleUploadedFile("resume.txt", b"%PDF-1.4 test")
        response = self.client.post(
            self.edit_url(),
            {"display_name": "Maya Designs", "resume_file": upload},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Resume must be a PDF file.")
        self.maya.profile.refresh_from_db()
        self.assertFalse(self.maya.profile.resume_file)

    def test_fake_pdf_resume_rejected(self):
        self.client.force_login(self.maya)
        upload = SimpleUploadedFile("resume.pdf", b"this is not a pdf")
        response = self.client.post(
            self.edit_url(),
            {"display_name": "Maya Designs", "resume_file": upload},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Resume must be a valid PDF file.")
        self.maya.profile.refresh_from_db()
        self.assertFalse(self.maya.profile.resume_file)

    @override_settings(MAX_RESUME_SIZE=64)
    def test_oversize_resume_rejected(self):
        self.client.force_login(self.maya)
        upload = SimpleUploadedFile("resume.pdf", b"%PDF-" + b"x" * 100)
        response = self.client.post(
            self.edit_url(),
            {"display_name": "Maya Designs", "resume_file": upload},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Resume PDFs must be")
        self.maya.profile.refresh_from_db()
        self.assertFalse(self.maya.profile.resume_file)

    def test_remove_current_resume_pdf(self):
        self.client.force_login(self.maya)
        self.client.post(
            self.edit_url(),
            {
                "display_name": "Maya Designs",
                "resume_file": SimpleUploadedFile("resume.pdf", b"%PDF-1.4 data"),
            },
        )
        self.maya.profile.refresh_from_db()
        self.assertTrue(self.maya.profile.resume_file)

        response = self.client.post(
            self.edit_url(),
            {
                "display_name": "Maya Designs",
                "resume_file-clear": "on",
            },
        )
        self.assertRedirects(response, reverse("profile", args=["maya"]))
        self.maya.profile.refresh_from_db()
        self.assertFalse(self.maya.profile.resume_file)


class ProfileCompletenessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.incomplete = User.objects.create_user(
            "newbie", password="design-pass-123"
        )
        profile = cls.incomplete.profile
        profile.display_name = "Newbie"
        profile.save()

        cls.complete = User.objects.create_user(
            "complete", password="design-pass-123"
        )
        profile = cls.complete.profile
        profile.display_name = "Complete Designer"
        profile.headline = "Concept car designer"
        profile.bio = "I design electric sports cars."
        profile.website = "https://complete.example/portfolio"
        profile.resume = "## Experience\n\n- Studio work"
        profile.avatar = "avatars/2026/01/complete.png"
        profile.save()

    def test_incomplete_profile_shows_hint_on_profile_and_edit(self):
        self.client.force_login(self.incomplete)
        profile = self.client.get(reverse("profile", args=["newbie"]))
        self.assertEqual(profile.status_code, 200)
        self.assertEqual(profile.context["completeness"]["percentage"], 17)
        self.assertEqual(profile.context["completeness"]["completed"], 1)
        self.assertContains(profile, "Profile completeness")
        self.assertContains(profile, "17%")
        self.assertContains(profile, "At least one social link")
        self.assertContains(profile, "role=\"progressbar\"")

        edit = self.client.get(reverse("profile_edit", args=["newbie"]))
        self.assertEqual(edit.status_code, 200)
        self.assertEqual(edit.context["completeness"]["percentage"], 17)
        self.assertContains(edit, "Profile completeness")
        self.assertContains(edit, "17%")

        self.client.logout()
        public = self.client.get(reverse("profile", args=["newbie"]))
        self.assertContains(public, "Profile completeness")

    def test_complete_profile_hides_hint_on_profile_and_edit(self):
        self.client.force_login(self.complete)
        profile = self.client.get(reverse("profile", args=["complete"]))
        self.assertEqual(profile.status_code, 200)
        self.assertEqual(profile.context["completeness"]["percentage"], 100)
        self.assertTrue(profile.context["completeness"]["complete"])
        self.assertNotContains(profile, "Profile completeness")

        edit = self.client.get(reverse("profile_edit", args=["complete"]))
        self.assertEqual(edit.status_code, 200)
        self.assertEqual(edit.context["completeness"]["percentage"], 100)
        self.assertTrue(edit.context["completeness"]["complete"])
        self.assertNotContains(edit, "Profile completeness")

    def test_pdf_resume_counts_towards_completeness(self):
        user = User.objects.create_user("pdfuser", password="design-pass-123")
        profile = user.profile
        profile.resume_file = "resumes/2026/01/cv.pdf"
        profile.save()
        resume_item = next(
            item for item in profile.completeness["items"] if item["key"] == "resume"
        )
        self.assertTrue(resume_item["done"])
        self.assertEqual(profile.completeness["percentage"], 17)

    def test_unsafe_social_urls_are_never_rendered_as_buttons(self):
        user = User.objects.create_user("unsafe", password="design-pass-123")
        profile = user.profile
        profile.display_name = "Unsafe"
        profile.website = "javascript:alert(1)"
        profile.instagram_url = "ftp://example.com/profile"
        profile.save()

        self.assertFalse(profile.has_social_links)
        self.assertEqual(profile.social_links, [])
        self.assertEqual(profile.completeness["percentage"], 17)

        self.client.force_login(user)
        page = self.client.get(reverse("profile", args=["unsafe"]))
        self.assertNotContains(page, "javascript:alert")
        self.assertNotContains(page, "profile-link")


class ProfileTabsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.maya = User.objects.create_user("maya", password="design-pass-123")
        cls.maya.profile.display_name = "Maya Designs"
        cls.maya.profile.save()
        cls.reza = User.objects.create_user("reza", password="design-pass-123")

        cls.post_3d = Post.objects.create(
            author=cls.maya, kind="render3d", title="3D render study"
        )
        cls.post_2d = Post.objects.create(
            author=cls.maya, kind="render2d", title="2D render study"
        )
        cls.post_sketch = Post.objects.create(
            author=cls.maya, kind="sketch", title="Sketch study"
        )
        cls.article = Post.objects.create(
            author=cls.maya,
            kind="article",
            title="Article about aero",
            body="## Aero\n\nDownforce notes.",
        )
        cls.readme = Post.objects.create(
            author=cls.maya,
            kind="readme",
            title="README for build",
            body="## Setup\n\nOpen the file.",
        )
        cls.video = Post.objects.create(
            author=cls.maya,
            kind="video",
            title="Modeling timelapse",
            video_url="https://www.youtube.com/watch?v=abc",
        )
        cls.file_post = Post.objects.create(
            author=cls.maya,
            kind="file",
            title="3D model download",
            external_url="https://example.com/model",
        )

        cls.public_project = Project.objects.create(
            owner=cls.maya, title="Public Build", visibility="public"
        )
        cls.private_project = Project.objects.create(
            owner=cls.maya, title="Secret Build", visibility="private"
        )
        cls.private_render = Post.objects.create(
            author=cls.maya,
            project=cls.private_project,
            kind="render3d",
            title="Private render",
        )
        cls.private_article = Post.objects.create(
            author=cls.maya,
            project=cls.private_project,
            kind="article",
            title="Secret article",
            body="Private notes.",
        )
        cls.reza_private_project = Project.objects.create(
            owner=cls.reza, title="Reza Secret Build", visibility="private"
        )

    def test_overview_shows_visual_kinds_and_all_tab_links(self):
        response = self.client.get(reverse("profile", args=["maya"]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["section"], "overview")
        for title in ("3D render study", "2D render study", "Sketch study"):
            self.assertContains(response, title)
        for title in (
            "Article about aero",
            "README for build",
            "Modeling timelapse",
            "3D model download",
            "Private render",
        ):
            self.assertNotContains(response, title)

        for url_name in (
            "profile",
            "profile_projects",
            "profile_articles",
            "profile_videos",
            "profile_files",
            "profile_resume",
        ):
            self.assertContains(response, reverse(url_name, args=["maya"]))
        for label in ("Overview", "Projects", "Articles", "Videos", "3D Files", "Resume"):
            self.assertContains(response, label)
        self.assertContains(response, 'aria-current="page"')

        self.assertEqual(response.context["design_count"], 3)
        self.assertEqual(response.context["projects_count"], 1)
        self.assertEqual(response.context["articles_count"], 2)
        self.assertEqual(response.context["videos_count"], 1)
        self.assertEqual(response.context["files_count"], 1)

    def test_overview_shows_recent_visible_projects(self):
        anon = self.client.get(reverse("profile", args=["maya"]))
        self.assertContains(anon, "Projects by Maya Designs")
        self.assertContains(anon, "Public Build")
        self.assertNotContains(anon, "Secret Build")
        self.assertContains(anon, "View all (1)")
        self.assertEqual(
            [project.title for project in anon.context["featured_projects"]],
            ["Public Build"],
        )

        self.client.force_login(self.reza)
        other = self.client.get(reverse("profile", args=["maya"]))
        self.assertContains(other, "Public Build")
        self.assertNotContains(other, "Secret Build")

        self.client.force_login(self.maya)
        owner = self.client.get(reverse("profile", args=["maya"]))
        self.assertEqual(
            {project.title for project in owner.context["featured_projects"]},
            {"Public Build", "Secret Build"},
        )
        self.assertContains(owner, "Secret Build")
        self.assertContains(owner, "Private")

        for index in range(3):
            Project.objects.create(
                owner=self.maya,
                title=f"Extra project {index}",
                visibility="public",
            )
        many = self.client.get(reverse("profile", args=["maya"]))
        self.assertEqual(many.context["projects_count"], 5)
        self.assertEqual(len(many.context["featured_projects"]), 3)
        self.assertContains(many, "View all (5)")

    def test_projects_tab_public_and_private_visibility(self):
        url = reverse("profile_projects", args=["maya"])
        anon = self.client.get(url)
        self.assertEqual(anon.status_code, 200)
        self.assertEqual(anon.context["section"], "projects")
        self.assertContains(anon, "Public Build")
        self.assertNotContains(anon, "Secret Build")
        self.assertNotContains(anon, "Reza Secret Build")
        self.assertEqual(anon.context["total_projects"], 1)

        self.client.force_login(self.reza)
        other = self.client.get(url)
        self.assertContains(other, "Public Build")
        self.assertNotContains(other, "Secret Build")

        self.client.force_login(self.maya)
        owner = self.client.get(url)
        self.assertContains(owner, "Public Build")
        self.assertContains(owner, "Secret Build")
        self.assertContains(owner, "Private")
        self.assertNotContains(owner, "Reza Secret Build")
        self.assertEqual(owner.context["total_projects"], 2)

    def test_articles_tab_lists_articles_and_readmes(self):
        self.client.force_login(self.reza)
        response = self.client.get(reverse("profile_articles", args=["maya"]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["section"], "articles")
        self.assertEqual(response.context["total_posts"], 2)
        self.assertContains(response, "Article about aero")
        self.assertContains(response, "README for build")
        self.assertContains(response, "Articles &amp; READMEs by Maya Designs")
        self.assertNotContains(response, "3D render study")
        self.assertNotContains(response, "Modeling timelapse")
        self.assertNotContains(response, "Secret article")

        self.client.force_login(self.maya)
        own = self.client.get(reverse("profile_articles", args=["maya"]))
        self.assertContains(own, "Secret article")
        self.assertEqual(own.context["total_posts"], 3)

    def test_videos_tab_lists_only_videos(self):
        response = self.client.get(reverse("profile_videos", args=["maya"]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["section"], "videos")
        self.assertEqual(response.context["total_posts"], 1)
        self.assertContains(response, "Modeling timelapse")
        self.assertContains(response, "Videos by Maya Designs")
        self.assertNotContains(response, "Article about aero")
        self.assertNotContains(response, "3D model download")

    def test_files_tab_lists_only_3d_files(self):
        response = self.client.get(reverse("profile_files", args=["maya"]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["section"], "files")
        self.assertEqual(response.context["total_posts"], 1)
        self.assertContains(response, "3D model download")
        self.assertContains(response, "3D Files by Maya Designs")
        self.assertContains(response, "3D File")
        self.assertNotContains(response, "Article about aero")

    def test_resume_tab_empty_state_and_markdown(self):
        anon = self.client.get(reverse("profile_resume", args=["maya"]))
        self.assertEqual(anon.status_code, 200)
        self.assertEqual(anon.context["section"], "resume")
        self.assertFalse(anon.context["has_resume"])
        self.assertContains(anon, "No resume yet")
        self.assertNotContains(anon, "Edit profile")

        self.client.force_login(self.maya)
        own_empty = self.client.get(reverse("profile_resume", args=["maya"]))
        self.assertContains(own_empty, "No resume yet")
        self.assertContains(own_empty, reverse("profile_edit", args=["maya"]))

        self.maya.profile.resume = "## Experience\n\n- **Blender** artist"
        self.maya.profile.save()
        response = self.client.get(reverse("profile_resume", args=["maya"]))
        self.assertTrue(response.context["has_resume"])
        self.assertContains(response, "<h2>Experience</h2>")
        self.assertContains(response, "<strong>Blender</strong>")
        self.assertContains(response, "tab-dot")

    def test_empty_section_states(self):
        sara = User.objects.create_user("sara", password="design-pass-123")
        self.client.force_login(sara)
        for url_name, expected in (
            ("profile", "No designs yet"),
            ("profile_projects", "No projects yet"),
            ("profile_articles", "No articles yet"),
            ("profile_videos", "No videos yet"),
            ("profile_files", "No 3D files yet"),
            ("profile_resume", "No resume yet"),
        ):
            with self.subTest(section=url_name):
                response = self.client.get(reverse(url_name, args=["sara"]))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, expected)
                self.assertNotContains(response, "3D render study")

    def test_drafts_tab_is_private_and_empty_state_has_cta(self):
        url = reverse("profile_drafts", args=["maya"])
        anon = self.client.get(url)
        self.assertEqual(anon.status_code, 302)
        self.assertIn(reverse("login"), anon["Location"])

        self.client.force_login(self.reza)
        self.assertEqual(self.client.get(url).status_code, 404)

        self.client.force_login(self.maya)
        empty = self.client.get(url)
        self.assertEqual(empty.status_code, 200)
        self.assertEqual(empty.context["section"], "drafts")
        self.assertEqual(empty.context["total_drafts"], 0)
        self.assertContains(empty, "No drafts yet")
        self.assertContains(empty, "Start a draft")
        self.assertContains(empty, reverse("post_create"))
        self.assertContains(empty, reverse("profile_drafts", args=["maya"]))
        self.assertNotContains(empty, "3D render study")

    def test_owner_drafts_tab_lists_only_own_drafts(self):
        Post.objects.create(
            author=self.maya,
            kind="sketch",
            title="Private draft sketch",
            is_draft=True,
        )
        Post.objects.create(
            author=self.maya,
            kind="sketch",
            title="Private draft no image",
            is_draft=True,
        )
        self.client.force_login(self.maya)
        response = self.client.get(reverse("profile_drafts", args=["maya"]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_drafts"], 2)
        self.assertContains(response, "Private draft sketch")
        self.assertContains(response, "Private draft no image")
        self.assertContains(response, "badge-draft")
        self.assertNotContains(response, "3D render study")

        overview = self.client.get(reverse("profile", args=["maya"]))
        self.assertContains(overview, reverse("profile_drafts", args=["maya"]))
        self.assertContains(overview, "Drafts")
        self.assertEqual(overview.context["drafts_count"], 2)

        self.client.force_login(self.reza)
        self.assertEqual(
            self.client.get(reverse("profile_drafts", args=["maya"])).status_code,
            404,
        )

    def test_unknown_profile_section_is_404(self):
        for url_name in (
            "profile_projects",
            "profile_articles",
            "profile_videos",
            "profile_files",
            "profile_resume",
        ):
            with self.subTest(url_name=url_name):
                self.assertEqual(
                    self.client.get(reverse(url_name, args=["nobody"])).status_code,
                    404,
                )
