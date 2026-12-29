"""Calendar months of a shop, and what the next months may look like if nothing changes. Amounts are net integer grosz.

The forecast is a plain calculation, not AI: recent months count more than old ones, a trend fades out, and with a year
of sales half of the usual difference of each month is used. How wrong it would have been in the past sets its range.
"""

from __future__ import annotations

from calendar import monthrange
from collections import defaultdict
from datetime import date, datetime
from math import ceil, sqrt
from typing import Any

from . import advice, connector, profit

ENOUGH_MONTHS = 3  # full months before a forecast is shown
LEVEL, TREND, FADE = 0.4, 0.15, 0.8
WIDE = 1.25  # in invented shops the real month was inside the range about 8 times out of 10
RECENT = 3  # months that say what an average order brings and which products sell


def first_of(day: date) -> date:
    return day.replace(day=1)


def shift(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def last_of(first: date) -> date:
    return first.replace(day=monthrange(first.year, first.month)[1])


def _seasons(values: list[float]) -> list[float]:
    """How the last twelve values differ from their average, cut in half: one year cannot prove a season."""
    year = values[-12:]
    average = sum(year) / 12
    return [1 + (value / average - 1) / 2 for value in year] if average else [1.0] * 12


def project(values: list[float], ahead: int) -> list[float]:
    """The next values of a monthly series."""
    seasons = _seasons(values) if len(values) >= 12 else None
    # seasons[i] belongs to values[-12 + i], and to every value a whole number of years before it.
    flat = [value / seasons[(index - len(values)) % 12] if seasons else value for index, value in enumerate(values)]
    level, trend = flat[0], 0.0
    for value in flat[1:]:
        before = level
        level = LEVEL * value + (1 - LEVEL) * (level + FADE * trend)
        trend = TREND * (level - before) + (1 - TREND) * FADE * trend
    result, grown = [], 0.0
    for step in range(ahead):
        grown += FADE ** (step + 1) * trend
        result.append(max(0.0, (level + grown) * (seasons[step % 12] if seasons else 1)))
    return result


def usual_error(values: list[float]) -> float:
    """The typical miss, as a share of the forecast, had each past month been forecast from the months before it."""
    misses = [(value - guess) / guess for size in range(ENOUGH_MONTHS, len(values))
              if (guess := project(values[:size], 1)[0]) > 0 for value in (values[size],)]
    # Few months prove little, so a miss of 30% counts as two more months.
    return sqrt((sum(miss * miss for miss in misses) + 2 * 0.3 ** 2) / (len(misses) + 2))


def _totals(rows: list[dict[str, Any]]) -> dict[str, int]:
    return {name: sum(row[name] for row in rows) for name in ("orders", "revenue", "profit", "other", "kept")}


def _forecast(full: list[dict[str, Any]], today: date, ahead: int, expenses: list[dict[str, Any]],
              so_far: dict[str, Any]) -> dict[str, Any] | None:
    if len(full) < ENOUGH_MONTHS or not any(row["orders"] for row in full[-RECENT:]):
        return None
    counts = [float(row["orders"]) for row in full]
    error = usual_error(counts)
    recent = _totals(full[-RECENT:])
    sales, earned = recent["revenue"] / recent["orders"], recent["profit"] / recent["orders"]
    # The month that runs now is forecast too, but what is already sold in it is certain.
    this = first_of(today)
    guesses = project(counts, ahead + 1)
    share_left = 1 - today.day / last_of(this).day
    rest = guesses[0] * share_left
    rows = []
    for step, guess in enumerate(guesses[1:], start=1):
        first = shift(this, step)
        spread = min(0.9, WIDE * error * sqrt(1 + 0.15 * (step - 1)))
        other = advice.other_costs(expenses, first, last_of(first))["total"]
        rows.append({
            "month": first, "orders": round(guess), "orders_low": round(guess * (1 - spread)),
            "orders_high": round(guess * (1 + spread)), "revenue": round(guess * sales),
            "profit": round(guess * earned),
            "other": other, "kept": round(guess * earned) - other,
            "kept_low": round(guess * earned * (1 - spread if earned > 0 else 1 + spread)) - other,
            "kept_high": round(guess * earned * (1 + spread if earned > 0 else 1 - spread)) - other})
    return {"rows": rows, "totals": _totals(rows), "error_percent": round(error * 100), "months_used": len(full),
            "season": len(full) >= 12, "order_sales": round(sales), "order_profit": round(earned),
            "this_month": {"orders": so_far["orders"] + round(rest),
                           "revenue": so_far["revenue"] + round(rest * sales),
                           "profit": so_far["profit"] + round(rest * earned)}}


def _needs(payloads: list[dict[str, Any]], names: dict[str, str], stock: dict[str, int | None], since: date,
           orders: int, expected: int) -> list[dict[str, Any]]:
    """Pieces of each product for the forecast orders, when shoppers buy the same mix as in the last months."""
    sold = advice.sold_products([payload for payload in payloads
                                 if advice.today(datetime.fromisoformat(payload["occurred_at"])) >= since])
    rows = []
    for sku, item in sold.items():
        need = ceil(item["qty"] * expected / orders) if orders else 0
        have = stock.get(sku)
        rows.append({"sku": sku, "label": names.get(sku) or item["label"], "need": need, "stock": have,
                     "order": max(0, need - have) if have is not None else None})
    return sorted(rows, key=lambda row: (-row["need"], row["sku"]))[:20]


def months(payloads: list[dict[str, Any]], costs: connector.OrderCosts, saved: list[dict[str, Any]],
           expenses: list[dict[str, Any]], stock: dict[str, int | None], *, count: int, ahead: int, now: datetime,
           complete: bool = True) -> dict[str, Any]:
    """The last `count` calendar months, the one that runs now included. `complete` is false when older orders exist
    that were not read."""
    today = advice.today(now)
    this = first_of(today)
    calculated = profit.calculate(payloads, costs, saved)
    if not calculated["orders"]:
        return {"months": count, "rows": [], "forecast": None, "incomplete": calculated["incomplete"]}
    grouped: dict[date, dict[str, int]] = defaultdict(lambda: {"orders": 0, "revenue": 0, "profit": 0})
    opened = today
    for order in calculated["orders"]:
        day = advice.order_day(order)
        opened = min(opened, day)
        bucket = grouped[first_of(day)]
        bucket["orders"] += 1
        bucket["revenue"] += order["net_revenue"]
        bucket["profit"] += order["contribution"]

    def row(first: date) -> dict[str, Any]:
        last = min(today, last_of(first))
        other = advice.other_costs(expenses, first, last)["total"]
        found = dict(grouped.get(first) or {"orders": 0, "revenue": 0, "profit": 0})
        # A shop that starts on the third or later did not have the whole month.
        partial = "now" if first == this else "start" if first == first_of(opened) and opened.day > 2 else None
        return {"month": first, **found, "other": other, "kept": found["profit"] - other, "partial": partial,
                "margin_percent": profit._percent(found["profit"], found["revenue"])}

    begin = first_of(opened) if complete else shift(first_of(opened), 1)  # a month that was cut would look weak
    every = [row(shift(begin, step)) for step in range((this.year - begin.year) * 12 + this.month - begin.month + 1)]
    shown = every[-count:]
    # The same number of months before, up to the same day of the month.
    start, day = shift(shown[0]["month"], -count), shift(this, -count)
    until = day.replace(day=min(today.day, last_of(day).day))
    earlier = None
    if start >= begin and (start > first_of(opened) or opened.day <= 2):
        earlier = advice.window(calculated["orders"], start, until)
        earlier["other"] = advice.other_costs(expenses, start, until)["total"]
        earlier["kept"] = earlier["profit"] - earlier["other"]
    full = [item for item in every if item["partial"] is None]
    in_view = [item for item in shown if item["partial"] is None]
    forecast = _forecast(full, today, ahead, expenses, shown[-1])
    result = {
        "months": count, "ahead": ahead, "from": shown[0]["month"], "to": today, "opened": opened, "rows": shown,
        "totals": _totals(shown), "margin_percent": profit._percent(sum(item["profit"] for item in shown),
                                                                    sum(item["revenue"] for item in shown)),
        "previous": earlier, "full_months": len(full),
        "best": max(in_view, key=lambda item: item["kept"])["month"] if len(in_view) > 1 else None,
        "weakest": min(in_view, key=lambda item: item["kept"])["month"] if len(in_view) > 1 else None,
        "forecast": forecast, "incomplete": calculated["incomplete"], "more_orders": not complete, "needs": []}
    if forecast:
        since = full[-RECENT:][0]["month"]
        kept = [payload for payload in payloads if payload["status"] != "refunded"]
        orders = sum(advice.today(datetime.fromisoformat(payload["occurred_at"])) >= since for payload in kept)
        result["needs"] = _needs(kept, calculated["labels"], stock, since, orders, forecast["totals"]["orders"])
    return result

