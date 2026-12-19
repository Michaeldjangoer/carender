"""Payment adapter boundary for the marketplace.

Business logic (orders, access, fees) never imports a gateway directly. The
mock adapter below can be replaced by pointing settings.MARKETPLACE_PAYMENT_ADAPTER
at another dotted path implementing the same `charge(order)` contract.
"""

from dataclasses import dataclass

from django.conf import settings
from django.utils.module_loading import import_string


@dataclass(frozen=True)
class PaymentResult:
    success: bool
    reference: str = ""
    message: str = ""


class PaymentAdapter:
    """Interface every payment adapter must implement."""

    name = "base"

    def charge(self, order):
        """Attempt to charge a pending order and return a PaymentResult."""
        raise NotImplementedError


class MockPaymentAdapter(PaymentAdapter):
    """Development-only adapter that approves every pending order."""

    name = "mock"

    def charge(self, order):
        return PaymentResult(
            success=True,
            reference=f"mock-{order.pk.hex[:16]}",
            message="Mock payment approved.",
        )


def get_payment_adapter():
    """Resolve the configured adapter. Replaceable via settings/env."""
    adapter_path = getattr(
        settings,
        "MARKETPLACE_PAYMENT_ADAPTER",
        "marketplace.payments.MockPaymentAdapter",
    )
    return import_string(adapter_path)()
