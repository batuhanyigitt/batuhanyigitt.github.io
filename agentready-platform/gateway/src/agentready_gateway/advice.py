"""What to do next: prices, stock, the monthly goal, campaign results and open problems.

Plain calculations over the same orders and costs as the profit page. Amounts are net integer grosz unless a name says
gross. Days are calendar days in Poland.
"""
from __future__ import annotations

from calendar import monthrange
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from fractions import Fraction
from math import ceil
from typing import Any

from . import connector
from .insights import CatalogDay, net_amount
from .profit import WARSAW

SOON_DAYS = 14
SELL_DAYS = 30


def today(now: datetime | None = None) -> date:
    return (now or datetime.now(UTC)).astimezone(WARSAW).date()


def day_start(day: date) -> datetime:
    return datetime.combine(day, time(), WARSAW)


def order_day(order: dict[str, Any]) -> date:
    return datetime.fromisoformat(order["order_date"]).astimezone(WARSAW).date()


def window(orders: Iterable[dict[str, Any]], first: date, last: date) -> dict[str, int]:
    """Totals of calculated orders from `first` to `last`, both included."""
    found = [order for order in orders if first <= order_day(order) <= last]
    return {"orders": len(found), "revenue": sum(order["net_revenue"] for order in found),
            "profit": sum(order["contribution"] for order in found)}


# --- costs that belong to no order ----------------------------------------------------------------------------------

def other_costs(expenses: list[dict[str, Any]], first: date, last: date) -> dict[str, Any]:
    """A monthly cost counts for each of its days in the period, a single payment on its own day."""
    items = []
    for expense in expenses:
        end = min(last, expense["ends"] or last)
        day = max(first, expense["starts"])
        if not expense["monthly"]:
            amount = expense["amount"] if first <= expense["starts"] <= last else 0
        else:
            share = Fraction(0)
            while day <= end:
                length = monthrange(day.year, day.month)[1]
                until = min(end, day.replace(day=length))
                share += Fraction(expense["amount"] * ((until - day).days + 1), length)
                day = until + timedelta(days=1)
            amount = int(share + Fraction(1, 2))
        if amount:
            items.append({"name": expense["name"], "category": expense["category"], "amount": amount})
    items.sort(key=lambda item: -item["amount"])
    return {"total": sum(item["amount"] for item in items),
            "ads": sum(item["amount"] for item in items if item["category"] == "ads"), "items": items}


