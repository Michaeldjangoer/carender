from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from cdsm.caching import MARKETPLACE_CACHE, versioned_cache_key
from posts.models import Post
from posts.tests import MediaTestCase
from projects.models import Project

from .models import Order, Product, ProductVideo
from .payments import (
    GATEWAY_REGISTRY,
    CryptoAdapter,
    GatewayNotConfigured,
    GatewayNotImplemented,
    IDPayAdapter,
    MockPaymentAdapter,
    NextPayAdapter,
    PayPalAdapter,
    PayPingAdapter,
    PaymentAdapter,
    PaymentResult,
    ZarinPalAdapter,
    get_active_adapters,
    get_active_gateways_for_order,
    get_payment_adapter,
    registry_summary,
)
from .services import (
    PaymentFailed,
    calculate_platform_fee,
    create_order,
    get_commission_rate,
    get_direct_bank_details,
    mark_order_paid,
)
from .tasks import (
    cancel_stale_pending_orders,
    send_purchase_receipt,
)


def make_file_post(author, title="Sellable 3D file", name="car.blend"):
    post = Post.objects.create(author=author, kind=Post.Kind.FILE, title=title)
    post.project_file = SimpleUploadedFile(name, b"3D-DATA")
    post.save()
    post.refresh_from_db()
    return post


def make_article_post(author, title="Sellable article", body="SECRET ARTICLE BODY"):
    return Post.objects.create(
        author=author,
        kind=Post.Kind.ARTICLE,
        title=title,
        body=body,
    )


def make_product(seller, post=None, price="25.00", **kwargs):
    return Product.objects.create(
        seller=seller,
        post=post,
        kind=kwargs.pop(
            "kind",
            Product.Kind.FILE if post and post.kind == Post.Kind.FILE else Product.Kind.ARTICLE,
        ),
        price=Decimal(price),
        **kwargs,
    )


def make_course(seller, price="40.00", title="Car design course"):
    product = Product.objects.create(
        seller=seller,
        kind=Product.Kind.COURSE,
        title=title,
        description="Learn the full car design workflow.",
        price=Decimal(price),
    )
    ProductVideo.objects.create(
        product=product,
        title="Lesson one",
        url="https://example.com/lesson-1",
        order=0,
    )
    ProductVideo.objects.create(
        product=product,
        title="Lesson two",
        url="https://example.com/lesson-2",
        order=1,
    )
    return product


