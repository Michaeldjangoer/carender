from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from posts.models import Post

from .models import ContactMessage
from .views import DEFAULT_CONTACT_EMAIL

VALID_CONTACT = {
    "name": "Maya Designer",
    "email": "maya@example.com",
    "subject": "Feedback on the gallery",
    "message": "I love the new sorting options. Keep up the great work!",
}


class AboutPageTests(TestCase):
    def test_about_page_returns_key_copy(self):
        response = self.client.get(reverse("about"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "social gallery for car designers")
        self.assertContains(response, "concept artists and 3D modelers")
        self.assertContains(response, "renders, sketches, articles and videos")
        self.assertContains(response, "3D files")
        self.assertContains(response, "marketplace")
        self.assertContains(response, "Caromputer")
        self.assertContains(response, 'href="https://github.com/Michaeldjangoer/caromputer"')
        self.assertContains(response, reverse("contact"))


class ContactPageTests(TestCase):
    @override_settings(CONTACT_EMAIL="owner@example.com")
    def test_contact_page_returns_form_and_direct_email(self):
        response = self.client.get(reverse("contact"))
        self.assertEqual(response.status_code, 200)
        for field_name in ("name", "email", "subject", "message"):
            self.assertContains(response, f'name="{field_name}"')
        self.assertContains(response, f'href="mailto:owner@example.com"')
        self.assertContains(response, "Replies may take a few days.")
        self.assertContains(response, reverse("about"))

    @override_settings(CONTACT_EMAIL="")
    def test_missing_contact_email_falls_back_safely(self):
        response = self.client.get(reverse("contact"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, DEFAULT_CONTACT_EMAIL)
        self.assertContains(response, f'href="mailto:{DEFAULT_CONTACT_EMAIL}"')

    @override_settings(CONTACT_EMAIL=None)
    def test_none_contact_email_falls_back_safely(self):
        response = self.client.get(reverse("contact"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, DEFAULT_CONTACT_EMAIL)

    def test_valid_contact_submission_creates_message_and_redirects(self):
        response = self.client.post(
            reverse("contact"),
            VALID_CONTACT,
            follow=True,
        )
        self.assertRedirects(response, reverse("contact"))
        self.assertContains(response, "Thanks for your message")
        message = ContactMessage.objects.get()
        self.assertEqual(message.name, VALID_CONTACT["name"])
        self.assertEqual(message.email, VALID_CONTACT["email"])
        self.assertEqual(message.subject, VALID_CONTACT["subject"])
        self.assertEqual(message.message, VALID_CONTACT["message"])
        self.assertFalse(message.is_handled)
        self.assertIsNotNone(message.created_at)

    def test_contact_submission_missing_required_fields_shows_errors(self):
        response = self.client.post(
            reverse("contact"),
            {"name": "", "email": "", "subject": "", "message": ""},
        )
        self.assertEqual(response.status_code, 200)
        form = response.context["form"]
        for field_name in ("name", "email", "subject", "message"):
            self.assertIn(field_name, form.errors)
        self.assertContains(response, "This field is required.", count=4)
        self.assertEqual(ContactMessage.objects.count(), 0)

    def test_contact_submission_invalid_email_and_long_message_show_errors(self):
        response = self.client.post(
            reverse("contact"),
            {
                "name": "Maya",
                "email": "not-an-email",
                "subject": "Hello",
                "message": "x" * 2001,
            },
        )
        self.assertEqual(response.status_code, 200)
        form = response.context["form"]
        self.assertIn("email", form.errors)
        self.assertIn("message", form.errors)
        self.assertContains(response, "Enter a valid email address.")
        self.assertContains(
            response,
            "Ensure this value has at most 2000 characters (it has 2001).",
        )
        self.assertEqual(ContactMessage.objects.count(), 0)

    @override_settings(
        RATE_LIMITS={"contact": "1/3600"},
        RATE_LIMIT_ENABLED=True,
    )
    def test_contact_submissions_are_rate_limited(self):
        cache.clear()
        self.addCleanup(cache.clear)
        with patch("cdsm.ratelimit.time.time", return_value=1_700_000_000.0):
            first = self.client.post(reverse("contact"), VALID_CONTACT)
            self.assertEqual(first.status_code, 302)
            self.assertEqual(ContactMessage.objects.count(), 1)

            blocked = self.client.post(reverse("contact"), VALID_CONTACT)
            self.assertEqual(blocked.status_code, 429)
            self.assertIn("Retry-After", blocked)
            self.assertContains(blocked, "Too many requests", status_code=429)
            self.assertEqual(ContactMessage.objects.count(), 1)


class FooterLinksTests(TestCase):
    def test_footer_has_about_and_contact_links_on_home_and_post_detail(self):
        author = User.objects.create_user("footer-author", password="design-pass-123")
        post = Post.objects.create(author=author, title="Post with footer links")

        about_url = reverse("about")
        contact_url = reverse("contact")
        for url in (reverse("gallery"), reverse("post_detail", args=[post.pk])):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
            self.assertContains(response, f'href="{about_url}"')
            self.assertContains(response, f'href="{contact_url}"')
            self.assertContains(response, ">About</a>")
            self.assertContains(response, ">Contact</a>")


class ContactMessageAdminTests(TestCase):
    def test_admin_mark_handled_action_updates_selected_messages(self):
        admin_user = User.objects.create_superuser(
            "contact-admin",
            "admin@example.com",
            "admin-pass-123",
        )
        message = ContactMessage.objects.create(**VALID_CONTACT)
        self.client.force_login(admin_user)

        changelist = self.client.get(
            reverse("admin:pages_contactmessage_changelist")
        )
        self.assertEqual(changelist.status_code, 200)
        self.assertContains(changelist, VALID_CONTACT["subject"])

        response = self.client.post(
            reverse("admin:pages_contactmessage_changelist"),
            {
                "action": "mark_handled",
                "_selected_action": [message.pk],
            },
        )
        self.assertEqual(response.status_code, 302)
        message.refresh_from_db()
        self.assertTrue(message.is_handled)