def month(orders: list[dict[str, Any]], expenses: list[dict[str, Any]], goal: int | None, day: date) -> dict[str, Any]:
    """This calendar month up to `day`, against the goal."""
    first, length = day.replace(day=1), monthrange(day.year, day.month)[1]
    so_far = window(orders, first, day)
    profit = so_far["profit"] - other_costs(expenses, first, day)["total"]
    left = length - day.day
    return {
        "first": first, "day": day.day, "days": length, "days_left": left, **so_far, "profit": profit, "goal": goal,
        "percent": max(0, profit * 100 // goal) if goal else None,
        "expected": goal * day.day // length if goal else None,
        # Costs of the days that are left are still to come, so they count here too.
        "needed_per_day": max(0, ceil(Fraction(
            goal - profit + other_costs(expenses, day + timedelta(days=1), day.replace(day=length))["total"], left)))
        if goal and left else None}


# --- prices and stock -----------------------------------------------------------------------------------------------

def sold_products(payloads: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    sold: dict[str, dict[str, Any]] = {}
    for payload in payloads:
        if payload["status"] == "refunded":
            continue
        back: dict[str, int] = {}
        for refund in payload["refunds"]:
            back[refund["line_id"]] = back.get(refund["line_id"], 0) + refund["qty"]
        for line in payload["lines"]:
            row = sold.setdefault(line["sku"], {"qty": 0, "gross_qty": 0, "sales": 0, "label": "", "cost": None})
            row["qty"] += max(0, line["qty"] - back.get(line["line_id"], 0))
            row["gross_qty"] += line["qty"]
            row["sales"] += line["net_sales"]
            row["label"] = row["label"] or line.get("label", "")
            if row["cost"] is None:  # the newest order comes first
                row["cost"] = line.get("unit_cost")
    return sold


def shelf_price(net: int, vat: int) -> int:
    """The price on the label. Several prices with VAT can give the same net price: shops use round ones."""
    exact = (net * (100 + vat) + 50) // 100
    same = [price for price in (exact - 1, exact, exact + 1) if price > 0 and net_amount(price, vat * 100) == net]
    return min(same or [exact], key=lambda price: (price % 100 not in (0, 99), price % 10 not in (0, 9),
                                                   abs(price - exact)))


def product_plan(payloads: list[dict[str, Any]], report: dict[str, Any], catalog: list[CatalogDay],
                 costs: dict[str, int], order_costs: connector.OrderCosts, *, margin: int, cover: int, vat: int,
                 now: datetime) -> dict[str, Any]:
    """`payloads` and `report` hold the last 30 days, `costs` the current purchase cost of each product.

    The lowest price without a loss pays for the product, its share of delivery and packaging that shoppers did not pay,
    and the payment fee on the price with VAT.
    """
    latest = max(catalog, key=lambda snapshot: snapshot.day).items if catalog else {}
    sold = sold_products(payloads)
    pieces = report["pieces"]
    unpaid = report["carrier"] + report["packaging"] - report["shipping_collected"]
    overhead = max(0, ceil(Fraction(unpaid, pieces))) if pieces else 0
    fee = Fraction(order_costs.payment_bps, 10_000) * Fraction(100 + vat, 100)
    first = min((datetime.fromisoformat(payload["occurred_at"]) for payload in payloads), default=now)
    days = min(SELL_DAYS, max(7, (now - first).days + 1))

    def gross_for(cost: int, share: int) -> int | None:
        left = 1 - fee - Fraction(share, 100)
        return ceil(Fraction(cost + overhead) / left * Fraction(100 + vat, 100)) if left > 0 else None

    earned = {row["sku"]: row["profit"] for row in report["products"]}
    rows: list[dict[str, Any]] = []
    for sku in latest.keys() | sold.keys():
        item, sales = latest.get(sku), sold.get(sku)
        cost = costs.get(sku) or (sales["cost"] if sales else None)
        price = item.net_unit_price if item else sales["sales"] // sales["gross_qty"] if sales else 0
        gross = shelf_price(price, vat)
        stock = item.stock if item else None
        qty = sales["qty"] if sales else 0
        lowest = gross_for(cost, 0) if cost else None
        target = gross_for(cost, margin) if cost else None
        left = None if stock is None or not qty else stock * days // qty
        rows.append({
            "sku": sku, "label": (item.label if item else "") or (sales["label"] if sales else ""), "price": gross,
            "listed": item is not None, "cost": cost, "lowest_price": lowest, "target_price": target,
            "price_state": "no_cost" if lowest is None else "loss" if gross < lowest
            else "low" if target is None or gross < target else "good",
            "earned": earned.get(sku), "sold": qty, "stock": stock, "days_left": left,
            "stock_state": "untracked" if stock is None else ("idle" if stock else "empty") if not qty
            else "out" if not stock else "soon" if left is not None and left <= SOON_DAYS else "good",
            "order_more": max(0, ceil(Fraction(qty * cover, days)) - stock) if stock is not None else None,
            "tied_up": stock * cost if stock and cost else None})
    urgent = {"loss": 0, "low": 1, "no_cost": 2, "good": 3}
    rows.sort(key=lambda row: (urgent[row["price_state"]], -row["sold"], row["sku"]))
    return {"days": days, "overhead": overhead, "margin": margin, "cover": cover, "vat": vat, "products": rows[:500],
            "more_products": max(0, len(rows) - 500), "catalog": bool(catalog),
            "tied_up": sum(row["tied_up"] or 0 for row in rows),
            "idle": sum(row["tied_up"] or 0 for row in rows if row["stock_state"] == "idle")}


# --- campaigns that really ran --------------------------------------------------------------------------------------

def campaign_status(campaign: dict[str, Any], day: date) -> str:
    return "planned" if day < campaign["starts"] else "running" if day <= campaign["ends"] else "finished"


def campaign_result(orders: list[dict[str, Any]], campaign: dict[str, Any], day: date,
                    known_from: date) -> dict[str, Any] | None:
    """The campaign days so far against the same number of days right before. None when those days are not known."""
    if day < campaign["starts"]:
        return None
    last = min(day, campaign["ends"])
    length = (last - campaign["starts"]).days + 1
    first = campaign["starts"] - timedelta(days=length)
    if first < known_from:
        return None
    before = window(orders, first, campaign["starts"] - timedelta(days=1))
    during = window(orders, campaign["starts"], last)
    return {"days": length, "last": last.isoformat(), "before": before, "during": during,
            "change": during["profit"] - before["profit"] - campaign["ad_spend"],
            "comparable": before["orders"] > 0}


# --- what needs attention -------------------------------------------------------------------------------------------

def attention(plan: dict[str, Any], report: dict[str, Any], week: dict[str, int], goal: dict[str, Any],
              campaigns: list[dict[str, Any]], last_order: datetime | None, *, connected: bool,
              now: datetime, sales: Iterable[dict[str, Any]] = ()) -> list[dict[str, Any]]:
    """Open problems, the most expensive kind first. The page writes the sentence for each kind."""
    def names(rows: list[dict[str, Any]]) -> list[str]:
        return [row["label"] or row["sku"] for row in rows[:3]]

    products, found = plan["products"], []
    losing = [row for row in report["products"] if row["profit"] < 0]
    if losing:
        found.append({"kind": "losing_products", "count": len(losing), "names": names(losing[::-1]),
                      "amount": -sum(row["profit"] for row in losing)})
    if week["losing"]:
        found.append({"kind": "losing_orders", "count": week["losing"], "amount": week["loss"]})
    out = [row for row in products if row["stock_state"] == "out"]
    if out:
        found.append({"kind": "out_of_stock", "count": len(out), "names": names(out)})
    soon = [row for row in products if row["stock_state"] == "soon"]
    if soon:
        soon.sort(key=lambda row: row["days_left"])
        found.append({"kind": "stock_soon", "count": len(soon), "names": names(soon), "days": soon[0]["days_left"]})
    # A product without stock cannot sell: that is already said above.
    weaker = [row for row in sales if row["state"] in ("stopped", "falling") and row["stock"] != 0]
    if weaker:
        found.append({"kind": "falling_sales", "count": len(weaker), "names": names(weaker)})
    if goal["goal"] and goal["profit"] < goal["expected"]:
        found.append({"kind": "goal", "amount": goal["needed_per_day"] or goal["goal"] - goal["profit"],
                      "days": goal["days_left"]})
    for campaign in campaigns:
        result = campaign["result"]
        recent = campaign["ends"] >= today(now) - timedelta(days=14)
        if result and result["comparable"] and result["change"] < 0 and recent:
            found.append({"kind": "campaign", "names": [campaign["name"]], "amount": -result["change"]})
    if report["incomplete"]:
        found.append({"kind": "missing_costs", "count": report["incomplete"],
                      "names": names(report["missing_costs"])})
    if connected and last_order and now - last_order > timedelta(days=3):
        found.append({"kind": "no_new_orders", "days": (now - last_order).days})
    return found
