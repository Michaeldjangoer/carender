"""Marketplace business logic, independent from HTTP views and gateways."""

import logging
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Order
from .payments import get_payment_adapter_for_order

logger = logging.getLogger(__name__)


def _queue_purchase_receipt(order_id):
    from .tasks import send_purchase_receipt

    try:
        send_purchase_receipt.delay(order_id)
    except Exception:
        logger.exception("Could not enqueue receipt for order %s", order_id)

DEFAULT_COMMISSION_RATE = Decimal("0.01")


class MarketplaceError(Exception):
    """Base class for expected marketplace business errors."""


class ProductNotAvailable(MarketplaceError):
    pass


class CannotBuyOwnProduct(MarketplaceError):
    pass


class InvalidOrderState(MarketplaceError):
    pass


class PaymentFailed(MarketplaceError):
    pass


def direct_bank_enabled():
    """Direct-bank seller options are opt-in via environment configuration."""
    return bool(getattr(settings, "MARKETPLACE_DIRECT_BANK_ENABLED", False))


def seller_uses_direct_bank(seller):
    """True only when the feature flag is on and the seller chose direct bank."""
    if not direct_bank_enabled() or seller is None:
        return False
    profile = getattr(seller, "profile", None)
    return bool(
        profile is not None
        and getattr(profile, "payment_mode", "") == "direct_bank"
        and profile.has_direct_bank_details
    )


def get_direct_bank_details(product):
    """Return public transfer details only for an active direct-bank seller."""
    seller = getattr(product, "seller", None)
    if not seller_uses_direct_bank(seller):
        return None
    profile = getattr(seller, "profile", None)
    if profile is None or not profile.has_direct_bank_details:
        return None
    return {
        "account_name": (profile.bank_account_name or profile.name).strip(),
        "card_number": profile.bank_card_number,
        "iban": profile.bank_iban,
    }


def get_commission_rate():
    """Return the configured commission as a 0..1 Decimal.

    Invalid or out-of-range configuration falls back safely to 1% / clamps.
    """
    raw = getattr(settings, "MARKETPLACE_COMMISSION_RATE", DEFAULT_COMMISSION_RATE)
    try:
        rate = Decimal(str(raw))
    except (InvalidOperation, ValueError, TypeError):
        return DEFAULT_COMMISSION_RATE
    if rate < 0:
        rate = Decimal("0")
    if rate > 1:
        rate = Decimal("1")
    return rate.quantize(Decimal("0.0001"))


def calculate_platform_fee(amount, rate=None):
    """Compute the platform commission for an order amount."""
    rate = get_commission_rate() if rate is None else rate
    amount = Decimal(str(amount))
    fee = (amount * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return min(max(fee, Decimal("0.00")), amount)


@transaction.atomic
def create_order(buyer, product):
    """Create (or reuse) a pending order for a buyer and product.

    Returns `(order, created)`. A paid order is returned unchanged so a buyer
    cannot be charged twice for the same product.
    """
    if not buyer.is_authenticated:
        raise ProductNotAvailable("Log in to buy this item.")
    if not product.is_active:
        raise ProductNotAvailable("This item is not currently for sale.")
    if product.post_id and product.post.is_draft:
        raise ProductNotAvailable("This item is not currently for sale.")
    if product.seller_id == buyer.id:
        raise CannotBuyOwnProduct("You cannot buy your own listing.")

    existing_paid = (
        Order.objects.select_for_update()
        .filter(
            buyer=buyer,
            product=product,
            payment_status=Order.PaymentStatus.PAID,
        )
        .first()
    )
    if existing_paid:
        return existing_paid, False

    pending = (
        Order.objects.select_for_update()
        .filter(
            buyer=buyer,
            product=product,
            payment_status=Order.PaymentStatus.PENDING,
        )
        .order_by("-created_at")
        .first()
    )
    if pending:
        return pending, False

    if seller_uses_direct_bank(product.seller):
        rate = Decimal("0.0000")
        fee = Decimal("0.00")
    else:
        rate = get_commission_rate()
        fee = calculate_platform_fee(product.price, rate)
    order = Order.objects.create(
        buyer=buyer,
        seller=product.seller,
        seller_username=product.seller.username,
        product=product,
        product_title=product.display_title,
        product_kind=product.kind,
        amount=product.price,
        currency=product.currency,
        platform_fee=fee,
        commission_rate=rate,
    )
    return order, True


@transaction.atomic
def mark_order_paid(order, adapter=None, gateway_name=None):
    """Send a pending order through the payment adapter and record payment."""
    locked = Order.objects.select_for_update().get(pk=order.pk)
    if locked.payment_status == Order.PaymentStatus.PAID:
        return locked
    if locked.payment_status != Order.PaymentStatus.PENDING:
        raise InvalidOrderState("Only pending orders can be paid.")

    adapter = adapter or get_payment_adapter_for_order(
        locked, gateway_name=gateway_name
    )
    result = adapter.charge(locked)
    if not result.success:
        raise PaymentFailed(result.message or "The payment was not approved.")

    locked.payment_status = Order.PaymentStatus.PAID
    locked.payment_reference = result.reference
    locked.payment_provider = getattr(adapter, "name", "")
    locked.paid_at = timezone.now()
    locked.save(
        update_fields=[
            "payment_status",
            "payment_reference",
            "payment_provider",
            "paid_at",
            "updated_at",
        ]
    )
    transaction.on_commit(lambda: _queue_purchase_receipt(locked.pk))
    return locked


@transaction.atomic
def cancel_order(order):
    """Cancel a pending order. Paid or already-cancelled orders are left alone."""
    locked = Order.objects.select_for_update().get(pk=order.pk)
    if locked.payment_status == Order.PaymentStatus.CANCELLED:
        return locked
    if locked.payment_status != Order.PaymentStatus.PENDING:
        raise InvalidOrderState("Only pending orders can be cancelled.")
    locked.payment_status = Order.PaymentStatus.CANCELLED
    locked.save(update_fields=["payment_status", "updated_at"])
    return locked
