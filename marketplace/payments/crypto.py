"""Crypto placeholder adapter (NowPayments / CoinPayments style, USD).

Official API docs:
- NowPayments: https://documenter.getpostman.com/view/7907941/2s93JtP3F6
- CoinPayments: https://www.coinpayments.net/apidoc

This module intentionally makes no HTTP requests and does not verify IPN
signatures yet. Set CRYPTO_PROVIDER, CRYPTO_API_KEY and CRYPTO_IPN_SECRET and
enable "crypto" in PAYMENT_GATEWAYS_ENABLED only when the live integration is
ready to be implemented.
"""

from django.conf import settings

from .base import GatewayNotImplemented, PaymentAdapter


class CryptoAdapter(PaymentAdapter):
    name = "crypto"
    label = "Crypto"
    supported_currencies = frozenset({"USD"})
    required_settings = (
        "CRYPTO_PROVIDER",
        "CRYPTO_API_KEY",
        "CRYPTO_IPN_SECRET",
    )

    @property
    def provider(self):
        return getattr(settings, "CRYPTO_PROVIDER", "")

    def _ensure_placeholder(self):
        self.ensure_configured()
        raise GatewayNotImplemented(
            "Crypto is a placeholder adapter: invoice creation and IPN "
            "verification HTTP/signature checks are not implemented yet. See "
            "the official NowPayments or CoinPayments API documentation "
            "before enabling live payments."
        )

    def create_invoice(self, order):
        """Future invoice creation request using the order snapshot."""
        self._ensure_placeholder()

    def verify_ipn(self, order, params=None):
        """Future IPN signature and payment-status verification."""
        self._ensure_placeholder()

    def charge(self, order):
        """PaymentAdapter entry point for creating a crypto invoice."""
        self._ensure_placeholder()

    def verify(self, order, params=None):
        self._ensure_placeholder()

    def refund(self, order, amount=None):
        self._ensure_placeholder()
