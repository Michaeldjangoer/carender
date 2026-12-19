"""Celery tasks for marketplace maintenance and receipts."""

from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from .models import Order


@shared_task
def cancel_stale_pending_orders(max_age_hours=72):
    """Cancel abandoned pending orders so they never linger indefinitely."""
    cutoff = timezone.now() - timedelta(hours=int(max_age_hours))
    return Order.objects.filter(
        payment_status=Order.PaymentStatus.PENDING,
        created_at__lt=cutoff,
    ).update(
        payment_status=Order.PaymentStatus.CANCELLED,
        updated_at=timezone.now(),
    )


@shared_task
def send_purchase_receipt(order_id):
    """Email a plain-text receipt for a paid order (best-effort notification)."""
    try:
        order = Order.objects.select_related("buyer").get(
            pk=order_id,
            payment_status=Order.PaymentStatus.PAID,
        )
    except Order.DoesNotExist:
        return False

    recipient = order.buyer.email
    if not recipient:
        return False

    subject = f"Your CDSM purchase: {order.product_title}"
    message = (
        f"Thanks for buying {order.product_title}.\n\n"
        f"Amount: {order.amount_display}\n"
        f"Payment reference: {order.payment_reference}\n\n"
        "Sign in to CDSM to access your purchase."
    )
    send_mail(
        subject,
        message,
        settings.DEFAULT_FROM_EMAIL,
        [recipient],
        fail_silently=False,
    )
    return True
