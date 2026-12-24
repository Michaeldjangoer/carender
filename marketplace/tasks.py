"""Celery tasks for marketplace maintenance and receipts."""

import smtplib
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.db import OperationalError
from django.utils import timezone

from .models import Order


@shared_task(
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=3,
)
def cancel_stale_pending_orders(max_age_hours=72):
    """Cancel abandoned pending orders so they never linger indefinitely.

    Safe to run repeatedly: only orders that are still pending are updated.
    Any age below one hour is clamped to one hour so a bad scheduler argument
    cannot cancel brand-new orders.
    """
    try:
        hours = max(1, int(max_age_hours))
    except (TypeError, ValueError):
        hours = 72
    cutoff = timezone.now() - timedelta(hours=hours)
    return Order.objects.filter(
        payment_status=Order.PaymentStatus.PENDING,
        created_at__lt=cutoff,
    ).update(
        payment_status=Order.PaymentStatus.CANCELLED,
        updated_at=timezone.now(),
    )


@shared_task(
    autoretry_for=(OSError, smtplib.SMTPException),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=3,
)
def send_purchase_receipt(order_id):
    """Email a plain-text receipt for a paid order (best-effort notification).

    Repeated or retried runs are idempotent once the receipt is recorded:
    ``receipt_sent_at`` prevents sending the same buyer more than one copy.
    """
    try:
        order = Order.objects.select_related("buyer").get(
            pk=order_id,
            payment_status=Order.PaymentStatus.PAID,
        )
    except Order.DoesNotExist:
        return False

    if order.receipt_sent_at is not None:
        return False

    recipient = order.buyer.email
    if not recipient:
        return False

    subject = f"Your Carender purchase: {order.product_title}"
    message = (
        f"Thanks for buying {order.product_title}.\n\n"
        f"Amount: {order.amount_display}\n"
        f"Payment reference: {order.payment_reference}\n\n"
        "Sign in to Carender to access your purchase."
    )
    send_mail(
        subject,
        message,
        settings.DEFAULT_FROM_EMAIL,
        [recipient],
        fail_silently=False,
    )
    Order.objects.filter(
        pk=order.pk,
        payment_status=Order.PaymentStatus.PAID,
        receipt_sent_at__isnull=True,
    ).update(receipt_sent_at=timezone.now(), updated_at=timezone.now())
    return True
