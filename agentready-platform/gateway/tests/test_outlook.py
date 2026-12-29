"""Calendar months and the forecast."""

from __future__ import annotations

import random
from datetime import UTC, date, datetime, timedelta

import pytest

from agentready_gateway import connector, outlook, profit

NOW = datetime(2026, 12, 16, 12, tzinfo=UTC)
COSTS = connector.OrderCosts(carrier=1000, packaging=0, payment_bps=0)


def order(number: int, at: datetime, **more) -> dict:
    line = {"line_id": "1", "sku": "TEA", "label": "Tea", "qty": 2, "net_sales": 10_000, "unit_cost": 2_000}
    return connector.SoldOrder.model_validate({
        "order_id": str(number), "occurred_at": at.isoformat(), "status": "completed", "shipping": 1_000,
        "charged": 13_530, "lines": [line], **more}).model_dump(mode="json")


def shop(counts: dict[date, int], start_day: int = 1) -> list[dict]:
    """This many orders in each month, spread over its days."""
    found = []
    for first, count in counts.items():
        last = min(outlook.last_of(first), NOW.date())
        begin = start_day if first == min(counts) else 1
        for index in range(count):
            day = begin + index * (last.day - begin + 1) // count
            found.append(order(len(found) + 1, datetime(first.year, first.month, day, 11, tzinfo=UTC)))
    return found[::-1]


def read(payloads, *, count=12, ahead=3, expenses=(), stock=None, **more):
    return outlook.months(payloads, COSTS, [], list(expenses), stock or {}, count=count, ahead=ahead, now=NOW, **more)


def test_months_add_up_and_the_same_days_are_compared():
    counts = {date(2025, month, 1): 10 for month in range(1, 13)} | {date(2026, month, 1): 20 for month in range(1, 13)}
    counts[date(2026, 12, 1)] = 16
    rent = {"name": "Rent", "category": "rent", "amount": 31_000, "monthly": True, "starts": date(2026, 12, 1),
            "ends": None}
    result = read(shop(counts), expenses=[rent])
    assert [row["month"] for row in result["rows"]] == [date(2026, month, 1) for month in range(1, 13)]
    december = result["rows"][-1]
    assert december["partial"] == "now" and december["orders"] == 16
    assert december["profit"] == 16 * (11_000 - 4_000 - 1_000) and december["other"] == 16_000
    assert december["kept"] == december["profit"] - 16_000
    assert result["totals"]["orders"] == 11 * 20 + 16 == sum(row["orders"] for row in result["rows"])
    # January to 16 December of the year before, not the whole December.
    assert result["previous"]["orders"] == sum(
        datetime.fromisoformat(payload["occurred_at"]) < datetime(2025, 12, 17, tzinfo=UTC) for payload in shop(counts))
    assert result["best"] in {row["month"] for row in result["rows"][:-1]}


def test_a_month_that_was_not_whole_is_marked_and_not_used():
    counts = {date(2026, month, 1): count for month, count in ((8, 3), (9, 40), (10, 40), (11, 40), (12, 20))}
    result = read(shop(counts, start_day=20))
    assert [row["partial"] for row in result["rows"]] == ["start", None, None, None, "now"]
    assert result["previous"] is None and result["full_months"] == 3
    assert result["forecast"]["months_used"] == 3 and result["forecast"]["rows"][0]["orders"] == 40
    # Orders that were not read: the first month is dropped, because it may be cut.
    assert read(shop(counts), complete=False)["rows"][0]["month"] == date(2026, 9, 1)


def test_a_young_shop_gets_no_forecast():
    result = read(shop({date(2026, 10, 1): 30, date(2026, 11, 1): 30, date(2026, 12, 1): 15}))
    assert result["forecast"] is None and result["needs"] == [] and len(result["rows"]) == 3
    assert read([])["rows"] == [] and read([])["forecast"] is None


def test_the_forecast_says_what_to_expect_and_what_to_buy():
    counts = {date(2026, month, 1): 30 for month in range(3, 12)} | {date(2026, 12, 1): 16}
    result = read(shop(counts), stock={"TEA": 50}, ahead=2)
    forecast = result["forecast"]
    assert [row["month"] for row in forecast["rows"]] == [date(2027, 1, 1), date(2027, 2, 1)]
    for row in forecast["rows"]:
        assert row["orders"] == 30 and row["orders_low"] < 30 < row["orders_high"]
        assert row["profit"] == 30 * 6_000 and row["kept_low"] < row["kept"] < row["kept_high"]
    assert forecast["season"] is False and forecast["totals"]["orders"] == 60
    # 16 orders are sold; 15 of 31 days are left, which is about 15 more at 30 a month.
    assert forecast["this_month"]["orders"] == 16 + 15
    assert result["needs"] == [{"sku": "TEA", "label": "Tea", "need": 120, "stock": 50, "order": 70}]


def test_a_loss_keeps_the_range_in_order():
    counts = {date(2026, month, 1): 30 for month in range(6, 13)}
    payloads = [{**payload, "lines": [{**payload["lines"][0], "unit_cost": 9_000}]} for payload in shop(counts)]
    row = read(payloads)["forecast"]["rows"][0]
    assert row["kept_low"] < row["kept"] < 0 and row["kept"] < row["kept_high"]


def test_seasons_are_learned_from_a_year():
    pattern = [30, 30, 40, 45, 50, 40, 35, 40, 50, 55, 80, 90]
    steady = outlook.project([50.0] * 12, 3)
    seasonal = outlook.project([float(value) for value in pattern], 12)
    assert steady == pytest.approx([50.0] * 3)
    assert seasonal[0] < seasonal[4] < seasonal[11]
    assert outlook.usual_error([50.0] * 12) < outlook.usual_error([float(value) for value in pattern]) < 1


def test_the_real_month_is_mostly_inside_the_range():
    rng, inside, tried = random.Random(11), 0, 0
    for _ in range(300):
        size = rng.choice((5, 9, 14, 20))
        values = [max(1.0, 60 * rng.gauss(1, 0.15)) for _ in range(size + 1)]
        guess, wide = outlook.project(values[:-1], 1)[0], outlook.WIDE * outlook.usual_error(values[:-1])
        inside += guess * (1 - wide) <= values[-1] <= guess * (1 + wide)
        tried += 1
    assert inside / tried > 0.8


def test_an_earlier_period_must_be_whole():
    payloads = [order(number, NOW - timedelta(days=number)) for number in range(1, 45)]
    assert profit.summary(payloads, COSTS, [], 30, NOW)["previous"] is None  # only 14 of the 30 days before are known
    longer = [order(number, NOW - timedelta(days=number)) for number in range(1, 60)]
    assert profit.summary(longer, COSTS, [], 30, NOW)["previous"]["orders"] == 29
