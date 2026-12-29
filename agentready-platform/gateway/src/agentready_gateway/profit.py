"""What a shop really earned: totals, days, products and losing orders. Amounts are net integer grosz."""
from __future__ import annotations

import csv
import re
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from io import StringIO
from typing import Any
from zoneinfo import ZoneInfo

from . import connector

MAX_ORDERS = 5000
LONG_ORDERS = 30_000  # for reports over many months
BATCH = connector.REPORT_ORDERS
WARSAW = ZoneInfo("Europe/Warsaw")
COSTS = ("goods", "carrier", "payment", "packaging")


def _percent(part: int, whole: int) -> float | None:
    return round(part * 100 / whole, 1) if whole > 0 else None


def product_lines(order: dict[str, Any]) -> list[tuple[dict[str, Any], int, int]]:
    """Each line with its net sales and profit. Delivery, payment and packaging are shared by sales value."""
    refunded: dict[str, int] = defaultdict(int)
    for event in order["ledger"]:
        refunded[event["line_id"]] += event["product_amount"]
    rows = [(line, line["net_sales"] - refunded[line["line_id"]],
             line["net_sales"] - refunded[line["line_id"]] - line["goods_cost"]) for line in order["cost_basis"]]
    shared = order["contribution"] - sum(profit for _, _, profit in rows)
    weights = [line["net_sales"] for line, _, _ in rows]
    if not any(weights):
        weights = [1] * len(rows)
    total, seen, given, result = sum(weights), 0, 0, []
    for (line, sales, profit), weight in zip(rows, weights, strict=True):
        seen += weight
        part = shared * seen // total - given  # adds up to the shared amount exactly
        given += part
        result.append((line, sales, profit + part))
    return result


def calculate(payloads: list[dict], costs: connector.OrderCosts, saved: list[dict]) -> dict[str, Any]:
    result: dict[str, Any] = {"orders": [], "labels": {}, "incomplete": 0, "excluded": 0, "missing": {}}
    for start in range(0, len(payloads), BATCH):
        report = connector.report(payloads[start:start + BATCH], costs, saved)
        result["orders"] += report["orders"]
        result["labels"] |= report["labels"]
        result["incomplete"] += report["quality"]["incomplete_orders"]
        result["excluded"] += report["review_orders"] - report["quality"]["incomplete_orders"]
        for item in report["missing_costs"]:
            known = result["missing"].setdefault(item["sku"], {**item, "sold": 0})
            known["sold"] += item["sold"]
    return result


