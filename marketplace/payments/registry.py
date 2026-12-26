"""Gateway registry that maps names to placeholder adapter classes.

Gateways are disabled by default. When PAYMENT_GATEWAYS_ENABLED is empty the
registry returns MockPaymentAdapter so the existing marketplace flow and UI do
not change. Real gateways are only returned when they are both listed in
PAYMENT_GATEWAYS_ENABLED and fully configured through environment settings.
"""

import logging

from django.conf import settings
from django.utils.module_loading import import_string

from .base import (
    GatewayNotConfigured,
    NoGatewayAvailable,
)
from .crypto import CryptoAdapter
from .iran_alt import IDPayAdapter, NextPayAdapter, PayPingAdapter
from .mock import MockPaymentAdapter
from .paypal import PayPalAdapter
from .zarinpal import ZarinPalAdapter

logger = logging.getLogger(__name__)

GATEWAY_REGISTRY = {
    "zarinpal": ZarinPalAdapter,
    "paypal": PayPalAdapter,
    "crypto": CryptoAdapter,
    "idpay": IDPayAdapter,
    "nextpay": NextPayAdapter,
    "payping": PayPingAdapter,
}


def get_registry():
    return GATEWAY_REGISTRY


def _split_names(raw):
    if raw is None:
        return []
    if isinstance(raw, str):
        values = raw.split(",")
    elif isinstance(raw, (list, tuple, set)):
        values = raw
    else:
        values = str(raw).split(",")
    names = []
    for value in values:
        name = str(value).strip().lower()
        if name and name not in names:
            names.append(name)
    return names


def enabled_gateway_names():
    """Names explicitly enabled via PAYMENT_GATEWAYS_ENABLED (default empty)."""
    return _split_names(getattr(settings, "PAYMENT_GATEWAYS_ENABLED", ""))


def gateway_choices():
    """Pairs of (name, label) for seller-facing gateway preferences."""
    return tuple(
        (name, adapter_class.label)
        for name, adapter_class in GATEWAY_REGISTRY.items()
    )


def registry_summary():
    """Human-readable gateway status for read-only admin/seller displays.

    Never includes secret values; for enabled gateways missing required
    settings it lists only the missing setting *names*.
    """
    names = enabled_gateway_names()
    if not names:
        return "mock (default; no real gateway enabled)"
    parts = []
    for name in names:
        adapter_class = GATEWAY_REGISTRY.get(name)
        if adapter_class is None:
            parts.append(f"{name} (unknown gateway)")
            continue
        missing = adapter_class().missing_settings()
        if missing:
            parts.append(f"{name} (missing settings: {', '.join(missing)})")
        else:
            parts.append(name)
    return ", ".join(parts)


def _adapter_class(name):
    try:
        return GATEWAY_REGISTRY[name]
    except KeyError:
        logger.error(
            "Unknown payment gateway %r in PAYMENT_GATEWAYS_ENABLED", name
        )
        raise GatewayNotConfigured(
            f"Unknown payment gateway '{name}' in PAYMENT_GATEWAYS_ENABLED."
        )


def _mock_fallback_allowed():
    return bool(getattr(settings, "DEBUG", False))


def _default_adapter():
    """Keep the legacy MARKETPLACE_PAYMENT_ADAPTER override when no real gateways are enabled."""
    adapter_path = getattr(
        settings,
        "MARKETPLACE_PAYMENT_ADAPTER",
        "marketplace.payments.MockPaymentAdapter",
    )
    if adapter_path and adapter_path != "marketplace.payments.MockPaymentAdapter":
        return import_string(adapter_path)()
    return MockPaymentAdapter()


def get_active_adapters(currency=None, allowed_names=None):
    """Return configured adapters available for a currency.

    Empty PAYMENT_GATEWAYS_ENABLED keeps the existing dev mock flow. When
    real gateways are enabled but none matches the currency (or seller
    preferences), development falls back to mock and production returns an
    empty list so the UI can show a clear no-gateway message.
    """
    names = enabled_gateway_names()
    if not names:
        return [_default_adapter()]

    allowed = _split_names(allowed_names)
    if allowed:
        names = [name for name in names if name in allowed]

    currency_code = (currency or "").strip().upper()
    matching_classes = []
    for name in names:
        adapter_class = _adapter_class(name)
        if currency_code and currency_code not in adapter_class.supported_currencies:
            continue
        matching_classes.append(adapter_class)

    if not matching_classes:
        if _mock_fallback_allowed():
            return [MockPaymentAdapter()]
        return []

    adapters = []
    for adapter_class in matching_classes:
        adapter = adapter_class()
        adapter.ensure_configured()
        adapters.append(adapter)
    return adapters


def get_payment_adapter(currency=None, gateway_name=None, allowed_names=None):
    """Resolve one active adapter, honouring explicit gateway choices."""
    names = enabled_gateway_names()
    requested = (gateway_name or "").strip().lower()

    if requested == "mock":
        if names and not _mock_fallback_allowed():
            logger.error(
                "Mock payment gateway was requested while real gateways are enabled."
            )
            raise GatewayNotConfigured(
                "Mock payment is not enabled while real payment gateways are configured."
            )
        return _default_adapter()

    if requested:
        if requested not in names:
            logger.error(
                "Payment gateway %s was requested but is not in PAYMENT_GATEWAYS_ENABLED.",
                requested,
            )
            raise GatewayNotConfigured(
                f"Payment gateway '{requested}' is not enabled."
            )
        adapter_class = _adapter_class(requested)
        adapter = adapter_class()
        if currency and not adapter.supports_currency(currency):
            raise NoGatewayAvailable(
                f"{adapter.label} does not support {currency} payments."
            )
        adapter.ensure_configured()
        return adapter

    adapters = get_active_adapters(currency=currency, allowed_names=allowed_names)
    if not adapters:
        raise NoGatewayAvailable(
            f"No payment gateway is available for {currency or 'this currency'}."
        )
    return adapters[0]


def _seller_allowed_names(order):
    seller = getattr(order, "seller", None)
    if seller is None:
        product = getattr(order, "product", None)
        seller = getattr(product, "seller", None) if product is not None else None
    if seller is None:
        return None
    profile = getattr(seller, "profile", None)
    if profile is None:
        return None
    return getattr(profile, "enabled_gateways", None) or None


def get_active_gateways_for_order(order):
    return get_active_adapters(
        currency=getattr(order, "currency", None),
        allowed_names=_seller_allowed_names(order),
    )


def get_payment_adapter_for_order(order, gateway_name=None):
    return get_payment_adapter(
        currency=getattr(order, "currency", None),
        gateway_name=gateway_name,
        allowed_names=_seller_allowed_names(order),
    )
