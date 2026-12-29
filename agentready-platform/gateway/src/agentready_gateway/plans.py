"""What a paying organization may use, and until when. Every plan has every feature: only shops and people differ."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal


class Problem(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        self.status, self.code, self.message = status, code, message


PaidPlan = Literal["starter", "growth", "agency"]
GRACE = timedelta(days=7)  # a card that fails once does not close a shop's panel the same day


@dataclass(frozen=True)
class Plan:
    shops: int  # WooCommerce shops. Test shops are free.
    people: int


# One person, one shop: the shop after the first always needs a bigger, paid plan.
PLANS = {"trial": Plan(1, 10), "starter": Plan(1, 3), "growth": Plan(3, 10), "agency": Plan(25, 50)}


def state(org: dict[str, Any], now: datetime | None = None) -> str:
    """none (no plan, no limits), trial, active, late (a card payment failed, days of grace left) or ended."""
    plan, until, status = org.get("plan"), org.get("plan_until"), org.get("stripe_status")
    if plan is None or until is None:
        return "none"
    if status in ("active", "trialing", "past_due"):  # Stripe renews it: a late message must not close the panel
        until += GRACE
    if (now or datetime.now(UTC)) >= until:
        return "ended"
    return "trial" if plan == "trial" else "late" if status == "past_due" else "active"


def require_active(org: dict[str, Any]) -> None:
    if state(org) == "ended":
        raise Problem(402, "plan_ended", "Your plan has ended. Choose a plan to go on. Your data is still here.")


def shop_limit(org: dict[str, Any]) -> int | None:
    return PLANS[org["plan"]].shops if org.get("plan") else None


def people_limit(org: dict[str, Any]) -> int | None:
    return PLANS[org["plan"]].people if org.get("plan") else None
