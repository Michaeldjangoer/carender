"""Iranian alternative gateway placeholders: IDPay, NextPay and PayPing.

Official API docs:
- IDPay: https://idpay.ir/web-service/v1.1/
- NextPay: https://nextpay.org/nx/docs
- PayPing: https://docs.payping.ir/

These adapters intentionally make no HTTP requests. Each requires its own API
key and must be listed in PAYMENT_GATEWAYS_ENABLED before the registry will
offer it. Support TOMAN/IRR is declared for future live integrations.
"""

from .base import GatewayNotImplemented, PaymentAdapter

IRANIAN_CURRENCIES = frozenset({"TOMAN", "IRR"})


class _IranAltPlaceholderAdapter(PaymentAdapter):
    supported_currencies = IRANIAN_CURRENCIES
    docs_url = ""

    def _ensure_placeholder(self):
        self.ensure_configured()
        raise GatewayNotImplemented(
            f"{self.label} is a placeholder adapter: HTTP payment request, "
            "verification and refund calls are not implemented yet. See the "
            f"official {self.label} API documentation ({self.docs_url}) before "
            "enabling live payments."
        )

    def charge(self, order):
        self._ensure_placeholder()

    def verify(self, order, params=None):
        self._ensure_placeholder()

    def refund(self, order, amount=None):
        self._ensure_placeholder()


class IDPayAdapter(_IranAltPlaceholderAdapter):
    name = "idpay"
    label = "IDPay"
    required_settings = ("IDPAY_API_KEY",)
    docs_url = "https://idpay.ir/web-service/v1.1/"


class NextPayAdapter(_IranAltPlaceholderAdapter):
    name = "nextpay"
    label = "NextPay"
    required_settings = ("NEXTPAY_API_KEY",)
    docs_url = "https://nextpay.org/nx/docs"


class PayPingAdapter(_IranAltPlaceholderAdapter):
    name = "payping"
    label = "PayPing"
    required_settings = ("PAYPING_API_KEY",)
    docs_url = "https://docs.payping.ir/"
