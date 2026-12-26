"""ZarinPal placeholder adapter (Iranian gateway, Toman/IRR).

Official API docs: https://docs.zarinpal.com/paymentGateway/

This module intentionally makes no HTTP requests. Set ZARINPAL_MERCHANT_ID and
enable "zarinpal" in PAYMENT_GATEWAYS_ENABLED only when the live integration
below is ready to be implemented. ZARINPAL_CALLBACK_URL and ZARINPAL_SANDBOX
are kept as settings for that future integration.
"""

from django.conf import settings

from .base import GatewayNotImplemented, PaymentAdapter


class ZarinPalAdapter(PaymentAdapter):
    name = "zarinpal"
    label = "ZarinPal"
    supported_currencies = frozenset({"TOMAN", "IRR"})
    required_settings = ("ZARINPAL_MERCHANT_ID",)

    @property
    def callback_url(self):
        return getattr(settings, "ZARINPAL_CALLBACK_URL", "")

    @property
    def sandbox(self):
        return bool(getattr(settings, "ZARINPAL_SANDBOX", True))

    def _ensure_placeholder(self):
        self.ensure_configured()
        raise GatewayNotImplemented(
            "ZarinPal is a placeholder adapter: request/payment/verify/refund "
            "HTTP calls are not implemented yet. See the official ZarinPal "
            "payment gateway documentation before enabling live payments."
        )

    def charge(self, order):
        """Future request-payment call to ZarinPal's payment gateway API."""
        self._ensure_placeholder()

    def verify(self, order, params=None):
        """Future payment verification call using ZarinPal's Authority/Status."""
        self._ensure_placeholder()

    def refund(self, order, amount=None):
        """Future refund call once ZarinPal refund support is implemented."""
        self._ensure_placeholder()
