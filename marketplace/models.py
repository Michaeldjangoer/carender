"""Marketplace listings, video lessons and purchase orders.

A Product wraps either an existing post (3D file or article) or a standalone
video course. An Order snapshots the price, currency, commission rate and
platform fee at checkout time so later fee or price changes never rewrite
history.
"""

import os
import uuid
from datetime import date

from django.conf import settings
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse

from cdsm.validators import HTTP_URL_VALIDATOR


def marketplace_cover_path(instance, filename):
    """Return a collision-free course cover path that keeps its extension."""
    ext = os.path.splitext(filename)[1].lower()
    today = date.today()
    return f"marketplace/covers/{today:%Y/%m}/{uuid.uuid4().hex}{ext}"


class Product(models.Model):
    """Something a designer sells: a 3D file, an article or a video course."""

    class Kind(models.TextChoices):
        FILE = "file", "3D file"
        ARTICLE = "article", "Article"
        COURSE = "course", "Video course"

    class Currency(models.TextChoices):
        USD = "USD", "USD"
        TOMAN = "TOMAN", "Toman"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    seller = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="marketplace_products",
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    # Post-backed products (3D files and articles) borrow title, description,
    # cover and content from the post so edits stay in sync.
    post = models.OneToOneField(
        "posts.Post",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="marketplace_listing",
    )
    title = models.CharField(max_length=150, blank=True)
    description = models.TextField(blank=True)
    cover_image = models.ImageField(
        upload_to=marketplace_cover_path,
        blank=True,
        help_text="Optional course cover image.",
    )
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    currency = models.CharField(
        max_length=8,
        choices=Currency.choices,
        default=Currency.USD,
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Inactive listings stay hidden from the marketplace and cannot be bought.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(price__gt=0),
                name="marketplace_product_price_positive",
            ),
        ]
        indexes = [
            models.Index(fields=["is_active", "-created_at"]),
            models.Index(fields=["seller", "-created_at"]),
        ]

    def __str__(self):
        return self.display_title

    def clean(self):
        super().clean()
        errors = {}

        if self.post_id:
            post = self.post
            if self.kind == self.Kind.COURSE:
                errors["kind"] = "A post cannot be listed as a course."
            elif post.kind not in ("file", "article", "readme"):
                errors["kind"] = "Only 3D files and written articles can be sold as posts."
            else:
                expected = (
                    self.Kind.FILE if post.kind == "file" else self.Kind.ARTICLE
                )
                if self.kind != expected:
                    errors["kind"] = "The product type does not match this post."

            if self.seller_id and post.author_id != self.seller_id:
                errors["post"] = "You can only sell your own posts."
            if getattr(post, "project", None) is not None and post.project.is_private:
                errors["post"] = "Move this post to a public project before selling it."
            if post.kind == "file" and not post.project_file:
                errors["post"] = "Upload a project file before selling this 3D file."
            if post.kind in ("article", "readme") and not post.body.strip():
                errors["post"] = "Write the written content before selling this article."
        else:
            if self.kind != self.Kind.COURSE:
                errors["kind"] = "Standalone products must be video courses."
            if not self.title.strip():
                errors["title"] = "Give your course a title."

        if errors:
            raise ValidationError(errors)

    @property
    def is_post_backed(self):
        return bool(self.post_id)

    @property
    def is_course(self):
        return self.kind == self.Kind.COURSE

    @property
    def display_title(self):
        if self.post_id:
            return self.post.title
        return self.title

    @property
    def display_description(self):
        if self.post_id:
            return self.post.description
        return self.description

    @property
    def cover(self):
        """Return a PostImage for post-backed listings, else an uploaded image."""
        if self.post_id:
            return self.post.cover
        return self.cover_image or None

    @property
    def cover_url(self):
        if self.post_id:
            if (
                self.post.is_in_private_project
                or self.post.is_draft
                or self.post.is_hidden
            ):
                return reverse("post_cover", kwargs={"pk": self.post_id})
            cover = self.post.cover
            return cover.thumbnail_url if cover else ""
        return self.cover_image.url if self.cover_image else ""

    @property
    def detail_cover_url(self):
        """Full-size cover for the product detail page."""
        if self.post_id:
            if (
                self.post.is_in_private_project
                or self.post.is_draft
                or self.post.is_hidden
            ):
                return reverse("post_cover", kwargs={"pk": self.post_id})
            cover = self.post.cover
            return cover.image.url if cover else ""
        return self.cover_image.url if self.cover_image else ""

    @property
    def price_display(self):
        if self.currency == self.Currency.TOMAN:
            return f"{self.price:,.0f} Toman"
        return f"{self.currency} {self.price:,.2f}"

    def get_absolute_url(self):
        return reverse("marketplace:product_detail", kwargs={"pk": self.pk})


