"""PayPal placeholder adapter (international gateway, USD).

Official API docs: https://developer.paypal.com/docs/api/orders/v2/

This module intentionally makes no HTTP requests. Set PAYPAL_CLIENT_ID and
PAYPAL_CLIENT_SECRET and enable "paypal" in PAYMENT_GATEWAYS_ENABLED only
when the live Orders v2 integration below is ready to be implemented.
PAYPAL_MODE is "sandbox" or "live".
"""

from django.conf import settings

from .base import GatewayNotImplemented, PaymentAdapter


class PayPalAdapter(PaymentAdapter):
    name = "paypal"
    label = "PayPal"
    supported_currencies = frozenset({"USD"})
    required_settings = ("PAYPAL_CLIENT_ID", "PAYPAL_CLIENT_SECRET")

    @property
    def mode(self):
        return getattr(settings, "PAYPAL_MODE", "sandbox")

    def _ensure_placeholder(self):
        self.ensure_configured()
        raise GatewayNotImplemented(
            "PayPal is a placeholder adapter: Orders v2 create/capture/refund "
            "HTTP calls are not implemented yet. See the official PayPal "
            "Orders v2 API documentation before enabling live payments."
        )

    def create_order(self, order):
        """Future POST /v2/checkout/orders request using the order snapshot."""
        self._ensure_placeholder()

    def capture_order(self, order, payload=None):
        """Future POST /v2/checkout/orders/{id}/capture call."""
        self._ensure_placeholder()

    def charge(self, order):
        """PaymentAdapter entry point that future PayPal create_order uses."""
        self._ensure_placeholder()

    def verify(self, order, params=None):
        """Future capture/verification step for a PayPal order."""
        self._ensure_placeholder()

    def refund(self, order, amount=None):
        """Future POST /v2/payments/captures/{capture_id}/refund call."""
        self._ensure_placeholder()
