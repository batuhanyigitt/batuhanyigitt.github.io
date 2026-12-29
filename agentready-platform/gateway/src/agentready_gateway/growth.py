"""What to sell next: sales of now and before, products bought together, new products and the most an ad may cost.

Plain calculations over the same orders and costs as the profit page. Amounts are net integer grosz unless a name says
gross. Nothing here guesses a market: prices of new products and fees of marketplaces are typed by the owner.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from datetime import datetime, timedelta
from fractions import Fraction
from itertools import combinations
from math import ceil
from typing import Any, Literal

from pydantic import Field, field_validator

from . import connector
from .advice import sold_products
from .contribution import Money, Snapshot
from .insights import net_amount
from .profit import WARSAW, product_lines

MAX_IDEAS = 50
BLOCK_HOURS = 3
ENOUGH_ORDERS = 30  # fewer orders say nothing about a usual day
TARGET_PERCENT = 20
THIN_PERCENT = 15


def _whole(value: Fraction) -> int:
    return int(value + Fraction(1, 2)) if value >= 0 else -int(-value + Fraction(1, 2))


def _at(payload: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(payload["occurred_at"])


# --- sales now and before -------------------------------------------------------------------------------------------

def _state(now: int, before: int) -> str:
    """A small change can be chance, so it counts only when it is large for the number of pieces."""
    if not before:
        return "new" if now else "steady"
    if not now:
        return "stopped" if before >= 3 else "steady"
    change = now - before
    if abs(change) * 4 < before or change * change < 2 * (now + before):
        return "steady"
    return "growing" if change > 0 else "falling"


def _earned(orders: Iterable[dict[str, Any]]) -> Counter[str]:
    earned: Counter[str] = Counter()
    for order in orders:
        for line, _, profit in product_lines(order):
            earned[line["sku"]] += profit
    return earned


def _returned(payloads: list[dict[str, Any]]) -> dict[str, tuple[int, int]]:
    """Pieces sent back and pieces sold, for each product."""
    back: Counter[str] = Counter()
    sold: Counter[str] = Counter()
    for payload in payloads:
        skus = {line["line_id"]: line["sku"] for line in payload["lines"]}
        for line in payload["lines"]:
            sold[line["sku"]] += line["qty"]
            if payload["status"] == "refunded":
                back[line["sku"]] += line["qty"]
        if payload["status"] != "refunded":
            for refund in payload["refunds"]:
                if refund["line_id"] in skus:
                    back[skus[refund["line_id"]]] += refund["qty"]
    return {sku: (min(back[sku], qty), qty) for sku, qty in sold.items()}


def sales_check(payloads: list[dict[str, Any]], orders: list[dict[str, Any]], stock: dict[str, int | None],
                now: datetime) -> dict[str, Any]:
    """The last days next to the same number of days before: 30, or fewer in a shop with a shorter history."""
    first = min((_at(payload) for payload in payloads), default=now)
    days = min(30, ((now - first).days + 1) // 2)
    if days < 7:
        return {"days": None, "products": [], "totals": None}
    middle, start = now - timedelta(days=days), now - timedelta(days=2 * days)
    recent = [payload for payload in payloads if _at(payload) >= middle]
    older = [payload for payload in payloads if start <= _at(payload) < middle]
    counted = {"now": [order for order in orders if datetime.fromisoformat(order["order_date"]) >= middle],
               "before": [order for order in orders
                          if start <= datetime.fromisoformat(order["order_date"]) < middle]}
    totals = {side: {"orders": len(found), "sales": sum(order["net_revenue"] for order in found),
                     "profit": sum(order["contribution"] for order in found)} for side, found in counted.items()}
    sold, sold_before = sold_products(recent), sold_products(older)
    earned, returned = {side: _earned(found) for side, found in counted.items()}, _returned(recent)
    rows = []
    for sku in sold.keys() | sold_before.keys():
        new, old = sold.get(sku), sold_before.get(sku)
        pieces, pieces_before = new["qty"] if new else 0, old["qty"] if old else 0
        back, out = returned.get(sku, (0, 0))
        rows.append({"sku": sku, "label": (new or old or {}).get("label", ""), "sold": pieces, "before": pieces_before,
                     "state": _state(pieces, pieces_before), "profit": earned["now"][sku],
                     "profit_before": earned["before"][sku], "stock": stock.get(sku), "returned": back,
                     "returned_percent": back * 100 // out if out else 0,
                     "many_returns": back >= 3 and back * 10 >= out})
    order = ["stopped", "falling", "growing", "new", "steady"]
    rows.sort(key=lambda row: (order.index(row["state"]), -abs(row["sold"] - row["before"]), row["sku"]))
    return {"days": days, "products": rows, "totals": totals}


def shopping_hours(payloads: list[dict[str, Any]], now: datetime) -> dict[str, Any] | None:
    """Orders by weekday and time of day in Poland, over whole weeks, so that every weekday counts equally often."""
    first = min((_at(payload) for payload in payloads), default=now)
    weeks = min(12, (now - first).days // 7)
    if not weeks:
        return None
    start = now - timedelta(weeks=weeks)
    cells = [[0] * (24 // BLOCK_HOURS) for _ in range(7)]
    for payload in payloads:
        at = _at(payload)
        if at > start:
            local = at.astimezone(WARSAW)
            cells[local.weekday()][local.hour // BLOCK_HOURS] += 1
    days = [sum(row) for row in cells]
    blocks = [sum(column) for column in zip(*cells, strict=True)]
    total = sum(days)
    return {"weeks": weeks, "orders": total, "enough": total >= ENOUGH_ORDERS, "cells": cells, "days": days,
            "blocks": blocks, "hours": BLOCK_HOURS, "best_day": days.index(max(days)),
            "quiet_day": days.index(min(days)), "best_block": blocks.index(max(blocks))}


# --- products bought together ---------------------------------------------------------------------------------------

def together(payloads: list[dict[str, Any]], plan: dict[str, Any], report: dict[str, Any],
             costs: connector.OrderCosts, discount: int) -> dict[str, Any]:
    """Pairs from real baskets, and what is left when both are sold as a set. A set is sent in one parcel."""
    baskets = [{line["sku"] for line in payload["lines"]} for payload in payloads if payload["status"] != "refunded"]
    single = Counter(sku for basket in baskets for sku in basket)
    pairs = Counter(pair for basket in baskets for pair in combinations(sorted(basket), 2))
    known = {row["sku"]: row for row in plan["products"]}
    vat = plan["vat"]
    parcel = max(0, ceil(Fraction(report["carrier"] + report["packaging"] - report["shipping_collected"],
                                  report["orders"]))) if report["orders"] else costs.carrier + costs.packaging

    def left(gross: int, goods: int) -> int:
        return net_amount(gross, vat * 100) - goods - parcel - _whole(Fraction(gross * costs.payment_bps, 10_000))

    rows: list[dict[str, Any]] = []
    for pair, times in sorted(pairs.items(), key=lambda item: (-item[1], item[0])):
        if times < 2 or len(rows) == 12:
            break
        # The rarer product says more: "7 of the 9 orders with filters also had a dripper".
        one, two = (known.get(sku) for sku in sorted(pair, key=lambda sku: (single[sku], sku)))
        if not one or not two:
            continue
        row = {"products": [{key: item[key] for key in ("sku", "label", "price")} for item in (one, two)],
               "times": times, "orders": single[one["sku"]], "price": one["price"] + two["price"],
               "offer": None, "left": None, "lowest": None, "more": None}
        if one["cost"] and two["cost"]:
            goods = one["cost"] + two["cost"]
            offer = row["price"] * (100 - discount) // 100
            share = 1 - Fraction(costs.payment_bps, 10_000) * Fraction(100 + vat, 100)
            better = max((one, two), key=lambda item: left(item["price"], item["cost"]))
            row |= {"offer": offer, "left": left(offer, goods),
                    "lowest": ceil(Fraction(goods + parcel) / share * Fraction(100 + vat, 100)) if share > 0 else None,
                    "more": left(offer, goods) - left(better["price"], better["cost"]), "better": better["label"]
                    or better["sku"]}
        rows.append(row)
    return {"pairs": rows, "baskets": len(baskets), "parcel": parcel, "discount": discount,
            "several": sum(len(basket) > 1 for basket in baskets)}


# --- ads for a product ----------------------------------------------------------------------------------------------

def ads(plan: dict[str, Any], costs: connector.OrderCosts, *, click: int, buyers_bps: int,
        budget: int) -> dict[str, Any]:
    """What an ad may cost. `click` is the price of one click, `buyers_bps` the share of visitors who buy."""
    per_sale = ceil(Fraction(click * 10_000, buyers_bps))
    sales = budget // per_sale if per_sale else 0
    rows = []
    for row in plan["products"]:
        if not row["cost"] or not row["price"]:
            continue
        left = (net_amount(row["price"], plan["vat"] * 100) - row["cost"] - plan["overhead"]
                - _whole(Fraction(row["price"] * costs.payment_bps, 10_000)))
        rows.append({"sku": row["sku"], "label": row["label"], "price": row["price"], "left": left,
                     "most_per_click": max(0, left * buyers_bps // 10_000), "after_ads": left - per_sale,
                     "budget_result": sales * left - budget, "stock": row["stock"],
                     "state": "never" if left <= 0 else "loss" if left < per_sale else "good"})
    rows.sort(key=lambda row: (-row["left"], row["sku"]))
    return {"per_sale": per_sale, "sales": sales, "products": rows[:200], "click": click, "buyers_bps": buyers_bps,
            "budget": budget, "vat": plan["vat"]}


# --- a product the shop does not sell yet ---------------------------------------------------------------------------

class ProductCheck(Snapshot):
    """Typed by the owner. Purchase, delivery, packaging and ads without VAT, prices for shoppers with VAT."""
    name: str = Field(min_length=1, max_length=120, pattern=r"\S")
    cost: int = Field(gt=0, le=99_999_999)
    price: int = Field(gt=0, le=99_999_999)
    vat: Literal[0, 5, 8, 23] = 23
    delivery: int = Field(default=0, ge=0, le=9_999_999)
    delivery_paid: int = Field(default=0, ge=0, le=9_999_999)  # with VAT
    packaging: int = Field(default=0, ge=0, le=9_999_999)
    payment_bps: int = Field(default=0, ge=0, le=5_000)
    returns_percent: int = Field(default=0, ge=0, le=90)
    quantity: int = Field(default=20, ge=1, le=100_000)
    ads: Money = 0
    buyers_bps: int = Field(default=200, ge=1, le=10_000)
    allegro_bps: int | None = Field(default=None, ge=0, le=9_000)
    amazon_bps: int | None = Field(default=None, ge=0, le=9_000)

    @field_validator("name")
    @classmethod
    def clean(cls, value: str) -> str:
        return " ".join(value.split())


def _channel(idea: ProductCheck, kind: str, fee_bps: int) -> dict[str, Any]:
    """One piece sold in one place, one cost at a time. A returned piece goes back on the shelf: its price and delivery
    are paid back, and the delivery, packaging and fee of that parcel are lost."""
    vat = Fraction(100 + idea.vat, 100)
    net, delivery_paid = net_amount(idea.price, idea.vat * 100), net_amount(idea.delivery_paid, idea.vat * 100)
    fee, back = Fraction(fee_bps, 10_000), Fraction(idea.returns_percent, 100)
    steps = {"price": net, "delivery_paid": delivery_paid, "goods": -idea.cost, "delivery": -idea.delivery,
             "packaging": -idea.packaging, "fee": -_whole((idea.price + idea.delivery_paid) * fee),
             "returns": -max(0, _whole((net + delivery_paid - idea.cost) * back))}
    left = sum(steps.values())

    def price_for(margin: int) -> int | None:
        share = (1 - back) / vat - fee - Fraction(margin, 100) / vat
        needed = (idea.cost * (1 - back) + idea.delivery + idea.packaging - (1 - back) * delivery_paid
                  + fee * idea.delivery_paid)
        return max(1, ceil(needed / share)) if share > 0 else None

    margin = Fraction(left * 100, net) if net else Fraction(-100)
    spent = idea.quantity * idea.cost + idea.ads
    result = idea.quantity * left - idea.ads
    needed = ceil(Fraction(spent, left + idea.cost)) if left + idea.cost > 0 else None
    return {"kind": kind, "steps": steps, "left": left, "margin_percent": round(float(margin), 1),
            "lowest_price": price_for(0), "target_price": price_for(TARGET_PERCENT),
            "most_ads": max(0, idea.quantity * left), "most_per_sale": max(0, left),
            "most_per_click": max(0, left * idea.buyers_bps // 10_000), "result": result,
            "pieces_back": needed if needed is not None and needed <= idea.quantity else None,
            "pieces_ads": ceil(Fraction(idea.ads, left)) if left > 0 and idea.ads else 0,
            "state": "loss" if left <= 0 else "ads" if result <= 0 else "thin" if margin < THIN_PERCENT else "good"}


def check_product(idea: ProductCheck) -> dict[str, Any]:
    channels = [_channel(idea, "own", idea.payment_bps)]
    for kind, fee in (("allegro", idea.allegro_bps), ("amazon", idea.amazon_bps)):
        if fee is not None:
            channels.append(_channel(idea, kind, fee))
    best = max(channels, key=lambda channel: channel["left"])
    return {"channels": channels, "best": best["kind"], "spend": idea.quantity * idea.cost + idea.ads,
            "stock_cost": idea.quantity * idea.cost, "target_percent": TARGET_PERCENT}


def usual_costs(report: dict[str, Any], payloads: list[dict[str, Any]], costs: connector.OrderCosts) -> dict[str, int]:
    """What this shop pays and what its shoppers pay now: the first values in the form for a new product."""
    back = sold = 0
    for returned, out in _returned(payloads).values():
        back, sold = back + returned, sold + out
    paid = report["shipping_collected"] // report["orders"] if report["orders"] else 0
    return {"delivery": costs.carrier, "packaging": costs.packaging, "payment_bps": costs.payment_bps,
            "delivery_paid": (paid * 123 + 50) // 100,
            "returns_percent": min(90, round(back * 100 / sold)) if sold else 0}


def finder_facts(check: dict[str, Any], plan: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    """What a hosted model may see to suggest products: names, prices and pieces sold. No order and no profit."""
    prices = sorted(row["price"] for row in plan["products"] if row["price"])
    name = {row["sku"]: row["label"] or row["sku"] for row in plan["products"]}
    price = {row["sku"]: row["price"] for row in plan["products"]}

    def zloty(value: int) -> str:
        return f"{value / 100:.2f} PLN"

    changed: dict[str, list[str]] = {"growing": [], "falling": []}
    for row in check["products"]:
        state = "falling" if row["state"] == "stopped" else row["state"]
        if state in changed:
            changed[state].append(row["label"] or row["sku"])
    best = sorted(report["products"], key=lambda row: -row["sold"])[:12]
    return {"best_sellers_in_the_last_30_days": [
                {"product": row["label"] or row["sku"], "pieces_sold": row["sold"],
                 "price_with_vat": zloty(price.get(row["sku"], 0))} for row in best],
            "all_products": list(name.values())[:80], "growing": changed["growing"][:10],
            "falling": changed["falling"][:10],
            "prices_with_vat": {"lowest": zloty(prices[0]), "usual": zloty(prices[len(prices) // 2]),
                                "highest": zloty(prices[-1])} if prices else None}
