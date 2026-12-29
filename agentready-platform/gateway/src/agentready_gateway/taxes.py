"""Polish taxes of a small shop, as an estimate: income tax, health insurance and the days to pay. Amounts in grosz.

Sources: podatki.gov.pl (scale 12% and 32% above 120,000 PLN, flat 19%, days 20 and 25) and the ZUS amounts for 2026
and 2027. An accountant knows reliefs and costs that a shop's orders do not show, so every page calls it an estimate.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

Form = Literal["scale", "flat", "lump", "company"]
SOLE_TRADER: tuple[Form, ...] = ("scale", "flat", "lump")
THRESHOLD, RELIEF = 12_000_000, 360_000
COMPANY_BPS = 900  # small companies; others pay 19%

# From the month on: the lowest health insurance of the scale and the flat tax. Its year starts in February.
HEALTH_LOWEST = ((date(2027, 2, 1), 44_550), (date(2026, 2, 1), 43_254), (date(2025, 2, 1), 31_496))
# The health insurance that a flat-tax payer may take off the income in one year.
HEALTH_DEDUCTED = {2025: 1_290_000, 2026: 1_410_000, 2027: 1_510_000}
# Lump-sum tax: sales of the year up to 60,000 and 300,000 PLN, and above. The amounts for 2027 come out in January.
HEALTH_LUMP = {2025: (46_166, 76_943, 138_497), 2026: (49_835, 83_058, 149_504)}
LUMP_STEPS = (6_000_000, 30_000_000)


def _latest(table: dict, year: int):  # type: ignore[type-arg,no-untyped-def]
    return table[max((known for known in table if known <= year), default=min(table))]


def health_lowest(month: date) -> int:
    return next((amount for since, amount in HEALTH_LOWEST if month >= since), HEALTH_LOWEST[-1][1])


@dataclass(frozen=True)
class MonthIncome:
    month: date
    income: int  # what stays after costs, before income tax
    revenue: int  # sales without VAT
    zus: int = 0  # social insurance paid for this month


@dataclass(frozen=True)
class MonthTax:
    month: date
    tax: int
    health: int
    zus: int

    @property
    def total(self) -> int:
        return self.tax + self.health + self.zus


def _whole(amount: float) -> int:
    """Taxes are paid in whole zlotys."""
    return int(amount / 100 + 0.5) * 100


def _scale(base: int) -> float:
    return max(0.0, base * 0.12 - RELIEF) if base <= THRESHOLD else 1_080_000 + (base - THRESHOLD) * 0.32


def year(form: Form, lump_permille: int, months: Sequence[MonthIncome]) -> list[MonthTax]:
    """The payments for each month of one calendar year. Each counts from January, so a bad month lowers the next."""
    rows: list[MonthTax] = []
    income = revenue = zus = paid = health_sum = base_before = 0
    for item in months:
        income, revenue = income + item.income, revenue + item.revenue
        zus += item.zus if form != "company" else 0
        base = max(0, income - zus)
        grown = max(0, base - base_before)
        base_before = max(base, base_before)
        if form == "company":
            health, owed = 0, max(0, income) * COMPANY_BPS / 10_000
        elif form == "lump":
            sold = max(0, revenue - zus)
            step = sum(sold > limit for limit in LUMP_STEPS)
            health = _latest(HEALTH_LUMP, item.month.year)[step]
            health_sum += health
            owed = max(0, sold - health_sum // 2) * lump_permille / 1000
        else:
            share = 0.09 if form == "scale" else 0.049
            health = max(health_lowest(item.month), round(grown * share))
            health_sum += health
            owed = _scale(base) if form == "scale" else max(
                0, base - min(health_sum, _latest(HEALTH_DEDUCTED, item.month.year))) * 0.19
        tax = max(0, _whole(owed) - paid)
        paid += tax
        rows.append(MonthTax(item.month, tax, health, 0 if form == "company" else item.zus))
    return rows


def whole_year(form: Form, lump_permille: int, income: int, revenue: int, zus: int, first: date) -> dict[str, int]:
    """One year with the same income in every month."""
    months = [MonthIncome(date(first.year, number, 1), income // 12, revenue // 12, zus) for number in range(1, 13)]
    rows = year(form, lump_permille, months)
    tax, health = sum(row.tax for row in rows), sum(row.health for row in rows)
    return {"tax": tax, "health": health, "total": tax + health}


# --- days to pay ----------------------------------------------------------------------------------------------------

def _easter(year_: int) -> date:
    a, b, c = year_ % 19, year_ // 100, year_ % 100
    d = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    e = (32 + 2 * (b % 4) + 2 * (c // 4) - d - c % 4) % 7
    f = d + e - 7 * ((a + 11 * d + 22 * e) // 451) + 114
    return date(year_, f // 31, f % 31 + 1)


def free_day(day: date) -> bool:
    """Saturday, Sunday or a public holiday in Poland."""
    easter = _easter(day.year)
    return day.weekday() >= 5 or (day.month, day.day) in {
        (1, 1), (1, 6), (5, 1), (5, 3), (8, 15), (11, 1), (11, 11), (12, 24), (12, 25), (12, 26),
    } or day in {easter + timedelta(days=1), easter + timedelta(days=60)}


def working_day(day: date) -> date:
    """A payment that falls on a free day may be made on the next working day."""
    while free_day(day):
        day += timedelta(days=1)
    return day


def pay_day(month: date, day: int) -> date:
    """The `day` of the month after `month`."""
    after = date(month.year + month.month // 12, month.month % 12 + 1, day)
    return working_day(after)
