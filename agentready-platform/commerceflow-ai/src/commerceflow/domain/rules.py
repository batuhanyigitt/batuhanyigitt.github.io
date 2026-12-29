"""Deterministic business rules. No LLM here.

Rules are cheap, fast, testable and explainable. Every flag carries a reason code, so an operator (and
later the LLM) can see *why* an order was flagged.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from commerceflow.domain.address import check_address, check_name
from commerceflow.domain.models import NormalizedOrder


class Route(StrEnum):
    FULFIL = "fulfil"                  # paid, nothing flagged: ship it
    HOLD = "hold"                      # paid but flagged: do not ship until a person approves
    AWAIT_PAYMENT = "await_payment"    # pending / on-hold
    PAYMENT_FAILED = "payment_failed"
    CLOSED = "closed"                  # completed, cancelled, refunded
    IGNORE = "ignore"                  # checkout drafts
    REVIEW = "review"                  # we don't know what to do -> human


class FlagCode(StrEnum):
    HIGH_VALUE = "HIGH_VALUE"
    COUNTRY_MISMATCH = "COUNTRY_MISMATCH"
    BULK_QUANTITY = "BULK_QUANTITY"
    TOTAL_MISMATCH = "TOTAL_MISMATCH"
    UNKNOWN_STATUS = "UNKNOWN_STATUS"
    UNSUPPORTED_CURRENCY = "UNSUPPORTED_CURRENCY"
    ADDRESS_CHECK = "ADDRESS_CHECK"
    NAME_CHECK = "NAME_CHECK"
    MANUAL_STOP = "MANUAL_STOP"        # a person stopped the order; no rule sets it


STATUS_ROUTES: dict[str, Route] = {
    "processing": Route.FULFIL,
    "pending": Route.AWAIT_PAYMENT,
    "on-hold": Route.AWAIT_PAYMENT,
    "failed": Route.PAYMENT_FAILED,
    "completed": Route.CLOSED,
    "cancelled": Route.CLOSED,
    "refunded": Route.CLOSED,
    "checkout-draft": Route.IGNORE,
}

# Flags only matter while we can still act on the order.
REVIEWABLE_ROUTES = frozenset({Route.FULFIL, Route.AWAIT_PAYMENT})


class RuleConfig(BaseModel):
    high_value_thresholds: dict[str, Decimal] = Field(default_factory=lambda: {
        "PLN": Decimal("2000"), "EUR": Decimal("500"), "USD": Decimal("500"),
        "GBP": Decimal("450"), "TRY": Decimal("20000"),
    })
    bulk_quantity_threshold: int = 10
    total_tolerance: Decimal = Decimal("0.01")


@dataclass(frozen=True)
class Flag:
    code: FlagCode
    detail: str

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code.value, "detail": self.detail}


@dataclass(frozen=True)
class RuleResult:
    route: Route
    flags: tuple[Flag, ...]
    needs_review: bool

    @property
    def codes(self) -> list[str]:
        return sorted(f.code.value for f in self.flags)

    def to_dict(self) -> dict[str, Any]:
        return {"route": self.route.value, "flags": [f.to_dict() for f in self.flags],
                "needs_review": self.needs_review}


def _rounding(order: NormalizedOrder, least: Decimal) -> Decimal:
    """WooCommerce rounds each amount it reports, so a long basket may be a few cents off its own total.

    Half of the smallest coin for each line, the delivery and the tax. A shop without decimals reports whole units.
    """
    exponent = order.total.as_tuple().exponent
    coin = Decimal(1).scaleb(max(-2, min(0, exponent))) if isinstance(exponent, int) else Decimal("0.01")
    return max(least, coin / 2 * (len(order.lines) + 2))


def evaluate(order: NormalizedOrder, config: RuleConfig | None = None) -> RuleResult:
    cfg = config or RuleConfig()
    flags: list[Flag] = []

    route = STATUS_ROUTES.get(order.status)
    if route is None:
        route = Route.REVIEW
        flags.append(Flag(FlagCode.UNKNOWN_STATUS, f"status '{order.status}' is not a known WooCommerce status"))

    threshold = cfg.high_value_thresholds.get(order.currency)
    if threshold is None:
        flags.append(Flag(FlagCode.UNSUPPORTED_CURRENCY, f"no high-value threshold configured for {order.currency}"))
    elif order.total >= threshold:
        flags.append(Flag(FlagCode.HIGH_VALUE, f"total {order.total} {order.currency} >= {threshold}"))

    if order.billing_country and order.shipping_country and order.billing_country != order.shipping_country:
        flags.append(Flag(FlagCode.COUNTRY_MISMATCH,
                          f"billing {order.billing_country} != shipping {order.shipping_country}"))

    bulk = [li for li in order.lines if li.quantity >= cfg.bulk_quantity_threshold]
    if bulk:
        detail = ", ".join(f"{li.sku} x{li.quantity}" for li in bulk)
        flags.append(Flag(FlagCode.BULK_QUANTITY, f"quantity >= {cfg.bulk_quantity_threshold}: {detail}"))

    expected_total = order.lines_total + order.fees_total + order.shipping_total + order.tax_total
    if abs(expected_total - order.total) > _rounding(order, cfg.total_tolerance):
        flags.append(Flag(FlagCode.TOTAL_MISMATCH,
                          f"lines+fees+shipping+tax = {expected_total} but total = {order.total}"))

    if order.delivery is not None:  # a cancelled order too: its page still says what was wrong with it
        # Only the reasons: a flag goes into notes and to the AI, the address must not.
        if reasons := check_address(order.delivery):
            flags.append(Flag(FlagCode.ADDRESS_CHECK, ", ".join(reasons)))
        if check_name(order.delivery.name) or check_name(order.customer.name):
            flags.append(Flag(FlagCode.NAME_CHECK, "name_random"))

    needs_review = route == Route.REVIEW or (bool(flags) and route in REVIEWABLE_ROUTES)
    if needs_review and route == Route.FULFIL:
        # A flagged, paid order is never "ready to ship": it waits for the review decision.
        route = Route.HOLD
    return RuleResult(route=route, flags=tuple(flags), needs_review=needs_review)
