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
from .payments import PaymentAdapter, PaymentResult
from .services import (
    PaymentFailed,
    calculate_platform_fee,
    create_order,
    get_commission_rate,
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
