"""Tests for the staff-only admin dashboard (Phase C10)."""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import Follow
from marketplace.models import Order, Product
from pages.models import ContactMessage
from posts.forms import PostForm
from posts.models import Post, PostImage
from posts.tests import MediaTestCase, make_image
from projects.models import Project


class DashboardAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(
            "dash-staff",
            password="design-pass-123",
            is_staff=True,
        )
        cls.superuser = User.objects.create_superuser(
            "dash-super",
            "super@example.com",
            "design-pass-123",
        )
        cls.member = User.objects.create_user(
            "dash-member",
            password="design-pass-123",
        )
        cls.post = Post.objects.create(
            author=cls.member,
            title="Member secret draft title",
            is_draft=True,
        )

    def test_anonymous_is_redirected_to_login(self):
        for url in (
            reverse("dashboard:index"),
            reverse("dashboard:contact_list"),
            reverse("dashboard:contact_detail", args=[1]),
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302, url)
            self.assertIn(reverse("login"), response["Location"])

    def test_non_staff_gets_403_and_sees_no_dashboard_data(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse("dashboard:index"))
        self.assertEqual(response.status_code, 403)
        self.assertNotContains(response, "Admin dashboard", status_code=403)
        self.assertNotContains(response, self.post.title, status_code=403)

        response = self.client.get(reverse("dashboard:contact_list"))
        self.assertEqual(response.status_code, 403)

    def test_staff_and_superuser_can_open_dashboard(self):
        for account in (self.staff, self.superuser):
            self.client.force_login(account)
            response = self.client.get(reverse("dashboard:index"))
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "Admin dashboard")
            self.assertContains(response, "Health diagnostics")

    def test_dashboard_link_only_appears_in_navbar_for_staff(self):
        dashboard_url = reverse("dashboard:index")
        anonymous = self.client.get(reverse("gallery"))
        self.assertNotContains(anonymous, dashboard_url)

        self.client.force_login(self.member)
        member_response = self.client.get(reverse("gallery"))
        self.assertNotContains(member_response, dashboard_url)

        self.client.force_login(self.staff)
        staff_response = self.client.get(reverse("gallery"))
        self.assertContains(staff_response, f'href="{dashboard_url}"')
        self.assertContains(staff_response, "Dashboard")

    def test_non_staff_cannot_use_toggle_endpoints(self):
        product = Product.objects.create(
            seller=self.member,
            kind=Product.Kind.COURSE,
            title="Toggle protected course",
            price=Decimal("15.00"),
        )
        contact = ContactMessage.objects.create(
            name="Visitor",
            email="visitor@example.com",
            subject="Protected message",
            message="Hello",
        )
        post_hidden_url = reverse(
            "dashboard:toggle_post_hidden", args=[self.post.pk]
        )
        product_url = reverse(
            "dashboard:toggle_product_active", args=[product.pk]
        )
        contact_url = reverse(
            "dashboard:toggle_contact_handled", args=[contact.pk]
        )

        self.client.force_login(self.member)
        for url in (post_hidden_url, product_url, contact_url):
            response = self.client.post(url)
            self.assertEqual(response.status_code, 403, url)

        self.post.refresh_from_db()
        product.refresh_from_db()
        contact.refresh_from_db()
        self.assertFalse(self.post.is_hidden)
        self.assertTrue(product.is_active)
        self.assertFalse(contact.is_handled)

    def test_anonymous_toggle_post_redirects_to_login_and_changes_nothing(self):
        response = self.client.post(
            reverse("dashboard:toggle_post_hidden", args=[self.post.pk])
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])
        self.post.refresh_from_db()
        self.assertFalse(self.post.is_hidden)

    def test_toggles_require_staff_and_post(self):
        self.client.force_login(self.staff)
        url = reverse("dashboard:toggle_post_hidden", args=[self.post.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 405)
        self.post.refresh_from_db()
        self.assertFalse(self.post.is_hidden)


class DashboardCsrfTests(TestCase):
    def test_toggle_requires_csrf_token(self):
        staff = User.objects.create_user(
            "csrf-staff",
            password="design-pass-123",
            is_staff=True,
        )
        post = Post.objects.create(author=staff, title="CSRF target")
        client = Client(enforce_csrf_checks=True)
        client.force_login(staff)
        url = reverse("dashboard:toggle_post_hidden", args=[post.pk])

        rejected = client.post(url)
        self.assertEqual(rejected.status_code, 403)
        post.refresh_from_db()
        self.assertFalse(post.is_hidden)

        client.get(reverse("dashboard:index"))
        csrf_token = client.cookies["csrftoken"].value
        accepted = client.post(url, {"csrfmiddlewaretoken": csrf_token})
        self.assertEqual(accepted.status_code, 302)
        post.refresh_from_db()
        self.assertTrue(post.is_hidden)


class DashboardMetricsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        now = timezone.now()
        cls.staff = User.objects.create_user(
            "metrics-staff",
            password="design-pass-123",
            is_staff=True,
        )
        cls.author = User.objects.create_user(
            "metrics-author",
            password="design-pass-123",
        )
        cls.buyer = User.objects.create_user(
            "metrics-buyer",
            password="design-pass-123",
        )
        cls.new_user = User.objects.create_user(
            "metrics-new",
            password="design-pass-123",
        )
        old_join = now - timedelta(days=40)
        User.objects.filter(
            pk__in=[cls.staff.pk, cls.author.pk, cls.buyer.pk]
        ).update(date_joined=old_join)

        cls.public_project = Project.objects.create(
            owner=cls.author,
            title="Public metrics project",
            visibility=Project.Visibility.PUBLIC,
        )
        cls.private_project = Project.objects.create(
            owner=cls.author,
            title="Private metrics project",
            visibility=Project.Visibility.PRIVATE,
        )

        cls.published = Post.objects.create(
            author=cls.author,
            title="Published metrics post",
            kind=Post.Kind.RENDER_3D,
        )
        cls.draft = Post.objects.create(
            author=cls.author,
            title="Draft metrics post",
            kind=Post.Kind.ARTICLE,
            is_draft=True,
        )
        cls.hidden = Post.objects.create(
            author=cls.author,
            title="Hidden metrics post",
            kind=Post.Kind.FILE,
            is_hidden=True,
        )

        cls.active_product = Product.objects.create(
            seller=cls.author,
            kind=Product.Kind.COURSE,
            title="Active metrics course",
            price=Decimal("40.00"),
            is_active=True,
        )
        cls.second_active = Product.objects.create(
            seller=cls.author,
            kind=Product.Kind.COURSE,
            title="Second active metrics course",
            price=Decimal("30.00"),
            is_active=True,
        )
        cls.inactive_product = Product.objects.create(
            seller=cls.author,
            kind=Product.Kind.COURSE,
            title="Inactive metrics course",
            price=Decimal("20.00"),
            is_active=False,
        )

        paid_at = now - timedelta(hours=2)
        cls.paid_usd = Order.objects.create(
            buyer=cls.buyer,
            seller=cls.author,
            seller_username=cls.author.username,
            product=cls.active_product,
            product_title=cls.active_product.display_title,
            product_kind=Product.Kind.COURSE,
            amount=Decimal("100.00"),
            currency=Product.Currency.USD,
            platform_fee=Decimal("10.00"),
            commission_rate=Decimal("0.1000"),
            payment_status=Order.PaymentStatus.PAID,
            paid_at=paid_at,
        )
        cls.paid_toman = Order.objects.create(
            buyer=cls.new_user,
            seller=cls.author,
            seller_username=cls.author.username,
            product=cls.second_active,
            product_title=cls.second_active.display_title,
            product_kind=Product.Kind.COURSE,
            amount=Decimal("500000.00"),
            currency=Product.Currency.TOMAN,
            platform_fee=Decimal("5000.00"),
            commission_rate=Decimal("0.0100"),
            payment_status=Order.PaymentStatus.PAID,
            paid_at=paid_at,
        )
        Order.objects.create(
            buyer=cls.buyer,
            seller=cls.author,
            product=cls.inactive_product,
            product_title="Pending metrics order",
            product_kind=Product.Kind.COURSE,
            amount=Decimal("50.00"),
            currency=Product.Currency.USD,
            platform_fee=Decimal("5.00"),
            payment_status=Order.PaymentStatus.PENDING,
        )
        Order.objects.create(
            buyer=cls.new_user,
            seller=cls.author,
            product_title="Cancelled metrics order",
            product_kind=Product.Kind.COURSE,
            amount=Decimal("30.00"),
            currency=Product.Currency.USD,
            platform_fee=Decimal("3.00"),
            payment_status=Order.PaymentStatus.CANCELLED,
        )

        ContactMessage.objects.create(
            name="Open One",
            email="open1@example.com",
            subject="Open message one",
            message="First open",
        )
        ContactMessage.objects.create(
            name="Open Two",
            email="open2@example.com",
            subject="Open message two",
            message="Second open",
        )
        ContactMessage.objects.create(
            name="Handled One",
            email="handled@example.com",
            subject="Handled message",
            message="Already handled",
            is_handled=True,
        )

    def test_known_fixture_metrics_are_exact(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("dashboard:index"))
        self.assertEqual(response.status_code, 200)
        metrics = response.context["metrics"]

        self.assertEqual(metrics["users_total"], 4)
        self.assertEqual(metrics["users_new_7d"], 1)
        self.assertEqual(metrics["posts_total"], 3)
        self.assertEqual(metrics["posts_published"], 2)
        self.assertEqual(metrics["posts_drafts"], 1)
        self.assertEqual(metrics["posts_hidden"], 1)
        self.assertEqual(metrics["projects_total"], 2)
        self.assertEqual(metrics["projects_public"], 1)
        self.assertEqual(metrics["projects_private"], 1)
        self.assertEqual(metrics["products_total"], 3)
        self.assertEqual(metrics["products_active"], 2)
        self.assertEqual(metrics["products_inactive"], 1)
        self.assertEqual(metrics["orders_total"], 4)
        self.assertEqual(metrics["orders_pending"], 1)
        self.assertEqual(metrics["orders_paid"], 2)
        self.assertEqual(metrics["orders_cancelled"], 1)
        self.assertEqual(metrics["contacts_open"], 2)
        self.assertEqual(metrics["contacts_total"], 3)

        self.assertEqual(metrics["gross_total"], Decimal("500100.00"))
        self.assertEqual(metrics["platform_fees_total"], Decimal("5010.00"))
        self.assertEqual(metrics["net_earnings_estimate"], Decimal("495090.00"))

        rows = {
            row["currency"]: row for row in metrics["sales_by_currency"]
        }
        self.assertEqual(rows["USD"]["order_count"], 1)
        self.assertEqual(rows["USD"]["gross"], Decimal("100.00"))
        self.assertEqual(rows["USD"]["fees"], Decimal("10.00"))
        self.assertEqual(rows["USD"]["net"], Decimal("90.00"))
        self.assertEqual(rows["USD"]["gross_display"], "USD 100.00")
        self.assertEqual(rows["TOMAN"]["order_count"], 1)
        self.assertEqual(rows["TOMAN"]["gross"], Decimal("500000.00"))
        self.assertEqual(rows["TOMAN"]["fees"], Decimal("5000.00"))
        self.assertEqual(rows["TOMAN"]["net"], Decimal("495000.00"))
        self.assertEqual(rows["TOMAN"]["gross_display"], "500,000 Toman")

        self.assertContains(response, "New in last 7 days: 1")
        self.assertContains(response, "USD 100.00")
        self.assertContains(response, "500,000 Toman")
        self.assertContains(response, "Platform fees total")
        self.assertContains(response, "Net earnings estimate")
        self.assertContains(response, "Active metrics course")
        self.assertContains(response, "Open message one")

    def test_recent_paid_orders_show_seller_and_fee_breakdown(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("dashboard:index"))
        sidebar = response.context["recent_paid_orders"]
        self.assertEqual(len(sidebar), 2)
        self.assertEqual(
            {order.pk for order in sidebar},
            {self.paid_usd.pk, self.paid_toman.pk},
        )
        self.assertContains(response, "Recent paid orders")
        self.assertContains(response, "Platform fee")
        self.assertContains(response, "Seller net")
        self.assertContains(response, "USD 10.00")
        self.assertContains(response, "USD 90.00")
        self.assertContains(response, "5,000 Toman")
        self.assertContains(response, "495,000 Toman")
        self.assertContains(response, "metrics-author")

    def test_recent_activity_lists_are_limited_to_20(self):
        for index in range(21):
            user = User.objects.create_user(
                f"limit-user-{index}", password="design-pass-123"
            )
            Post.objects.create(
                author=user,
                title=f"Limit post {index}",
                kind=Post.Kind.ARTICLE,
            )
            Order.objects.create(
                buyer=user,
                seller=self.author,
                product_title=f"Limit order {index}",
                amount=Decimal("1.00"),
                currency=Product.Currency.USD,
                platform_fee=Decimal("0.01"),
                payment_status=Order.PaymentStatus.PAID,
                paid_at=timezone.now(),
            )
            ContactMessage.objects.create(
                name=f"Limit contact {index}",
                email=f"limit{index}@example.com",
                subject=f"Limit subject {index}",
                message="Limit body",
            )

        self.client.force_login(self.staff)
        response = self.client.get(reverse("dashboard:index"))
        self.assertEqual(len(response.context["recent_users"]), 20)
        self.assertEqual(len(response.context["recent_posts"]), 20)
        self.assertEqual(len(response.context["recent_orders"]), 20)
        self.assertEqual(len(response.context["recent_contacts"]), 20)
        self.assertEqual(len(response.context["recent_paid_orders"]), 20)

        # Ordering is newest first, so the oldest fixture items drop out.
        self.assertNotIn(
            "Limit post 0",
            [post.title for post in response.context["recent_posts"]],
        )

    def test_dashboard_uses_bounded_queries_without_n_plus_one(self):
        self.client.force_login(self.staff)
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse("dashboard:index"))
        self.assertEqual(response.status_code, 200)
        # 15 aggregate/list queries plus session/auth lookups; never per-row.
        self.assertLessEqual(len(queries), 22)

    def test_staff_can_toggle_post_hidden(self):
        self.client.force_login(self.staff)
        url = reverse("dashboard:toggle_post_hidden", args=[self.published.pk])
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("dashboard:index"))
        self.published.refresh_from_db()
        self.assertTrue(self.published.is_hidden)

        response = self.client.post(
            url,
            {"next": reverse("dashboard:index")},
        )
        self.assertEqual(response.status_code, 302)
        self.published.refresh_from_db()
        self.assertFalse(self.published.is_hidden)

    def test_staff_can_toggle_product_active(self):
        self.client.force_login(self.staff)
        url = reverse(
            "dashboard:toggle_product_active",
            args=[self.active_product.pk],
        )
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.active_product.refresh_from_db()
        self.assertFalse(self.active_product.is_active)

        self.client.post(url)
        self.active_product.refresh_from_db()
        self.assertTrue(self.active_product.is_active)


class DashboardHealthTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(
            "health-staff",
            password="design-pass-123",
            is_staff=True,
        )

    def test_default_diagnostics_are_false_and_mock_only(self):
        self.client.force_login(self.staff)
        with override_settings(
            CACHE_URL="",
            SERVE_MEDIA=False,
            EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend",
            EMAIL_HOST="localhost",
            PAYMENT_GATEWAYS_ENABLED="",
        ):
            response = self.client.get(reverse("dashboard:index"))
        self.assertEqual(response.status_code, 200)
        diagnostics = response.context["diagnostics"]
        self.assertTrue(diagnostics["mock_only"])
        self.assertFalse(diagnostics["cache_configured"])
        self.assertFalse(diagnostics["smtp_configured"])
        self.assertFalse(diagnostics["serve_media"])
        self.assertIn("mock", diagnostics["gateway_summary"])
        self.assertContains(response, "Mock only")
        self.assertContains(response, "Not configured")
        self.assertContains(response, "Disabled")

    def test_configured_diagnostics_are_true_and_never_render_secrets(self):
        cache_secret = "super-secret-cache-password"
        smtp_secret = "super-secret-smtp-password"
        paypal_secret = "super-secret-paypal-token"
        self.client.force_login(self.staff)
        with override_settings(
            CACHE_URL=f"redis://:{cache_secret}@redis.example.com:6379/0",
            SERVE_MEDIA=True,
            EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
            EMAIL_HOST="smtp.example.com",
            EMAIL_HOST_USER="mailer@example.com",
            EMAIL_HOST_PASSWORD=smtp_secret,
            PAYMENT_GATEWAYS_ENABLED="paypal",
            PAYPAL_CLIENT_ID="public-client-id",
            PAYPAL_CLIENT_SECRET=paypal_secret,
        ):
            response = self.client.get(reverse("dashboard:index"))
            self.assertEqual(response.status_code, 200)
            diagnostics = response.context["diagnostics"]
            self.assertFalse(diagnostics["mock_only"])
            self.assertTrue(diagnostics["cache_configured"])
            self.assertTrue(diagnostics["smtp_configured"])
            self.assertTrue(diagnostics["serve_media"])
            self.assertIn("paypal", diagnostics["gateway_summary"])
            content = response.content.decode()
            for secret in (
                cache_secret,
                smtp_secret,
                paypal_secret,
                "redis://",
            ):
                self.assertNotIn(secret, content)

    def test_missing_gateway_settings_show_names_only(self):
        secret = "super-secret-zarinpal-callback"
        self.client.force_login(self.staff)
        with override_settings(
            PAYMENT_GATEWAYS_ENABLED="zarinpal",
            ZARINPAL_MERCHANT_ID="",
            ZARINPAL_CALLBACK_URL=secret,
        ):
            response = self.client.get(reverse("dashboard:index"))
        content = response.content.decode()
        self.assertNotIn(secret, content)
        self.assertContains(response, "ZARINPAL_MERCHANT_ID")
        self.assertFalse(response.context["diagnostics"]["mock_only"])


class ContactManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(
            "contact-staff",
            password="design-pass-123",
            is_staff=True,
        )
        cls.member = User.objects.create_user(
            "contact-member",
            password="design-pass-123",
        )
        today = timezone.now().date()

        def at_days_ago(days):
            midday = timezone.now().replace(
                hour=12, minute=0, second=0, microsecond=0
            )
            return midday - timedelta(days=days)

        cls.today = today
        cls.old_open = ContactMessage.objects.create(
            name="Old Sender",
            email="old@example.com",
            subject="Old feedback",
            message="Old message body",
        )
        cls.recent_open = ContactMessage.objects.create(
            name="Recent Sender",
            email="recent@example.com",
            subject="Recent feedback",
            message="Recent message body",
        )
        cls.handled = ContactMessage.objects.create(
            name="Resolved Sender",
            email="handled@example.com",
            subject="Resolved bug report",
            message="Resolved message body",
            is_handled=True,
        )
        ContactMessage.objects.filter(pk=cls.old_open.pk).update(
            created_at=at_days_ago(10)
        )
        ContactMessage.objects.filter(pk=cls.recent_open.pk).update(
            created_at=at_days_ago(1)
        )
        ContactMessage.objects.filter(pk=cls.handled.pk).update(
            created_at=at_days_ago(2)
        )

    def setUp(self):
        self.client.force_login(self.staff)

    def test_contact_list_shows_messages_status_and_contact_link(self):
        response = self.client.get(reverse("dashboard:contact_list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_contacts"], 3)
        for contact in (self.old_open, self.recent_open, self.handled):
            self.assertContains(response, contact.subject)
        self.assertContains(response, "Handled")
        self.assertContains(response, "Open")
        self.assertContains(response, f'href="{reverse("contact")}"')

    def test_status_filters_open_and_handled(self):
        response = self.client.get(
            reverse("dashboard:contact_list"), {"status": "open"}
        )
        self.assertEqual(response.context["total_contacts"], 2)
        self.assertContains(response, self.old_open.subject)
        self.assertContains(response, self.recent_open.subject)
        self.assertNotContains(response, self.handled.subject)

        response = self.client.get(
            reverse("dashboard:contact_list"), {"handled": "1"}
        )
        self.assertEqual(response.context["total_contacts"], 1)
        self.assertContains(response, self.handled.subject)
        self.assertNotContains(response, self.recent_open.subject)

    def test_email_and_subject_search_and_combined_q_search(self):
        response = self.client.get(
            reverse("dashboard:contact_list"), {"email": "old@example.com"}
        )
        self.assertEqual(response.context["total_contacts"], 1)
        self.assertContains(response, self.old_open.subject)
        self.assertNotContains(response, self.recent_open.subject)

        response = self.client.get(
            reverse("dashboard:contact_list"), {"subject": "bug report"}
        )
        self.assertEqual(response.context["total_contacts"], 1)
        self.assertContains(response, self.handled.subject)

        response = self.client.get(
            reverse("dashboard:contact_list"), {"q": "recent@example.com"}
        )
        self.assertEqual(response.context["total_contacts"], 1)
        self.assertContains(response, self.recent_open.subject)

        response = self.client.get(
            reverse("dashboard:contact_list"), {"q": "Old feedback"}
        )
        self.assertEqual(response.context["total_contacts"], 1)
        self.assertContains(response, self.old_open.subject)

    def test_date_range_filters_are_inclusive(self):
        date_from = (self.today - timedelta(days=2)).isoformat()
        date_to = self.today.isoformat()
        response = self.client.get(
            reverse("dashboard:contact_list"),
            {"date_from": date_from, "date_to": date_to},
        )
        self.assertEqual(response.context["total_contacts"], 2)
        self.assertContains(response, self.handled.subject)
        self.assertContains(response, self.recent_open.subject)
        self.assertNotContains(response, self.old_open.subject)

        # A narrower single-day window only matches the message from today.
        response = self.client.get(
            reverse("dashboard:contact_list"),
            {"date_from": date_to, "date_to": date_to},
        )
        self.assertEqual(response.context["total_contacts"], 0)

        # Invalid dates are ignored instead of raising a server error.
        response = self.client.get(
            reverse("dashboard:contact_list"),
            {"date_from": "not-a-date", "date_to": "also-bad"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_contacts"], 3)

    def test_contact_detail_shows_full_message_and_contact_link(self):
        long_message = "Full message line one\nFull message line two " + (
            "detail " * 20
        )
        ContactMessage.objects.filter(pk=self.recent_open.pk).update(
            message=long_message
        )
        response = self.client.get(
            reverse("dashboard:contact_detail", args=[self.recent_open.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.recent_open.subject)
        self.assertContains(response, self.recent_open.name)
        self.assertContains(response, self.recent_open.email)
        self.assertContains(response, "Full message line one")
        self.assertContains(response, "Full message line two")
        self.assertContains(response, f'href="{reverse("contact")}"')

    def test_toggle_contact_handled_flips_state_and_redirects(self):
        url = reverse(
            "dashboard:toggle_contact_handled", args=[self.recent_open.pk]
        )
        detail_url = reverse(
            "dashboard:contact_detail", args=[self.recent_open.pk]
        )
        response = self.client.post(url)
        self.assertRedirects(
            response, detail_url, fetch_redirect_response=False
        )
        self.recent_open.refresh_from_db()
        self.assertTrue(self.recent_open.is_handled)

        self.client.post(url)
        self.recent_open.refresh_from_db()
        self.assertFalse(self.recent_open.is_handled)

    def test_toggle_contact_handled_honours_safe_next_only(self):
        url = reverse(
            "dashboard:toggle_contact_handled", args=[self.recent_open.pk]
        )
        next_url = reverse("dashboard:contact_list") + "?status=open"
        response = self.client.post(url, {"next": next_url})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], next_url)

        response = self.client.post(
            url, {"next": "https://evil.example/phish"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            response["Location"].startswith(
                reverse("dashboard:contact_list")
            )
        )

    def test_contact_toggle_requires_post_and_staff(self):
        url = reverse(
            "dashboard:toggle_contact_handled", args=[self.recent_open.pk]
        )
        self.assertEqual(self.client.get(url).status_code, 405)

        self.client.force_login(self.member)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.recent_open.refresh_from_db()
        self.assertFalse(self.recent_open.is_handled)


class PostModerationVisibilityTests(MediaTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(
            "hidden-owner", password="design-pass-123"
        )
        cls.other = User.objects.create_user(
            "hidden-other", password="design-pass-123"
        )
        cls.staff = User.objects.create_user(
            "hidden-staff",
            password="design-pass-123",
            is_staff=True,
        )
        cls.follower = User.objects.create_user(
            "hidden-follower", password="design-pass-123"
        )
        Follow.objects.create(follower=cls.follower, following=cls.owner)

        cls.hidden_article = Post.objects.create(
            author=cls.owner,
            kind=Post.Kind.ARTICLE,
            title="Hidden Secret Article",
            body="secret-search-term body",
            is_hidden=True,
        )
        PostImage.objects.create(
            post=cls.hidden_article, image=make_image("hidden-article.png"), order=0
        )
        cls.hidden_visual = Post.objects.create(
            author=cls.owner,
            kind=Post.Kind.SKETCH,
            title="Hidden Secret Sketch",
            is_hidden=True,
        )
        PostImage.objects.create(
            post=cls.hidden_visual, image=make_image("hidden-sketch.png"), order=0
        )
        cls.visible_article = Post.objects.create(
            author=cls.owner,
            kind=Post.Kind.ARTICLE,
            title="Visible Public Article",
            body="visible public body",
        )
        cls.visible_visual = Post.objects.create(
            author=cls.owner,
            kind=Post.Kind.RENDER_3D,
            title="Visible Public Coupe",
        )
        PostImage.objects.create(
            post=cls.visible_visual, image=make_image("visible-coupe.png"), order=0
        )

        cls.visible_product = Product.objects.create(
            seller=cls.owner,
            post=cls.visible_article,
            kind=Product.Kind.ARTICLE,
            price=Decimal("15.00"),
        )
        cls.hidden_product = Product.objects.create(
            seller=cls.owner,
            post=cls.hidden_article,
            kind=Product.Kind.ARTICLE,
            price=Decimal("25.00"),
        )

    def test_hidden_posts_excluded_from_public_gallery_listings_and_search(self):
        for url in (
            reverse("gallery"),
            reverse("gallery") + "?q=secret-search-term",
            reverse("article_list"),
            reverse("article_list") + "?q=secret-search-term",
            reverse("gallery_3d"),
            reverse("home"),
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
            self.assertNotContains(response, self.hidden_article.title, msg_prefix=url)
            self.assertNotContains(response, self.hidden_visual.title, msg_prefix=url)
            self.assertNotContains(
                response,
                reverse("post_detail", args=[self.hidden_article.pk]),
                msg_prefix=url,
            )
            self.assertNotContains(
                response,
                reverse("post_detail", args=[self.hidden_visual.pk]),
                msg_prefix=url,
            )

        # Searching by the hidden post's exact title returns no results.
        for url in (
            reverse("gallery") + "?q=Hidden+Secret+Article",
            reverse("article_list") + "?q=Hidden+Secret+Article",
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
            self.assertContains(response, "0 results", msg_prefix=url)
            self.assertNotContains(
                response,
                reverse("post_detail", args=[self.hidden_article.pk]),
                msg_prefix=url,
            )

        gallery = self.client.get(reverse("gallery"))
        self.assertContains(gallery, self.visible_article.title)
        self.assertContains(gallery, self.visible_visual.title)
        home = self.client.get(reverse("home"))
        self.assertContains(home, self.visible_article.title)
        self.assertContains(home, self.visible_visual.title)
        gallery_3d = self.client.get(reverse("gallery_3d"))
        self.assertContains(gallery_3d, self.visible_visual.title)

    def test_hidden_posts_excluded_from_following_feeds(self):
        self.client.force_login(self.follower)
        for url in (
            reverse("gallery") + "?feed=following",
            reverse("article_list") + "?feed=following",
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
            self.assertContains(response, self.visible_article.title)
            self.assertNotContains(response, self.hidden_article.title, msg_prefix=url)
            self.assertNotContains(response, self.hidden_visual.title, msg_prefix=url)

    def test_hidden_posts_excluded_from_other_profile_tabs(self):
        self.client.force_login(self.other)
        for url in (
            reverse("profile", args=[self.owner.username]),
            reverse("profile_articles", args=[self.owner.username]),
            reverse("profile_projects", args=[self.owner.username]),
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
            self.assertNotContains(response, self.hidden_article.title, msg_prefix=url)
            self.assertNotContains(response, self.hidden_visual.title, msg_prefix=url)

        articles = self.client.get(
            reverse("profile_articles", args=[self.owner.username])
        )
        self.assertContains(articles, self.visible_article.title)

    def test_hidden_post_detail_is_404_for_non_owners(self):
        detail_url = reverse(
            "post_detail", args=[self.hidden_article.pk]
        )
        self.assertEqual(self.client.get(detail_url).status_code, 404)

        for user in (self.other, self.staff):
            self.client.force_login(user)
            self.assertEqual(
                self.client.get(detail_url).status_code,
                404,
                user.username,
            )
        self.client.force_login(self.other)
        self.assertEqual(
            self.client.get(
                reverse("post_cover", args=[self.hidden_article.pk])
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse("post_download", args=[self.hidden_article.pk])
            ).status_code,
            404,
        )

    def test_owner_sees_hidden_post_with_moderator_badge(self):
        self.client.force_login(self.owner)
        detail = self.client.get(
            reverse("post_detail", args=[self.hidden_article.pk])
        )
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "Hidden by moderator")
        self.assertContains(detail, self.hidden_article.title)

        profile_articles = self.client.get(
            reverse("profile_articles", args=[self.owner.username])
        )
        self.assertEqual(profile_articles.status_code, 200)
        self.assertContains(profile_articles, self.hidden_article.title)
        self.assertContains(profile_articles, "Hidden by moderator")

        gallery = self.client.get(reverse("gallery"))
        self.assertContains(gallery, self.hidden_article.title)
        self.assertContains(gallery, "Hidden by moderator")

    def test_owner_cannot_edit_or_toggle_away_hidden_moderation(self):
        self.assertNotIn("is_hidden", PostForm().fields)
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("dashboard:toggle_post_hidden", args=[self.hidden_article.pk])
        )
        self.assertEqual(response.status_code, 403)
        self.hidden_article.refresh_from_db()
        self.assertTrue(self.hidden_article.is_hidden)

    def test_hidden_post_cover_and_media_are_private_to_owner(self):
        cover_url = reverse("post_cover", args=[self.hidden_article.pk])
        self.assertEqual(self.hidden_article.cover_url, cover_url)
        self.assertEqual(self.client.get(cover_url).status_code, 404)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(cover_url).status_code, 404)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(cover_url).status_code, 200)

        image = self.hidden_article.images.first()
        with override_settings(SERVE_MEDIA=True):
            self.client.force_login(self.other)
            self.assertEqual(self.client.get(image.image.url).status_code, 404)
            self.client.force_login(self.owner)
            media_response = self.client.get(image.image.url)
            self.assertEqual(media_response.status_code, 200)
            self.assertEqual(
                media_response["Cache-Control"], "private, no-store"
            )

    def test_hidden_post_and_listing_excluded_from_marketplace(self):
        marketplace_url = reverse("marketplace:list")
        response = self.client.get(marketplace_url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.hidden_product.display_title)
        self.assertContains(response, self.visible_product.display_title)

        hidden_product_url = self.hidden_product.get_absolute_url()
        self.assertEqual(self.client.get(hidden_product_url).status_code, 404)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(hidden_product_url).status_code, 404)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(hidden_product_url).status_code, 404)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(hidden_product_url).status_code, 200)

    def test_project_cover_skips_hidden_items(self):
        project = Project.objects.create(
            owner=self.owner,
            title="Project with hidden first item",
            visibility=Project.Visibility.PUBLIC,
        )
        visible_item = Post.objects.create(
            author=self.owner,
            project=project,
            order_in_project=1,
            kind=Post.Kind.SKETCH,
            title="Visible project item",
        )
        PostImage.objects.create(
            post=visible_item, image=make_image("visible-project.png"), order=0
        )
        hidden_item = Post.objects.create(
            author=self.owner,
            project=project,
            order_in_project=0,
            kind=Post.Kind.SKETCH,
            title="Hidden project item",
            is_hidden=True,
        )
        PostImage.objects.create(
            post=hidden_item, image=make_image("hidden-project.png"), order=0
        )
        self.assertEqual(project.cover_url, visible_item.cover_url)

        project_page = self.client.get(project.get_absolute_url())
        self.assertEqual(project_page.status_code, 200)
        self.assertContains(project_page, visible_item.title)
        self.assertNotContains(project_page, hidden_item.title)
