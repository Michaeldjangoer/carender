"""Payment adapter boundary for the marketplace.

Business logic (orders, access, fees) never imports a gateway directly. The
mock adapter is the default; real gateways live in submodules as placeholders
and are disabled unless enabled in PAYMENT_GATEWAYS_ENABLED and configured
with their environment settings.
"""

from .base import (
    GatewayError,
    GatewayNotConfigured,
    GatewayNotImplemented,
    NoGatewayAvailable,
    PaymentAdapter,
    PaymentResult,
)
from .crypto import CryptoAdapter
from .iran_alt import IDPayAdapter, NextPayAdapter, PayPingAdapter
from .mock import MockPaymentAdapter
from .paypal import PayPalAdapter
from .registry import (
    GATEWAY_REGISTRY,
    enabled_gateway_names,
    gateway_choices,
    get_active_adapters,
    get_active_gateways_for_order,
    get_payment_adapter,
    get_payment_adapter_for_order,
    get_registry,
    registry_summary,
)
from .zarinpal import ZarinPalAdapter

__all__ = [
    "CryptoAdapter",
    "GATEWAY_REGISTRY",
    "GatewayError",
    "GatewayNotConfigured",
    "GatewayNotImplemented",
    "IDPayAdapter",
    "MockPaymentAdapter",
    "NextPayAdapter",
    "NoGatewayAvailable",
    "PayPalAdapter",
    "PayPingAdapter",
    "PaymentAdapter",
    "PaymentResult",
    "ZarinPalAdapter",
    "enabled_gateway_names",
    "gateway_choices",
    "get_active_adapters",
    "get_active_gateways_for_order",
    "get_payment_adapter",
    "get_payment_adapter_for_order",
    "get_registry",
    "registry_summary",
]