class MarketplaceProductTests(MediaTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user("owner", password="design-pass-123")
        cls.other = User.objects.create_user("other", password="design-pass-123")
        cls.file_post = make_file_post(cls.owner)
        cls.article_post = make_article_post(cls.owner)

    def test_owner_can_list_file_post_for_sale(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("marketplace:sell_post", args=[self.file_post.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sell this post")
        self.assertContains(response, "platform keeps")

        response = self.client.post(
            reverse("marketplace:sell_post", args=[self.file_post.pk]),
            {"price": "35.00", "currency": "USD", "is_active": "on"},
        )
        product = Product.objects.get(post=self.file_post)
        self.assertRedirects(
            response, reverse("marketplace:product_detail", args=[product.pk])
        )
        self.assertEqual(product.seller, self.owner)
        self.assertEqual(product.kind, Product.Kind.FILE)
        self.assertEqual(product.price, Decimal("35.00"))
        self.assertEqual(product.currency, "USD")

    def test_owner_can_list_article_post_for_sale(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("marketplace:sell_post", args=[self.article_post.pk]),
            {"price": "12.50", "currency": "USD", "is_active": "on"},
        )
        product = Product.objects.get(post=self.article_post)
        self.assertRedirects(
            response, reverse("marketplace:product_detail", args=[product.pk])
        )
        self.assertEqual(product.kind, Product.Kind.ARTICLE)

    def test_non_owner_cannot_list_post(self):
        self.client.force_login(self.other)
        response = self.client.get(reverse("marketplace:sell_post", args=[self.file_post.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Product.objects.count(), 0)

    def test_visual_post_cannot_be_listed(self):
        visual = Post.objects.create(
            author=self.owner,
            kind=Post.Kind.RENDER_3D,
            title="Only a render",
        )
        self.client.force_login(self.owner)
        response = self.client.get(reverse("marketplace:sell_post", args=[visual.pk]))
        self.assertRedirects(response, reverse("post_detail", args=[visual.pk]))
        self.assertEqual(Product.objects.count(), 0)

    def test_private_project_post_cannot_be_listed(self):
        project = Project.objects.create(
            owner=self.owner,
            title="Private work",
            visibility=Project.Visibility.PRIVATE,
        )
        post = make_file_post(self.owner, title="Private file")
        post.project = project
        post.save(update_fields=["project"])
        self.client.force_login(self.owner)
        response = self.client.get(reverse("marketplace:sell_post", args=[post.pk]))
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        self.assertEqual(Product.objects.count(), 0)

    def test_draft_post_cannot_be_listed(self):
        post = make_file_post(self.owner, title="Draft file")
        post.is_draft = True
        post.save(update_fields=["is_draft"])
        self.client.force_login(self.owner)
        response = self.client.get(reverse("marketplace:sell_post", args=[post.pk]))
        self.assertRedirects(response, reverse("post_detail", args=[post.pk]))
        self.assertEqual(Product.objects.count(), 0)

        from marketplace.access import can_list_post_for_sale

        self.assertFalse(can_list_post_for_sale(post))

    def test_product_backed_by_draft_is_hidden_from_public_marketplace(self):
        post = make_article_post(self.owner, title="Draft article")
        product = make_product(self.owner, post=post, price="15.00")
        post.is_draft = True
        post.save(update_fields=["is_draft"])

        listing = self.client.get(reverse("marketplace:list"))
        self.assertNotContains(listing, "Draft article")

        detail_url = reverse("marketplace:product_detail", args=[product.pk])
        self.assertEqual(self.client.get(detail_url).status_code, 404)

        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(detail_url).status_code, 200)

        self.client.force_login(self.other)
        self.assertEqual(self.client.get(detail_url).status_code, 404)
        buy = self.client.post(reverse("marketplace:buy", args=[product.pk]))
        self.assertEqual(buy.status_code, 404)
        self.assertEqual(Order.objects.count(), 0)

        from marketplace.services import ProductNotAvailable, create_order

        with self.assertRaises(ProductNotAvailable):
            create_order(self.other, product)

    def test_course_create_saves_lessons(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("marketplace:course_create"),
            {
                "title": "Car design course",
                "description": "A practical course.",
                "price": "40.00",
                "currency": "USD",
                "video_urls": "https://example.com/one\nhttps://example.com/two",
                "is_active": "on",
            },
        )
        product = Product.objects.get(kind=Product.Kind.COURSE)
        self.assertRedirects(
            response, reverse("marketplace:product_detail", args=[product.pk])
        )
        self.assertEqual(product.seller, self.owner)
        self.assertEqual(
            list(product.videos.values_list("url", flat=True)),
            ["https://example.com/one", "https://example.com/two"],
        )

    def test_course_form_rejects_empty_and_invalid_links(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("marketplace:course_create"),
            {
                "title": "Course",
                "description": "Description",
                "price": "40.00",
                "currency": "USD",
                "video_urls": "",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Add at least one video link.")
        self.assertEqual(Product.objects.count(), 0)

        response = self.client.post(
            reverse("marketplace:course_create"),
            {
                "title": "Course",
                "description": "Description",
                "price": "40.00",
                "currency": "USD",
                "video_urls": "javascript:alert(1)",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "enter a valid URL")
        self.assertEqual(Product.objects.count(), 0)

    def test_course_form_requires_title_and_description(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("marketplace:course_create"),
            {
                "title": "",
                "description": "",
                "price": "40.00",
                "currency": "USD",
                "video_urls": "https://example.com/one",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This field is required.")
        self.assertEqual(Product.objects.count(), 0)


class PurchaseFlowTests(MediaTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.seller = User.objects.create_user("seller", password="design-pass-123")
        cls.buyer = User.objects.create_user("buyer", password="design-pass-123")
        cls.post = make_file_post(cls.seller)
        cls.product = make_product(cls.seller, post=cls.post, price="100.00")

    def test_anonymous_product_detail_offers_login(self):
        response = self.client.get(
            reverse("marketplace:product_detail", args=[self.product.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Log in to buy")
        self.assertContains(response, "USD 100.00")
        self.assertNotContains(response, "Download Project File")

    def test_buy_creates_pending_order_with_fee_snapshot(self):
        self.client.force_login(self.buyer)
        response = self.client.post(
            reverse("marketplace:buy", args=[self.product.pk])
        )
        order = Order.objects.get()
        self.assertRedirects(response, reverse("marketplace:checkout", args=[order.pk]))
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)
        self.assertEqual(order.amount, Decimal("100.00"))
        self.assertEqual(order.currency, "USD")
        self.assertEqual(order.platform_fee, Decimal("1.00"))
        self.assertEqual(order.commission_rate, Decimal("0.0100"))
        self.assertEqual(order.seller, self.seller)
        self.assertEqual(order.buyer, self.buyer)
        self.assertEqual(order.payment_reference, "")
        self.assertEqual(order.seller_earnings, Decimal("99.00"))

        checkout = self.client.get(reverse("marketplace:checkout", args=[order.pk]))
        self.assertContains(checkout, "mock payment")
        self.assertContains(checkout, "USD 100.00")

    def test_pay_marks_order_paid_and_unlocks_content(self):
        self.client.force_login(self.buyer)
        self.client.post(reverse("marketplace:buy", args=[self.product.pk]))
        order = Order.objects.get()

        response = self.client.post(reverse("marketplace:pay", args=[order.pk]))
        self.assertRedirects(
            response,
            reverse("marketplace:product_detail", args=[self.product.pk])
            + "#purchased-content",
        )
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
        self.assertTrue(order.payment_reference.startswith("mock-"))
        self.assertEqual(order.payment_provider, "mock")
        self.assertIsNotNone(order.paid_at)

        detail = self.client.get(
            reverse("marketplace:product_detail", args=[self.product.pk])
        )
        self.assertContains(detail, "Download Project File")
        self.assertContains(detail, "You own this item")

        post_detail = self.client.get(reverse("post_detail", args=[self.post.pk]))
        self.assertContains(post_detail, "Download Project File")
        self.assertContains(post_detail, "Purchased")

    def test_duplicate_purchase_does_not_create_second_order(self):
        self.client.force_login(self.buyer)
        self.client.post(reverse("marketplace:buy", args=[self.product.pk]))
        order = Order.objects.get()
        self.client.post(reverse("marketplace:pay", args=[order.pk]))

        response = self.client.post(
            reverse("marketplace:buy", args=[self.product.pk]), follow=True
        )
        self.assertEqual(Order.objects.count(), 1)
        self.assertContains(response, "You already own this item.")

    def test_seller_cannot_buy_own_product(self):
        self.client.force_login(self.seller)
        response = self.client.post(
            reverse("marketplace:buy", args=[self.product.pk]), follow=True
        )
        self.assertEqual(Order.objects.count(), 0)
        self.assertContains(response, "You cannot buy your own listing.")

    def test_cancelled_order_does_not_grant_access(self):
        self.client.force_login(self.buyer)
        self.client.post(reverse("marketplace:buy", args=[self.product.pk]))
        order = Order.objects.get()
        self.client.post(reverse("marketplace:cancel", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.CANCELLED)

        detail = self.client.get(
            reverse("marketplace:product_detail", args=[self.product.pk])
        )
        self.assertNotContains(detail, "Download Project File")
        self.assertContains(detail, "Buy for USD 100.00")

    @override_settings(MARKETPLACE_COMMISSION_RATE="0.05")
    def test_commission_snapshot_survives_setting_change(self):
        order, created = create_order(self.buyer, self.product)
        self.assertTrue(created)
        self.assertEqual(order.platform_fee, Decimal("5.00"))
        self.assertEqual(order.commission_rate, Decimal("0.0500"))

        with override_settings(MARKETPLACE_COMMISSION_RATE="0.10"):
            paid = mark_order_paid(order)
            paid.refresh_from_db()
            self.assertEqual(paid.platform_fee, Decimal("5.00"))
            self.assertEqual(paid.commission_rate, Decimal("0.0500"))

            second_order, created = create_order(self.buyer, self.product)
            self.assertFalse(created)
            self.assertEqual(second_order.pk, paid.pk)

    def test_failed_adapter_keeps_order_pending(self):
        order, _ = create_order(self.buyer, self.product)

        class FailingAdapter(PaymentAdapter):
            name = "failing"

            def charge(self, order):
                return PaymentResult(False, message="Declined by test gateway.")

        with self.assertRaises(PaymentFailed):
            mark_order_paid(order, adapter=FailingAdapter())
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)

    def test_commission_helpers_handle_defaults_and_rounding(self):
        self.assertEqual(get_commission_rate(), Decimal("0.0100"))
        self.assertEqual(
            calculate_platform_fee(Decimal("19.99"), Decimal("0.01")),
            Decimal("0.20"),
        )
        with override_settings(MARKETPLACE_COMMISSION_RATE="not-a-number"):
            self.assertEqual(get_commission_rate(), Decimal("0.0100"))


class AccessControlTests(MediaTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.seller = User.objects.create_user("seller", password="design-pass-123")
        cls.buyer = User.objects.create_user("buyer", password="design-pass-123")
        cls.article = make_article_post(cls.seller)
        cls.article_product = make_product(
            cls.seller,
            post=cls.article,
            kind=Product.Kind.ARTICLE,
            price="15.00",
        )
        cls.file_post = make_file_post(cls.seller, title="GLB file", name="car.glb")
        cls.file_product = make_product(
            cls.seller,
            post=cls.file_post,
            kind=Product.Kind.FILE,
            price="20.00",
        )
        cls.course = make_course(cls.seller)

    def _purchase(self, product):
        order, _ = create_order(self.buyer, product)
        return mark_order_paid(order)

    def test_article_body_is_hidden_until_purchase(self):
        post_response = self.client.get(reverse("post_detail", args=[self.article.pk]))
        self.assertNotContains(post_response, "SECRET ARTICLE BODY")
        self.assertContains(post_response, "For sale")
        self.assertContains(post_response, "Log in to buy")

        product_response = self.client.get(
            reverse("marketplace:product_detail", args=[self.article_product.pk])
        )
        self.assertNotContains(product_response, "SECRET ARTICLE BODY")
        self.assertContains(product_response, "Full content unlocks after purchase")

        self._purchase(self.article_product)
        self.client.force_login(self.buyer)
        post_response = self.client.get(reverse("post_detail", args=[self.article.pk]))
        self.assertContains(post_response, "SECRET ARTICLE BODY")
        product_response = self.client.get(
            reverse("marketplace:product_detail", args=[self.article_product.pk])
        )
        self.assertContains(product_response, "SECRET ARTICLE BODY")

    def test_file_download_and_model_require_purchase(self):
        download_url = reverse("post_download", args=[self.file_post.pk])
        model_url = reverse("post_model", args=[self.file_post.pk])
        self.assertEqual(self.client.get(download_url).status_code, 403)
        self.assertEqual(self.client.get(model_url).status_code, 403)

        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(download_url).status_code, 403)
        self.assertEqual(self.client.get(model_url).status_code, 403)

        self._purchase(self.file_product)
        self.assertEqual(self.client.get(download_url).status_code, 200)
        self.assertEqual(self.client.get(model_url).status_code, 200)

    def test_owner_keeps_access_without_purchase(self):
        self.client.force_login(self.seller)
        self.assertEqual(
            self.client.get(reverse("post_download", args=[self.file_post.pk])).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse("post_model", args=[self.file_post.pk])).status_code,
            200,
        )
        detail = self.client.get(reverse("post_detail", args=[self.article.pk]))
        self.assertContains(detail, "SECRET ARTICLE BODY")
        self.assertContains(detail, "Manage sale")

    def test_course_lessons_are_hidden_until_purchase(self):
        response = self.client.get(
            reverse("marketplace:product_detail", args=[self.course.pk])
        )
        self.assertNotContains(response, "https://example.com/lesson-1")
        self.assertContains(response, "Full content unlocks after purchase")
        self.assertContains(response, "2 lessons")

        self._purchase(self.course)
        self.client.force_login(self.buyer)
        response = self.client.get(
            reverse("marketplace:product_detail", args=[self.course.pk])
        )
        self.assertContains(response, "https://example.com/lesson-1")
        self.assertContains(response, "https://example.com/lesson-2")

    def test_inactive_listing_hidden_from_public_but_buyer_keeps_access(self):
        self._purchase(self.file_product)
        self.file_product.is_active = False
        self.file_product.save(update_fields=["is_active"])

        self.client.logout()
        self.assertEqual(
            self.client.get(
                reverse("marketplace:product_detail", args=[self.file_product.pk])
            ).status_code,
            404,
        )

        self.client.force_login(self.buyer)
        response = self.client.get(
            reverse("marketplace:product_detail", args=[self.file_product.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Download Project File")


class SellerDashboardTests(MediaTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.seller = User.objects.create_user("seller", password="design-pass-123")
        cls.other = User.objects.create_user("other", password="design-pass-123")
        cls.buyer = User.objects.create_user("buyer", password="design-pass-123")
        cls.post = make_file_post(cls.seller, title="Seller file")
        cls.product = make_product(cls.seller, post=cls.post, price="100.00")
        cls.course = make_course(cls.seller, price="40.00")
        cls.other_product = make_product(
            cls.other,
            post=make_file_post(cls.other, title="Other file"),
            price="10.00",
        )
        order, _ = create_order(cls.buyer, cls.product)
        mark_order_paid(order)

    def test_dashboard_requires_login(self):
        response = self.client.get(reverse("marketplace:seller_dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_dashboard_lists_only_own_listings_and_stats(self):
        self.client.force_login(self.seller)
        response = self.client.get(reverse("marketplace:seller_dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Seller file")
        self.assertContains(response, "Car design course")
        self.assertNotContains(response, "Other file")
        self.assertContains(response, "100.00")
        self.assertContains(response, "1.00")
        self.assertContains(response, "99.00")
        self.assertContains(response, "1</strong> sale")

    def test_owner_can_update_listing(self):
        self.client.force_login(self.seller)
        response = self.client.get(reverse("marketplace:manage_product", args=[self.product.pk]))
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse("marketplace:manage_product", args=[self.product.pk]),
            {"price": "50.00", "currency": "USD", "is_active": "on"},
        )
        self.assertRedirects(
            response, reverse("marketplace:product_detail", args=[self.product.pk])
        )
        self.product.refresh_from_db()
        self.assertEqual(self.product.price, Decimal("50.00"))

    def test_non_owner_cannot_manage_listing(self):
        self.client.force_login(self.other)
        response = self.client.get(
            reverse("marketplace:manage_product", args=[self.product.pk])
        )
        self.assertEqual(response.status_code, 403)

    def test_owner_can_replace_course_lessons(self):
        self.client.force_login(self.seller)
        response = self.client.post(
            reverse("marketplace:manage_product", args=[self.course.pk]),
            {
                "title": "Updated course",
                "description": "Updated description",
                "price": "45.00",
                "currency": "USD",
                "video_urls": "https://example.com/new-lesson",
                "is_active": "on",
            },
        )
        self.assertRedirects(
            response, reverse("marketplace:product_detail", args=[self.course.pk])
        )
        self.course.refresh_from_db()
        self.assertEqual(self.course.title, "Updated course")
        self.assertEqual(self.course.price, Decimal("45.00"))
        self.assertEqual(
            list(self.course.videos.values_list("url", flat=True)),
            ["https://example.com/new-lesson"],
        )


class MarketplacePageTests(MediaTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.seller = User.objects.create_user("seller", password="design-pass-123")
        cls.product = make_product(
            cls.seller,
            post=make_article_post(cls.seller, title="Listed article"),
            kind=Product.Kind.ARTICLE,
            price="9.00",
        )

    def test_marketplace_list_shows_active_products_and_navigation(self):
        response = self.client.get(reverse("marketplace:list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Marketplace")
        self.assertContains(response, "Listed article")
        self.assertContains(response, "USD 9.00")
        self.assertContains(response, reverse("marketplace:list"))

    def test_product_detail_404_for_missing_product(self):
        response = self.client.get(
            reverse(
                "marketplace:product_detail",
                args=["00000000-0000-0000-0000-000000000000"],
            )
        )
        self.assertEqual(response.status_code, 404)

class MarketplaceCachingTests(MediaTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.seller = User.objects.create_user("cache-seller", password="design-pass-123")
        cls.course = Product.objects.create(
            seller=cls.seller,
            kind=Product.Kind.COURSE,
            title="Cached course",
            description="Cached marketplace card.",
            price=Decimal("20.00"),
        )

    def test_marketplace_list_cache_hit_and_new_product_invalidation(self):
        with CaptureQueriesContext(connection) as first_queries:
            first = self.client.get(reverse("marketplace:list"))
        self.assertEqual(first.status_code, 200)
        self.assertContains(first, "Cached course")

        key = versioned_cache_key(MARKETPLACE_CACHE, "")
        payload = cache.get(key)
        self.assertIsNotNone(payload)
        self.assertEqual(payload["total"], 1)
        self.assertEqual(payload["ids"], [self.course.pk])

        with CaptureQueriesContext(connection) as second_queries:
            second = self.client.get(reverse("marketplace:list"))
        self.assertEqual(second.status_code, 200)
        self.assertContains(second, "Cached course")
        self.assertLess(len(second_queries), len(first_queries))

        Product.objects.create(
            seller=self.seller,
            kind=Product.Kind.COURSE,
            title="Fresh marketplace course",
            description="New listing.",
            price=Decimal("30.00"),
        )
        response = self.client.get(reverse("marketplace:list"))
        self.assertContains(response, "Fresh marketplace course")

    def test_deactivating_listing_invalidates_cached_marketplace(self):
        self.client.get(reverse("marketplace:list"))
        self.course.is_active = False
        self.course.save(update_fields=["is_active"])
        response = self.client.get(reverse("marketplace:list"))
        self.assertNotContains(response, "Cached course")


class MarketplaceTaskTests(MediaTestCase):
    def test_cancel_stale_pending_orders_only_cancels_old_pending(self):
        seller = User.objects.create_user("task-seller", password="design-pass-123")
        stale_buyer = User.objects.create_user("stale-buyer", password="design-pass-123")
        fresh_buyer = User.objects.create_user("fresh-buyer", password="design-pass-123")
        paid_buyer = User.objects.create_user("paid-buyer", password="design-pass-123")
        product = Product.objects.create(
            seller=seller,
            kind=Product.Kind.COURSE,
            title="Task course",
            description="Task test course.",
            price=Decimal("12.00"),
        )
        stale_order, _ = create_order(stale_buyer, product)
        fresh_order, _ = create_order(fresh_buyer, product)
        paid_order, _ = create_order(paid_buyer, product)
        paid_order = mark_order_paid(paid_order)

        old_time = timezone.now() - timedelta(hours=100)
        Order.objects.filter(pk__in=[stale_order.pk, paid_order.pk]).update(
            created_at=old_time
        )

        cancelled = cancel_stale_pending_orders.apply(args=[72]).get()
        self.assertEqual(cancelled, 1)

        stale_order.refresh_from_db()
        fresh_order.refresh_from_db()
        paid_order.refresh_from_db()
        self.assertEqual(stale_order.payment_status, Order.PaymentStatus.CANCELLED)
        self.assertEqual(fresh_order.payment_status, Order.PaymentStatus.PENDING)
        self.assertEqual(paid_order.payment_status, Order.PaymentStatus.PAID)

        self.assertEqual(cancel_stale_pending_orders.apply(args=[72]).get(), 0)
        self.assertEqual(cancel_stale_pending_orders.apply(args=[0]).get(), 0)
        self.assertEqual(cancel_stale_pending_orders.apply(args=[-12]).get(), 0)
        fresh_order.refresh_from_db()
        self.assertEqual(fresh_order.payment_status, Order.PaymentStatus.PENDING)

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
    )
    def test_send_purchase_receipt_emails_buyer(self):
        seller = User.objects.create_user("receipt-seller", password="design-pass-123")
        buyer = User.objects.create_user(
            "receipt-buyer",
            password="design-pass-123",
            email="buyer@example.com",
        )
        product = Product.objects.create(
            seller=seller,
            kind=Product.Kind.COURSE,
            title="Receipt course",
            description="Receipt test.",
            price=Decimal("18.00"),
        )
        order, _ = create_order(buyer, product)
        order = mark_order_paid(order)

        sent = send_purchase_receipt.apply(args=[order.pk]).get()
        self.assertTrue(sent)
        self.assertEqual(len(mail.outbox), 1)
        receipt = mail.outbox[0]
        self.assertEqual(receipt.to, ["buyer@example.com"])
        self.assertIn("Receipt course", receipt.subject)
        self.assertIn("Receipt course", receipt.body)
        self.assertIn(order.payment_reference, receipt.body)

        self.assertFalse(send_purchase_receipt.apply(args=[order.pk]).get())
        self.assertEqual(len(mail.outbox), 1)
        order.refresh_from_db()
        self.assertIsNotNone(order.receipt_sent_at)

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
    )
    def test_send_purchase_receipt_skips_missing_email_and_unpaid_order(self):
        seller = User.objects.create_user("quiet-seller", password="design-pass-123")
        buyer = User.objects.create_user("quiet-buyer", password="design-pass-123")
        product = Product.objects.create(
            seller=seller,
            kind=Product.Kind.COURSE,
            title="Quiet course",
            description="No email test.",
            price=Decimal("11.00"),
        )
        order, _ = create_order(buyer, product)
        self.assertFalse(send_purchase_receipt.apply(args=[order.pk]).get())
        order = mark_order_paid(order)
        self.assertFalse(send_purchase_receipt.apply(args=[order.pk]).get())
        self.assertEqual(len(mail.outbox), 0)


class PaymentGatewayTests(MediaTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.seller = User.objects.create_user(
            "gateway-seller", password="design-pass-123"
        )
        cls.buyer = User.objects.create_user(
            "gateway-buyer", password="design-pass-123"
        )
        cls.usd_post = make_file_post(cls.seller, title="USD asset", name="usd.blend")
        cls.usd_product = make_product(
            cls.seller, post=cls.usd_post, price="50.00"
        )
        cls.toman_post = make_file_post(
            cls.seller, title="Toman asset", name="toman.blend"
        )
        cls.toman_product = make_product(
            cls.seller,
            post=cls.toman_post,
            price="500000",
            currency=Product.Currency.TOMAN,
        )

    def test_registry_defaults_to_mock_only_when_no_gateways_enabled(self):
        with override_settings(PAYMENT_GATEWAYS_ENABLED=""):
            adapters = get_active_adapters(currency="USD")
            self.assertEqual([adapter.name for adapter in adapters], ["mock"])
            self.assertIsInstance(adapters[0], MockPaymentAdapter)
            self.assertIsInstance(
                get_payment_adapter(currency="USD"), MockPaymentAdapter
            )
            self.assertIn("mock", registry_summary())

    def test_enabled_gateway_missing_keys_raises_and_is_shown(self):
        order, _ = create_order(self.buyer, self.usd_product)
        with override_settings(
            PAYMENT_GATEWAYS_ENABLED="paypal",
            PAYPAL_CLIENT_ID="",
            PAYPAL_CLIENT_SECRET="",
            DEBUG=False,
        ):
            with self.assertLogs(
                "marketplace.payments.base", level="ERROR"
            ) as captured:
                with self.assertRaises(GatewayNotConfigured):
                    get_active_adapters(currency="USD")
            self.assertTrue(
                any("paypal" in entry.lower() for entry in captured.output)
            )
            summary = registry_summary()
            self.assertIn("paypal", summary)
            self.assertIn("missing settings", summary)
            self.assertIn("PAYPAL_CLIENT_ID", summary)
            self.assertNotIn("PAYPAL_CLIENT_SECRET=", summary)

            self.client.force_login(self.buyer)
            checkout = self.client.get(
                reverse("marketplace:checkout", args=[order.pk])
            )
            self.assertContains(checkout, "not configured")
            self.assertContains(checkout, "PAYPAL_CLIENT_ID")

    def test_configured_placeholder_gateway_does_not_charge(self):
        order, _ = create_order(self.buyer, self.usd_product)
        with override_settings(
            PAYMENT_GATEWAYS_ENABLED="paypal",
            PAYPAL_CLIENT_ID="test-client-id",
            PAYPAL_CLIENT_SECRET="test-client-secret",
            DEBUG=False,
        ):
            adapters = get_active_adapters(currency="USD")
            self.assertEqual([adapter.name for adapter in adapters], ["paypal"])
            with self.assertRaises(GatewayNotImplemented):
                adapters[0].charge(order)

            self.client.force_login(self.buyer)
            response = self.client.post(
                reverse("marketplace:pay", args=[order.pk]),
                {"gateway": "paypal"},
                follow=True,
            )
            self.assertContains(response, "Payment unavailable")
            self.assertContains(response, "not implemented")
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)

    def test_currency_matching_offers_toman_and_usd_gateways(self):
        toman_order, _ = create_order(self.buyer, self.toman_product)
        usd_order, _ = create_order(self.buyer, self.usd_product)
        with override_settings(
            PAYMENT_GATEWAYS_ENABLED="zarinpal,paypal",
            ZARINPAL_MERCHANT_ID="test-merchant-id",
            PAYPAL_CLIENT_ID="test-client-id",
            PAYPAL_CLIENT_SECRET="test-client-secret",
            DEBUG=False,
        ):
            toman_gateways = [
                adapter.name for adapter in get_active_gateways_for_order(toman_order)
            ]
            usd_gateways = [
                adapter.name for adapter in get_active_gateways_for_order(usd_order)
            ]
            self.assertEqual(toman_gateways, ["zarinpal"])
            self.assertEqual(usd_gateways, ["paypal"])

            self.client.force_login(self.buyer)
            toman_checkout = self.client.get(
                reverse("marketplace:checkout", args=[toman_order.pk])
            )
            self.assertContains(toman_checkout, 'value="zarinpal"')
            self.assertContains(toman_checkout, "ZarinPal")
            self.assertNotContains(toman_checkout, 'value="paypal"')

            usd_checkout = self.client.get(
                reverse("marketplace:checkout", args=[usd_order.pk])
            )
            self.assertContains(usd_checkout, 'value="paypal"')
            self.assertContains(usd_checkout, "PayPal")
            self.assertNotContains(usd_checkout, 'value="zarinpal"')

    def test_all_placeholder_gateways_are_registered_with_expected_currencies(self):
        expected = {
            "zarinpal": (ZarinPalAdapter, {"TOMAN", "IRR"}),
            "paypal": (PayPalAdapter, {"USD"}),
            "crypto": (CryptoAdapter, {"USD"}),
            "idpay": (IDPayAdapter, {"TOMAN", "IRR"}),
            "nextpay": (NextPayAdapter, {"TOMAN", "IRR"}),
            "payping": (PayPingAdapter, {"TOMAN", "IRR"}),
        }
        self.assertEqual(set(GATEWAY_REGISTRY), set(expected))
        for name, (adapter_class, currencies) in expected.items():
            with self.subTest(gateway=name):
                self.assertIs(GATEWAY_REGISTRY[name], adapter_class)
                self.assertEqual(
                    set(adapter_class.supported_currencies), currencies
                )

    @override_settings(
        PAYMENT_GATEWAYS_ENABLED="zarinpal,paypal",
        ZARINPAL_MERCHANT_ID="test-merchant-id",
        PAYPAL_CLIENT_ID="test-client-id",
        PAYPAL_CLIENT_SECRET="test-client-secret",
        DEBUG=False,
    )
    def test_seller_enabled_gateways_restricts_offered_gateways(self):
        seller = User.objects.create_user(
            "restricted-seller", password="design-pass-123"
        )
        profile = seller.profile
        profile.enabled_gateways = ["paypal"]
        profile.save()
        post = make_file_post(seller, title="Restricted asset", name="restricted.blend")
        product = make_product(seller, post=post, price="25.00")
        order, _ = create_order(self.buyer, product)
        names = [adapter.name for adapter in get_active_gateways_for_order(order)]
        self.assertEqual(names, ["paypal"])


class DirectBankPaymentTests(MediaTestCase):
    def _seller_with_direct_bank(self, username):
        seller = User.objects.create_user(username, password="design-pass-123")
        profile = seller.profile
        profile.payment_mode = "direct_bank"
        profile.bank_account_name = "Maya Designs"
        profile.bank_card_number = "6037123456789012"
        profile.bank_iban = "IR820540102680020817909002"
        profile.save()
        post = make_file_post(
            seller, title="Bank listing", name=f"{username}.blend"
        )
        product = make_product(seller, post=post, price="100.00")
        return seller, product

    @override_settings(MARKETPLACE_DIRECT_BANK_ENABLED=False)
    def test_direct_bank_hidden_when_flag_disabled(self):
        seller, product = self._seller_with_direct_bank("bank-off")
        buyer = User.objects.create_user("bank-off-buyer", password="design-pass-123")
        self.client.force_login(seller)
        dashboard = self.client.get(reverse("marketplace:seller_dashboard"))
        self.assertNotContains(dashboard, "Payment options")

        self.client.logout()
        detail = self.client.get(
            reverse("marketplace:product_detail", args=[product.pk])
        )
        self.assertNotContains(detail, "Direct bank")
        self.assertNotContains(detail, "6037123456789012")
        self.assertNotContains(detail, "IR820540102680020817909002")

        order, _ = create_order(buyer, product)
        self.assertEqual(order.platform_fee, Decimal("1.00"))
        self.assertEqual(order.commission_rate, Decimal("0.0100"))
        self.assertIsNone(get_direct_bank_details(product))

        self.client.force_login(seller)
        response = self.client.post(
            reverse("marketplace:seller_payment_options"),
            {"payment_mode": "platform"},
        )
        self.assertEqual(response.status_code, 404)

    @override_settings(MARKETPLACE_DIRECT_BANK_ENABLED=True)
    def test_direct_bank_visible_and_zero_commission_when_flag_enabled(self):
        seller, product = self._seller_with_direct_bank("bank-on")
        buyer = User.objects.create_user("bank-on-buyer", password="design-pass-123")

        self.client.force_login(seller)
        dashboard = self.client.get(reverse("marketplace:seller_dashboard"))
        self.assertContains(dashboard, "Payment options")
        self.assertContains(dashboard, "0%")
        self.assertContains(dashboard, "Platform payment gateways")

        self.client.logout()
        detail = self.client.get(
            reverse("marketplace:product_detail", args=[product.pk])
        )
        self.assertContains(detail, "Pay by direct bank transfer")
        self.assertContains(detail, "Maya Designs")
        self.assertContains(detail, "6037123456789012")
        self.assertContains(detail, "IR820540102680020817909002")
        self.assertContains(detail, "0% platform commission")

        order, _ = create_order(buyer, product)
        self.assertEqual(order.platform_fee, Decimal("0.00"))
        self.assertEqual(order.commission_rate, Decimal("0.0000"))

        self.client.force_login(buyer)
        checkout = self.client.get(
            reverse("marketplace:checkout", args=[order.pk])
        )
        self.assertContains(checkout, "Direct bank transfer")
        self.assertContains(checkout, "6037123456789012")
        self.assertContains(checkout, "0% platform commission")

        response = self.client.post(
            reverse("marketplace:pay", args=[order.pk]), follow=True
        )
        self.assertContains(response, "Pay them directly")
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)

    @override_settings(MARKETPLACE_DIRECT_BANK_ENABLED=True)
    def test_seller_can_save_direct_bank_payment_options(self):
        seller = User.objects.create_user(
            "bank-form-seller", password="design-pass-123"
        )
        self.client.force_login(seller)
        response = self.client.post(
            reverse("marketplace:seller_payment_options"),
            {
                "payment_mode": "direct_bank",
                "enabled_gateways": ["zarinpal"],
                "bank_account_name": "Bank Form Seller",
                "bank_card_number": "6037 1234 5678 9012",
                "bank_iban": "",
            },
            follow=True,
        )
        self.assertContains(response, "Payment options updated.")
        profile = seller.profile
        profile.refresh_from_db()
        self.assertEqual(profile.payment_mode, "direct_bank")
        self.assertEqual(profile.bank_card_number, "6037123456789012")
        self.assertEqual(profile.enabled_gateways, ["zarinpal"])

    @override_settings(MARKETPLACE_DIRECT_BANK_ENABLED=True)
    def test_direct_bank_form_requires_bank_details(self):
        seller = User.objects.create_user(
            "bank-missing-seller", password="design-pass-123"
        )
        self.client.force_login(seller)
        response = self.client.post(
            reverse("marketplace:seller_payment_options"),
            {
                "payment_mode": "direct_bank",
                "enabled_gateways": [],
                "bank_account_name": "No Details",
                "bank_card_number": "",
                "bank_iban": "",
            },
            follow=True,
        )
        self.assertContains(
            response, "Add a bank card number or IBAN for direct bank transfers."
        )
        seller.profile.refresh_from_db()
        self.assertEqual(seller.profile.payment_mode, "platform")

    @override_settings(
        PAYMENT_GATEWAYS_ENABLED="paypal",
        PAYPAL_CLIENT_ID="",
        PAYPAL_CLIENT_SECRET="",
    )
    def test_admin_masks_bank_details_and_shows_gateway_status(self):
        admin_user = User.objects.create_superuser(
            "gateway-admin", "admin@example.com", "admin-pass-123"
        )
        seller, _product = self._seller_with_direct_bank("masked-seller")
        profile = seller.profile

        self.client.force_login(admin_user)
        changelist = self.client.get(reverse("admin:accounts_profile_changelist"))
        self.assertContains(changelist, "**** **** **** 9012")
        self.assertContains(changelist, "IR****9002")
        self.assertNotContains(changelist, "6037123456789012")
        self.assertNotContains(changelist, "IR820540102680020817909002")

        change = self.client.get(
            reverse("admin:accounts_profile_change", args=[profile.pk])
        )
        self.assertContains(change, "**** **** **** 9012")
        self.assertContains(change, "IR****9002")
        self.assertNotContains(change, "6037123456789012")
        self.assertNotContains(change, "IR820540102680020817909002")

        products = self.client.get(
            reverse("admin:marketplace_product_changelist")
        )
        self.assertContains(
            products,
            "paypal (missing settings: PAYPAL_CLIENT_ID, PAYPAL_CLIENT_SECRET)",
        )
