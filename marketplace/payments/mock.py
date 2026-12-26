"""Development-only payment adapter used when no real gateway is enabled."""

from .base import PaymentAdapter, PaymentResult


class MockPaymentAdapter(PaymentAdapter):
    """Development-only adapter that approves every pending order."""

    name = "mock"
    label = "Mock payment"
    supported_currencies = frozenset({"USD", "TOMAN"})

    def charge(self, order):
        return PaymentResult(
            success=True,
            reference=f"mock-{order.pk.hex[:16]}",
            message="Mock payment approved.",
        )
