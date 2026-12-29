"""The plan page and Stripe. Cards, invoices and cancellations stay on Stripe's own pages.

Stripe tells about a payment with a webhook. The message is only a hint to look: what an organization may use always
comes from the subscription read back from Stripe, so a late, repeated or reordered message cannot do harm.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Path, Request
from fastapi.concurrency import run_in_threadpool

from . import plans
from .common import MAX_ID, Problem, User, db
from .contribution import Snapshot

LOG = logging.getLogger("agentready.billing")
router = APIRouter()
OrgId = Annotated[int, Path(gt=0, le=MAX_ID)]
PAID = ("starter", "growth", "agency")
TOLERANCE_S = 300


def _unreachable() -> Problem:
    return Problem(502, "stripe", "Stripe did not answer. Nothing was charged. Try again in a moment.")


class PlanInput(Snapshot):
    plan: plans.PaidPlan


def signed(payload: bytes, header: str, secret: str, now: float | None = None) -> bool:
    """Stripe-Signature: t=<unix time>,v1=<HMAC-SHA256 of "time.payload">. There can be several v1 values."""
    parts = [part.partition("=")[::2] for part in header.split(",")]
    stamp = next((value for name, value in parts if name.strip() == "t"), "")
    if not (secret and stamp.isascii() and stamp.isdigit() and len(stamp) < 12):
        return False
    if abs((time.time() if now is None else now) - int(stamp)) > TOLERANCE_S:
        return False
    expected = hmac.new(secret.encode(), stamp.encode() + b"." + payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected.encode(), value.strip().encode())
               for name, value in parts if name.strip() == "v1")


class Stripe:
    """The four calls this product needs, over plain HTTPS."""

    API = "https://api.stripe.com/v1"
    VERSION = "2025-03-31.basil"  # from here on the paid period is on the subscription item

    def __init__(self, key: str, webhook_secret: str, prices: Mapping[str, str], *, api: str = API,
                 transport: httpx.BaseTransport | None = None) -> None:
        self.webhook_secret, self.prices, self.api = webhook_secret, dict(prices), api
        self._http = httpx.Client(headers={"Authorization": f"Bearer {key}", "Stripe-Version": self.VERSION},
                                  timeout=20, transport=transport)
        self._shown: tuple[float, dict[str, dict[str, Any]]] = (0.0, {})

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Stripe | None:
        prices = {plan: env.get(f"STRIPE_PRICE_{plan.upper()}", "").strip() for plan in PAID}
        prices = {plan: price for plan, price in prices.items() if price}
        key, secret = env.get("STRIPE_SECRET_KEY", "").strip(), env.get("STRIPE_WEBHOOK_SECRET", "").strip()
        if not (key and secret and prices):
            if key or secret or prices:
                LOG.warning("Card payment is off: it needs STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET and a price")
            return None
        return cls(key, secret, prices, api=env.get("STRIPE_API_BASE") or cls.API)

    def close(self) -> None:
        self._http.close()

    def _call(self, method: str, path: str, fields: dict[str, str] | None = None, again: str = "") -> dict[str, Any]:
        try:
            response = self._http.request(method, f"{self.api}/{path}", data=fields,
                                          headers={"Idempotency-Key": again} if again else None)
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            LOG.warning("Stripe %s: %s", path.split("/")[0], type(exc).__name__)
            raise _unreachable() from None
        if response.status_code != 200 or not isinstance(body, dict):
            error = body.get("error", {}) if isinstance(body, dict) else {}
            LOG.warning("Stripe %s: status %s, code %s, parameter %s", path.split("/")[0], response.status_code,
                        error.get("code"), error.get("param"))
            raise _unreachable()
        return body

    def shown_prices(self) -> dict[str, dict[str, Any]]:
        """What Stripe will charge, so that the plan page can never show another price."""
        read, prices = self._shown
        if not prices or time.monotonic() - read > 600:
            prices = {}
            for plan, price_id in self.prices.items():
                price = self._call("GET", f"prices/{price_id}")
                prices[plan] = {"amount": price["unit_amount"], "currency": price["currency"].upper(),
                                "interval": price["recurring"]["interval"],
                                "tax": price.get("tax_behavior", "unspecified")}
            self._shown = (time.monotonic(), prices)
        return prices

    def checkout(self, org: dict[str, Any], plan: str, email: str, back: str) -> str:
        fields = {
            "mode": "subscription", "line_items[0][price]": self.prices[plan], "line_items[0][quantity]": "1",
            "client_reference_id": str(org["id"]), "subscription_data[metadata][organization]": str(org["id"]),
            "success_url": f"{back}/plan?paid=1", "cancel_url": f"{back}/plan",
            "billing_address_collection": "required", "tax_id_collection[enabled]": "true",
        }
        if org["stripe_customer"]:
            fields |= {"customer": org["stripe_customer"], "customer_update[name]": "auto",
                       "customer_update[address]": "auto"}
        else:
            fields["customer_email"] = email
        return str(self._call("POST", "checkout/sessions", fields)["url"])

    def portal(self, customer: str, back: str) -> str:
        return str(self._call("POST", "billing_portal/sessions", {"customer": customer,
                                                                 "return_url": f"{back}/plan"})["url"])

    def subscription(self, subscription_id: str) -> dict[str, Any]:
        return self._call("GET", f"subscriptions/{subscription_id}")

    def plan_of(self, subscription: dict[str, Any]) -> tuple[str, datetime] | None:
        """The plan and the end of the time it is good for, or None for a price that is not one of ours."""
        item = subscription["items"]["data"][0]
        plan = next((name for name, price in self.prices.items() if price == item["price"]["id"]), None)
        if plan is None:
            return None
        until = datetime.fromtimestamp(item["current_period_end"], UTC)
        if subscription["status"] == "past_due":
            # The new period has begun without money. The grace days count from its first day.
            until = datetime.fromtimestamp(item["current_period_start"], UTC)
        elif subscription["status"] not in ("active", "trialing"):
            ended = subscription.get("ended_at") or subscription.get("canceled_at") or int(time.time())
            until = min(until, datetime.fromtimestamp(ended, UTC))
        return plan, until


def _organization(request: Request, user: dict[str, Any], org_id: int) -> dict[str, Any]:
    mine = next((org for org in db(request).memberships(user["id"]) if org["id"] == org_id), None)
    org = db(request).organization(org_id) if mine else None
    if mine is None or org is None:
        raise Problem(404, "not_found", "Not found.")
    if mine["role"] != "owner":
        raise Problem(403, "forbidden", "Only an owner can see and change the plan.")
    return org


def _stripe(request: Request) -> Stripe:
    found: Stripe | None = request.app.state.stripe
    if found is None or not request.app.state.mailer.public_url:
        raise Problem(409, "no_cards", "Card payment is not set up here. Write to us and we turn your plan on.")
    return found


@router.get("/organizations/{org_id}/plan")
def show(org_id: OrgId, request: Request, user: User) -> dict[str, Any]:
    org = _organization(request, user, org_id)
    stripe: Stripe | None = request.app.state.stripe
    try:
        prices = stripe.shown_prices() if stripe else {}
    except Problem:
        prices = {}
    return {
        "plan": org["plan"], "state": plans.state(org), "until": org["plan_until"],
        "shops": org["shops"], "people": org["people"], "contact": request.app.state.sales_email,
        "subscribed": bool(org["stripe_status"]), "cards": bool(prices),
        "choices": [{"plan": name, "shops": plans.PLANS[name].shops, "people": plans.PLANS[name].people,
                     "price": prices.get(name)} for name in PAID],
    }


@router.post("/organizations/{org_id}/plan/checkout")
def checkout(org_id: OrgId, body: PlanInput, request: Request, user: User) -> dict[str, str]:
    org, stripe = _organization(request, user, org_id), _stripe(request)
    if body.plan not in stripe.prices:
        raise Problem(409, "no_cards", "Card payment is not set up here. Write to us and we turn your plan on.")
    if org["stripe_status"] and plans.state(org) != "ended":
        # A second subscription would charge twice.
        raise Problem(409, "has_subscription", "You already have a subscription. Change it under Manage payment.")
    limit = plans.PLANS[body.plan]
    if org["shops"] > limit.shops or org["people"] > limit.people:
        raise Problem(409, "plan_too_small", "This plan is too small for your shops or people. Choose a bigger one.")
    url = stripe.checkout(org, body.plan, user["email"], request.app.state.mailer.public_url)
    db(request).record("plan.checkout_opened", user_id=user["id"], organization_id=org_id, details={"plan": body.plan})
    return {"url": url}


@router.post("/organizations/{org_id}/plan/portal")
def portal(org_id: OrgId, request: Request, user: User) -> dict[str, str]:
    org, stripe = _organization(request, user, org_id), _stripe(request)
    if not org["stripe_customer"]:
        raise Problem(409, "no_subscription", "There is no card payment yet.")
    return {"url": stripe.portal(org["stripe_customer"], request.app.state.mailer.public_url)}


def _apply(request: Request, stripe: Stripe, subscription_id: str, reference: str) -> str:
    subscription = stripe.subscription(subscription_id)
    number = str(subscription.get("metadata", {}).get("organization") or reference)
    org = db(request).organization(int(number)) if number.isascii() and number.isdigit() and len(number) < 19 else None
    known = stripe.plan_of(subscription)
    if org is None or known is None:
        LOG.warning("Stripe subscription without one of our organizations or prices")
        return "ignored"
    if org["stripe_subscription"] not in (None, subscription["id"]) and subscription["status"] == "canceled":
        return "ignored"  # the end of an earlier subscription must not close the new one
    plan, until = known
    db(request).set_plan(org["id"], plan, until, customer=subscription["customer"], subscription=subscription["id"],
                         status=subscription["status"])
    db(request).record("plan.changed", organization_id=org["id"],
                       details={"plan": plan, "until": until.date().isoformat(), "status": subscription["status"]})
    return "applied"


@router.post("/webhooks/stripe")
async def webhook(request: Request) -> dict[str, str]:
    stripe: Stripe | None = request.app.state.stripe
    payload = await request.body()
    if stripe is None or not signed(payload, request.headers.get("stripe-signature", ""), stripe.webhook_secret):
        raise Problem(400, "bad_signature", "The signature is not valid.")
    try:
        event = json.loads(payload)
        kind, item = str(event["type"]), event["data"]["object"]
        if kind == "checkout.session.completed":
            subscription, reference = item.get("subscription"), str(item.get("client_reference_id") or "")
        elif kind.startswith("customer.subscription."):
            subscription, reference = item["id"], ""
        else:
            return {"status": "ignored"}
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Problem(400, "bad_event", "The message is not readable.") from None
    if not subscription:
        return {"status": "ignored"}
    # An error here makes Stripe send the message again later.
    return {"status": await run_in_threadpool(_apply, request, stripe, str(subscription), reference)}