def summary(payloads: list[dict], costs: connector.OrderCosts, saved: list[dict], days: int,
            now: datetime | None = None) -> dict[str, Any]:
    """`payloads` holds the orders of the last `days` days and of the same number of days before."""
    now = now or datetime.now(UTC)
    since = now - timedelta(days=days)

    def recent(payload: dict) -> bool:
        return datetime.fromisoformat(payload["occurred_at"]) >= since

    current = calculate([payload for payload in payloads if recent(payload)], costs, saved)
    # A shop that opened in the middle of the earlier period, or orders that were not read, would make it look weak.
    cut = len(payloads) >= LONG_ORDERS
    oldest = min((datetime.fromisoformat(payload["occurred_at"]) for payload in payloads), default=now)
    whole = not cut and oldest <= since - timedelta(days=days - max(7, days // 10))
    before = [payload for payload in payloads if not recent(payload)] if whole else []
    earlier = calculate(before, costs, saved)["orders"]
    first, last = since.astimezone(WARSAW).date(), now.astimezone(WARSAW).date()
    daily: dict[date, dict[str, Any]] = {
        first + timedelta(days=offset): {"orders": 0, "revenue": 0, "profit": 0}
        for offset in range((last - first).days + 1)}
    totals = dict.fromkeys(("revenue", "profit", "shipping_collected", "refunds", "loss", *COSTS), 0)
    products: dict[str, dict[str, Any]] = {}
    losing = []
    for order in current["orders"]:
        day = datetime.fromisoformat(order["order_date"]).astimezone(WARSAW).date()
        for bucket in (totals, daily[day]):
            bucket["revenue"] += order["net_revenue"]
            bucket["profit"] += order["contribution"]
        daily[day]["orders"] += 1
        for name in COSTS:
            totals[name] -= order["breakdown"][name]
        totals["shipping_collected"] += order["breakdown"]["shipping_collected"]
        totals["refunds"] -= order["breakdown"]["refunds"]
        if order["contribution"] < 0:
            totals["loss"] -= order["contribution"]
            losing.append({"order_id": order["order_id"], "day": day, "revenue": order["net_revenue"],
                           "expenses": order["expenses"], "profit": order["contribution"]})
        for line, sales, profit in product_lines(order):
            row = products.setdefault(line["sku"], {"sku": line["sku"], "label": current["labels"].get(line["sku"], ""),
                                                    "sold": 0, "revenue": 0, "profit": 0})
            row["sold"] += line["qty"]
            row["revenue"] += sales
            row["profit"] += profit
    ranked = sorted(products.values(), key=lambda row: (-row["profit"], row["sku"]))
    return {
        "days": days, "from": first, "to": last, "orders": len(current["orders"]), "incomplete": current["incomplete"],
        "excluded": current["excluded"], **totals, "margin_percent": _percent(totals["profit"], totals["revenue"]),
        "losing_orders": len(losing), "worst": sorted(losing, key=lambda row: row["profit"])[:10],
        "previous": {"orders": len(earlier), "revenue": sum(order["net_revenue"] for order in earlier),
                     "profit": sum(order["contribution"] for order in earlier)} if earlier else None,
        "daily": [{"day": day, **row} for day, row in daily.items()],
        "pieces": sum(row["sold"] for row in ranked),
        "products": [{**row, "margin_percent": _percent(row["profit"], row["revenue"])} for row in ranked[:200]],
        "missing_costs": sorted(current["missing"].values(), key=lambda item: -item["sold"])[:20],
        "more_orders": cut}


def orders_csv(payloads: list[dict], costs: connector.OrderCosts, saved: list[dict], days: int,
               now: datetime | None = None) -> str:
    """One line per calculated order, in the form Polish spreadsheets open: semicolons and decimal commas."""
    since = (now or datetime.now(UTC)) - timedelta(days=days)
    recent = [payload for payload in payloads if datetime.fromisoformat(payload["occurred_at"]) >= since]
    out = StringIO()
    rows = csv.writer(out, delimiter=";", lineterminator="\r\n")
    names = ("net_sales", "shipping_collected", "refunds", *COSTS)
    rows.writerow(["order", "date", *names, "profit"])
    for order in calculate(recent, costs, saved)["orders"]:
        amounts = [*(order["breakdown"][name] for name in names), order["contribution"]]
        rows.writerow([order["order_id"], datetime.fromisoformat(order["order_date"]).astimezone(WARSAW).date(),
                       *(f"{amount / 100:.2f}".replace(".", ",") for amount in amounts)])
    return "\ufeff" + out.getvalue()


def money(value: int) -> str:
    return f"{value / 100:.2f} PLN"


class Names:
    """A bill or a cost can carry the name of a person. A model sees [rent 1]; the owner sees the name again."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.labels: dict[str, str] = {}
        for row in rows:
            kind = row["category"]
            number = sum(label.startswith(f"[{kind} ") for label in self.labels.values()) + 1
            self.labels.setdefault(row["name"], f"[{kind} {number}]")

    def __call__(self, name: str) -> str:
        return self.labels.get(name, "[bill]")

    def hide(self, text: str) -> str:
        for name in sorted(self.labels, key=len, reverse=True):
            if len(name) > 3:
                text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", self.labels[name], text, flags=re.IGNORECASE)
        return text

    def show(self, text: str) -> str:
        names = {label: name for name, label in self.labels.items()}
        return re.sub(r"\[[a-z]+ \d+\]", lambda found: names.get(found[0].lower(), found[0]), text, flags=re.IGNORECASE)


def facts(report: dict[str, Any], other: dict[str, Any] | None = None, names: Names | None = None) -> dict[str, Any]:
    """What a hosted model may see: totals and product names, no order and no date of a single sale."""
    hidden = names or Names(other["items"] if other else [])
    def product(row: dict[str, Any]) -> dict[str, Any]:
        return {"product": row["label"] or row["sku"], "sold": row["sold"], "net_sales": money(row["revenue"]),
                "profit": money(row["profit"]), "margin_percent": row["margin_percent"]}

    previous = report["previous"]
    return {
        "period_days": report["days"], "orders": report["orders"], "net_sales": money(report["revenue"]),
        "profit": money(report["profit"]), "margin_percent": report["margin_percent"],
        "costs": {"goods": money(report["goods"]), "delivery": money(report["carrier"]),
                  "payment_fees": money(report["payment"]), "packaging": money(report["packaging"])},
        "refunds": money(report["refunds"]), "orders_with_a_loss": report["losing_orders"],
        "total_of_losses": money(report["loss"]), "orders_without_known_cost": report["incomplete"],
        "previous_period": {"orders": previous["orders"], "net_sales": money(previous["revenue"]),
                            "profit": money(previous["profit"])} if previous else None,
        **({"costs_outside_orders": {
            hidden(item["name"]): money(item["amount"]) for item in other["items"]},
            "profit_after_all_costs": money(report["profit"] - other["total"])} if other and other["items"] else {}),
        "best_products": [product(row) for row in report["products"][:3]],
        "weakest_products": [product(row) for row in report["products"][3:][-3:]]}