class ProductVideo(models.Model):
    """One lesson link inside a video course, ordered by the seller."""

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="videos",
    )
    title = models.CharField(max_length=150, blank=True)
    url = models.URLField(
        max_length=500,
        validators=[HTTP_URL_VALIDATOR],
        help_text="A direct lesson link starting with http:// or https://.",
    )
    order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.title or self.url} ({self.product.display_title})"


class Order(models.Model):
    """A buyer's purchase record for one product.

    `amount`, `currency`, `commission_rate` and `platform_fee` are snapshots.
    Changing marketplace settings later never alters historical orders.
    """

    class PaymentStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        PAID = "paid", "Paid"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    buyer = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="marketplace_orders",
    )
    seller = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="marketplace_sales",
    )
    seller_username = models.CharField(max_length=150, blank=True)
    product = models.ForeignKey(
        Product,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
    )
    product_title = models.CharField(max_length=150)
    product_kind = models.CharField(max_length=20, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=8, default=Product.Currency.USD)
    platform_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    commission_rate = models.DecimalField(
        max_digits=6,
        decimal_places=4,
        default=0.01,
    )
    payment_status = models.CharField(
        max_length=12,
        choices=PaymentStatus.choices,
        default=PaymentStatus.PENDING,
    )
    payment_reference = models.CharField(max_length=255, blank=True)
    payment_provider = models.CharField(max_length=40, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    receipt_sent_at = models.DateTimeField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gte=0),
                name="marketplace_order_amount_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(platform_fee__gte=0),
                name="marketplace_order_fee_non_negative",
            ),
            models.UniqueConstraint(
                fields=["buyer", "product"],
                condition=Q(payment_status="paid"),
                name="unique_paid_order_per_buyer_product",
            ),
        ]
        indexes = [
            models.Index(fields=["buyer", "payment_status"]),
            models.Index(fields=["seller", "payment_status"]),
            models.Index(fields=["product", "payment_status"]),
            models.Index(fields=["buyer", "product", "payment_status"]),
            models.Index(fields=["seller", "payment_status", "-paid_at"]),
            models.Index(fields=["payment_status", "created_at"]),
        ]

    def __str__(self):
        return f"{self.product_title} — {self.buyer.username} ({self.get_payment_status_display()})"

    @property
    def seller_earnings(self):
        return self.amount - self.platform_fee

    @property
    def amount_display(self):
        if self.currency == Product.Currency.TOMAN:
            return f"{self.amount:,.0f} Toman"
        return f"{self.currency} {self.amount:,.2f}"

    @property
    def platform_fee_display(self):
        if self.currency == Product.Currency.TOMAN:
            return f"{self.platform_fee:,.0f} Toman"
        return f"{self.currency} {self.platform_fee:,.2f}"

    @property
    def seller_earnings_display(self):
        earnings = self.seller_earnings
        if self.currency == Product.Currency.TOMAN:
            return f"{earnings:,.0f} Toman"
        return f"{self.currency} {earnings:,.2f}"
