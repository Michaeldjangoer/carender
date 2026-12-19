import shutil
import tempfile
from io import BytesIO

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from posts.models import Post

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

    def test_logged_in_user_is_redirected_away_from_login_page(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("login"))
        self.assertEqual(response.status_code, 302)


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
