"""Shared payment adapter boundary, results and configuration errors.

Business logic (orders, access, fees) never imports a gateway directly. Real
gateway modules in this package are placeholders that validate configuration
and raise clear errors until live API calls are implemented and enabled.
"""

import logging
from dataclasses import dataclass

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PaymentResult:
    success: bool
    reference: str = ""
    message: str = ""


class GatewayError(ImproperlyConfigured):
    """Base class for safe, user-presentable gateway configuration errors."""


class GatewayNotConfigured(GatewayError):
    """Raised when an enabled gateway is missing required environment keys."""


class GatewayNotImplemented(GatewayError):
    """Raised by placeholder adapters once configuration is present."""


class NoGatewayAvailable(GatewayError):
    """Raised when no enabled gateway supports the order currency."""


def _is_blank(value):
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return False


class PaymentAdapter:
    """Interface every payment adapter must implement."""

    name = "base"
    label = "Base payment adapter"
    supported_currencies = frozenset({"USD"})
    required_settings = ()

    def supports_currency(self, currency):
        return (currency or "USD").strip().upper() in self.supported_currencies

    def missing_settings(self):
        """Return names (never values) of required settings that are blank."""
        return [
            setting_name
            for setting_name in self.required_settings
            if _is_blank(getattr(settings, setting_name, ""))
        ]

    def ensure_configured(self):
        """Validate required keys and log a safe error before raising."""
        missing = self.missing_settings()
        if missing:
            joined = ", ".join(missing)
            logger.error(
                "Payment gateway %s is enabled but missing required settings: %s",
                self.name,
                joined,
            )
            raise GatewayNotConfigured(
                f"{self.label} is enabled but not configured. "
                f"Set {joined} before using this gateway."
            )
        return self

    def charge(self, order):
        """Attempt to charge a pending order and return a PaymentResult."""
        raise NotImplementedError
