from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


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
