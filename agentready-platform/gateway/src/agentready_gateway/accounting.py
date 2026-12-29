"""The books of a shop, the way an accountant looks at it: income and costs, VAT, taxes, bills and money in the bank.

Everything is a plain calculation over the orders, the costs and the bills that the owner typed. Amounts are net integer
grosz unless a name says gross. VAT and income tax are estimates: an accountant knows more than a shop's orders show.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import date, datetime, timedelta
from fractions import Fraction
from io import StringIO
from math import ceil
from typing import Any, Literal

from pydantic import Field

from . import advice, connector, outlook, profit, taxes
from .contribution import Money, Snapshot
from .insights import CouponDay
from .outlook import first_of, last_of, shift

COURIER_VAT = 23  # delivery and packaging; payment companies charge no VAT
COST_KINDS = ("ads", "software", "rent", "people", "other")
RUNNING = ("delivery", "packaging", "payment", *COST_KINDS)
FLOWS = ("sales", "income", "goods", "orders", "costs", "vat", "tax", "owner", "extra")
WEAK = 0.8  # the second look at the cash: a fifth fewer orders


class Settings(Snapshot):
    """What the owner says once. The page works without it, but knows less."""
    cash: int | None = Field(default=None, ge=-99_999_999_999, le=99_999_999_999)  # in the bank and in the till
    cash_on: CouponDay | None = None  # the day it was typed
    payout_days: int = Field(default=2, ge=0, le=60)  # until the money of an order is in the bank
    reserve: Money = 0  # what should always stay there
    owner_pay: Money = 0  # taken out for private life each month
    vat_payer: bool = True
    vat_every: Literal["month", "quarter"] = "month"
    goods_vat: Literal[0, 5, 8, 23] = 23
    tax_form: taxes.Form | None = None
    lump_permille: Literal[20, 30, 55, 85, 100, 120, 125, 140, 150, 170] = 30
    zus: Money = 0  # social insurance each month, without the health insurance


class Extra(Snapshot):
    """One more payment that the owner only thinks about."""
    day: date
    amount: int


def share(amount: int, percent: int) -> int:
    return round(amount * percent / 100)


def _zero() -> dict[str, int]:
    return dict.fromkeys(("orders", "no_cost", "no_cost_sales", "sales", "shipping", "refunds", "income", "goods",
                          *RUNNING, "gross_sales", "vat_sales", "vat_goods", "vat_orders", "vat_costs"), 0)


def _of_month(row: dict[str, Any], first: date, last: date) -> int:
    """The part of one cost that belongs to the days from `first` to `last`."""
    return int(advice.other_costs([row], first, last)["total"])


def _gross(row: dict[str, Any]) -> int:
    return int(row["amount"]) + share(row["amount"], row["vat"])


class Ledger:
    """All months of one shop. `complete` is false when older orders exist that were not read."""

    def __init__(self, payloads: list[dict[str, Any]], costs: connector.OrderCosts, saved: list[dict[str, Any]],
                 bills: list[dict[str, Any]], settings: Settings, now: datetime, *, complete: bool = True,
                 stock_value: int | None = None) -> None:
        self.payloads, self.bills, self.settings = payloads, bills, settings
        self.today, self.stock_value = advice.today(now), stock_value
        self.this = first_of(self.today)
        self.calculated = profit.calculate(payloads, costs, saved)
        self.costs = [row for row in bills if not row["incoming"] and row["category"] != "goods"]
        self.goods = [row for row in bills if row["category"] == "goods"]
        self.incomes = [row for row in bills if row["incoming"]]
        days = [self._day(payload["occurred_at"]) for payload in payloads]
        self.opened = min(days, default=self.today)
        begin = first_of(self.opened) if complete else shift(first_of(self.opened), 1)
        self.begin = min(begin, self.this)
        self.months = self._months()

    @staticmethod
    def _day(moment: str) -> date:
        return advice.today(datetime.fromisoformat(moment))

    def _months(self) -> dict[date, dict[str, int]]:
        months: dict[date, dict[str, int]] = {}
        month = self.begin
        while month <= self.this:
            months[month] = _zero()
            month = shift(month, 1)

        def at(day: date) -> dict[str, int]:
            return months.get(first_of(day)) or _zero()  # a month that is cut is read, but not kept

        known = set()
        for order in self.calculated["orders"]:
            known.add(order["order_id"])
            row, parts = at(advice.order_day(order)), order["breakdown"]
            row["orders"] += 1
            for name, key in (("sales", "net_sales"), ("shipping", "shipping_collected")):
                row[name] += parts[key]
            for name, key in (("refunds", "refunds"), ("goods", "goods"), ("delivery", "carrier"),
                              ("packaging", "packaging"), ("payment", "payment")):
                row[name] -= parts[key]
        for payload in self.payloads:
            sales = sum(line["net_sales"] for line in payload["lines"])
            net, day = sales + payload["shipping"], self._day(payload["occurred_at"])
            back = sum(part["amount"] + part["shipping"] for part in payload["refunds"])
            if payload["status"] != "refunded" and payload["order_id"] not in known:
                row = at(day)
                row["orders"] += 1
                row["no_cost"] += 1
                row["no_cost_sales"] += net - back
                row["sales"] += sales
                row["shipping"] += payload["shipping"]
                row["refunds"] += back
            # VAT follows the law: a return lowers the VAT of the month in which it was made.
            tax = max(0, payload["charged"] - net)
            rate = tax / net if net else 0
            at(day)["vat_sales"] += tax
            at(day)["gross_sales"] += payload["charged"]
            last = day
            for part in payload["refunds"]:
                last = max(last, self._day(part["occurred_at"]))
                amount = part["amount"] + part["shipping"]
                row = at(self._day(part["occurred_at"]))
                row["vat_sales"] -= round(amount * rate)
                row["gross_sales"] -= round(amount * (1 + rate))
            if payload["status"] == "refunded" and net > back:
                at(last)["vat_sales"] -= round((net - back) * rate)
                at(last)["gross_sales"] -= round((net - back) * (1 + rate))
        self.goods_by_bill = min((first_of(row["starts"]) for row in self.goods), default=None)
        for first, row in months.items():
            self._outside(first, row, min(self.today, last_of(first)))
        return months

    def _outside(self, first: date, row: dict[str, int], last: date) -> None:
        """Everything of a month that is not an order: costs, invoices and the VAT in them."""
        for cost in self.costs:
            amount = _of_month(cost, first, last)
            row[cost["category"]] += amount
            row["vat_costs"] += share(amount, cost["vat"])
        for invoice in self.incomes:
            if first <= invoice["starts"] <= last:
                row["income"] += invoice["amount"]
                row["vat_sales"] += share(invoice["amount"], invoice["vat"])
        if self.goods_by_bill and first >= self.goods_by_bill:
            row["vat_goods"] = sum(share(bill["amount"], bill["vat"]) for bill in self.goods
                                   if first <= bill["starts"] <= last)
        else:
            row["vat_goods"] = share(row["goods"], self.settings.goods_vat)
        row["vat_orders"] = share(row["delivery"] + row["packaging"], COURIER_VAT)

    # --- income and costs -------------------------------------------------------------------------------------------

    @staticmethod
    def result(row: dict[str, int]) -> int:
        return (row["sales"] + row["shipping"] - row["refunds"] + row["income"] - row["goods"]
                - sum(row[name] for name in RUNNING))

    @staticmethod
    def turnover(row: dict[str, int]) -> int:
        return row["sales"] + row["shipping"] - row["refunds"] + row["income"]

    def _statement(self, row: dict[str, int], tax: taxes.MonthTax | None) -> dict[str, Any]:
        turnover, result = self.turnover(row), self.result(row)
        owed = tax.total if tax else 0
        return {**{name: row[name] for name in ("orders", "no_cost", "no_cost_sales", "sales", "shipping", "refunds",
                                                "income", "goods", *RUNNING)},
                "turnover": turnover, "gross_profit": turnover - row["goods"], "result": result,
                "tax": tax.tax if tax else 0, "insurance": tax.health + tax.zus if tax else 0, "left": result - owed}

    def partial(self, month: date) -> str | None:
        return ("now" if month == self.this else
                "start" if month == first_of(self.opened) and self.opened.day > 2 else None)

    def statement(self, count: int) -> dict[str, Any]:
        """Income and costs of the last `count` months, the one that runs now included."""
        tax = {row.month: row for row in self.tax_months()}
        shown = list(self.months)[-count:]
        rows = [{"month": month, "partial": self.partial(month),
                 **self._statement(self.months[month], tax.get(month))} for month in shown]
        names = [name for name in rows[0] if name not in ("month", "partial")] if rows else []
        return {"rows": rows, "totals": {name: sum(row[name] for row in rows) for name in names},
                "tax_form": self.settings.tax_form, "opened": self.opened, "empty": not self.payloads}

    # --- taxes ------------------------------------------------------------------------------------------------------

    def _tax_months(self, months: Iterable[tuple[date, dict[str, int]]]) -> list[taxes.MonthTax]:
        """Income tax starts again each January."""
        form = self.settings.tax_form
        if form is None:
            return []
        years: dict[int, list[taxes.MonthIncome]] = defaultdict(list)
        for month, row in months:
            years[month.year].append(taxes.MonthIncome(month, self.result(row), self.turnover(row), self.settings.zus))
        return [row for rows in years.values() for row in taxes.year(form, self.settings.lump_permille, rows)]

    def tax_months(self) -> list[taxes.MonthTax]:
        return self._tax_months(self.months.items())

    def _vat_periods(self, months: Iterable[tuple[date, dict[str, int]]]) -> list[dict[str, Any]]:
        """What to pay for each month or quarter. When the VAT of costs is higher, the rest waits for the next one."""
        if not self.settings.vat_payer:
            return []
        size = 1 if self.settings.vat_every == "month" else 3
        periods: dict[date, dict[str, int]] = {}
        for month, row in months:
            begin = shift(month, -((month.month - 1) % size))
            found = periods.setdefault(begin, dict.fromkeys(("sales", "goods", "orders", "costs"), 0))
            for name in found:
                found[name] += row[f"vat_{name}"]
        rows, carried = [], 0
        for begin, parts in periods.items():
            end = shift(begin, size - 1)
            owed = parts["sales"] - parts["goods"] - parts["orders"] - parts["costs"] - carried
            pay_on = taxes.pay_day(end, 25)
            rows.append({"from": begin, "to": end, **parts, "carried": carried, "pay": max(0, _zloty(owed)),
                         "over": max(0, -owed), "pay_on": pay_on,
                         "state": "open" if last_of(end) >= self.today else "due" if pay_on >= self.today else "past"})
            carried = max(0, -owed)
        return rows

    def vat(self) -> list[dict[str, Any]]:
        return self._vat_periods(self.months.items())

    def deadlines(self) -> list[dict[str, Any]]:
        """What the tax office and ZUS get next: finished months that are not paid yet, and the month that runs now."""
        found = [{"kind": "vat", "for": row["from"], "to": row["to"], "amount": row["pay"], "on": row["pay_on"],
                  "running": row["state"] == "open"} for row in self.vat() if row["state"] != "past"]
        for row in self.tax_months():
            on = taxes.pay_day(row.month, 20)
            if on < self.today:
                continue
            running = row.month == self.this
            if row.tax:
                found.append({"kind": "tax", "for": row.month, "to": row.month, "amount": row.tax, "on": on,
                              "running": running})
            if row.health + row.zus:
                found.append({"kind": "zus", "for": row.month, "to": row.month, "amount": row.health + row.zus,
                              "on": on, "running": running})
        return sorted(found, key=lambda row: (row["on"], row["kind"]))

    def compare_forms(self) -> dict[str, Any] | None:
        """One year with each form of income tax, from the last twelve months."""
        full = [month for month in self.months if self.partial(month) is None][-12:]
        if len(full) < 3 or self.settings.tax_form == "company":
            return None
        rows = [self.months[month] for month in full]
        income = sum(self.result(row) for row in rows) * 12 // len(full)
        revenue = sum(self.turnover(row) for row in rows) * 12 // len(full)
        forms: list[dict[str, Any]] = [
            {"form": form, **taxes.whole_year(form, self.settings.lump_permille, income, revenue, self.settings.zus,
                                              self.this)} for form in taxes.SOLE_TRADER]
        best = min(forms, key=lambda row: row["total"])
        now = next((row for row in forms if row["form"] == self.settings.tax_form), None)
        return {"months": len(full), "income": income, "revenue": revenue, "forms": forms, "best": best["form"],
                "saves": now["total"] - best["total"] if now else None}

    def tax_page(self) -> dict[str, Any]:
        waiting = self.deadlines()
        periods = self.vat()
        sales = sum(row["sales"] for row in self.months.values())
        return {
            "settings": self.settings, "deadlines": waiting, "set_aside": sum(row["amount"] for row in waiting),
            "vat": periods[-13:], "goods_from": "bills" if self.goods_by_bill else "sales",
            # A Polish shop with taxes switched off in WooCommerce sends prices that still hold the VAT.
            "no_vat_in_shop": bool(self.settings.vat_payer and sales
                                   and not any(row["vat_sales"] for row in self.months.values())),
            "forms": self.compare_forms(), "today": self.today, "no_cost": sum(
                row["no_cost"] for row in self.months.values())}

    # --- the money in the bank --------------------------------------------------------------------------------------

    def base(self, ahead: int) -> dict[str, Any]:
        """An average order of the last months, and how many orders each of the next months may bring."""
        full = [month for month in self.months if self.partial(month) is None]
        used = full[-outlook.RECENT:] or list(self.months)[-1:]
        rows = [self.months[month] for month in used]
        count = sum(row["orders"] for row in rows)
        costed = count - sum(row["no_cost"] for row in rows)
        each = {name: sum(row[name] for row in rows) / count if count else 0.0
                for name in ("sales", "shipping", "refunds", "gross_sales")}
        for name in ("goods", "delivery", "packaging", "payment"):  # an order without a known cost still costs money
            each[name] = sum(row[name] for row in rows) / costed if costed else 0.0
        each["vat_sales"] = sum(row["vat_sales"] - sum(
            share(invoice["amount"], invoice["vat"]) for invoice in self.incomes
            if first_of(invoice["starts"]) == month) for month, row in zip(used, rows, strict=True)) / (count or 1)
        each["net"] = each["sales"] + each["shipping"] - each["refunds"]
        each["profit"] = each["net"] - each["goods"] - each["delivery"] - each["packaging"] - each["payment"]
        counts = [float(self.months[month]["orders"]) for month in full]
        if len(counts) >= outlook.ENOUGH_MONTHS and any(counts[-outlook.RECENT:]):
            guesses, basis = outlook.project(counts, ahead + 1), "months"
        else:
            days = max(1, min(30, (self.today - self.opened).days + 1))
            recent = sum(payload["status"] != "refunded" and self._day(payload["occurred_at"])
                         > self.today - timedelta(days=days) for payload in self.payloads)
            guesses = [recent / days * last_of(shift(self.this, step)).day for step in range(ahead + 1)]
            basis = "days"
        return {"each": each, "guesses": guesses, "basis": basis, "orders": count, "months": used}

    def _future(self, month: date, orders: float, each: dict[str, float]) -> dict[str, int]:
        """A month that did not happen yet, or the rest of the one that runs now."""
        row = _zero()
        row["orders"] = round(orders)
        for name in ("sales", "shipping", "refunds", "goods", "delivery", "packaging", "payment", "vat_sales"):
            row[name] = round(orders * each[name])
        row["vat_goods"] = share(row["goods"], self.settings.goods_vat)
        row["vat_orders"] = share(row["delivery"] + row["packaging"], COURIER_VAT)
        begin = max(month, self.today + timedelta(days=1))
        if begin > last_of(month):
            return row
        for cost in self.costs:
            amount = _of_month(cost, begin, last_of(month))
            row[cost["category"]] += amount
            row["vat_costs"] += share(amount, cost["vat"])
        for invoice in self.incomes:
            if begin <= invoice["starts"] <= last_of(month):
                row["income"] += invoice["amount"]
                row["vat_sales"] += share(invoice["amount"], invoice["vat"])
        return row

    def cash(self, ahead: int, *, extras: Sequence[Extra] = (), factor: float = 1.0) -> dict[str, Any]:
        """The money in the bank for each day until the end of the month `ahead` months from now."""
        settings, base = self.settings, self.base(ahead)
        each = base["each"]
        end = last_of(shift(self.this, ahead))
        flows: dict[date, dict[str, float]] = defaultdict(lambda: dict.fromkeys(FLOWS, 0.0))

        def move(day: date, name: str, amount: float) -> None:
            if day <= end:
                flows[max(day, self.today)][name] += amount

        # Orders that are made, but whose money is still on its way.
        for payload in self.payloads:
            arrives = self._day(payload["occurred_at"]) + timedelta(days=settings.payout_days)
            if arrives > self.today and payload["status"] != "refunded":
                move(arrives, "sales", payload["charged"])
        # A supplier's bill that waits already pays for some of the pieces that will be sold.
        with_vat = 1 if settings.vat_payer else 0
        waiting = [row for row in self.bills if not row["monthly"] and row["due"] and not row["paid_on"]]
        ordered = float(sum(_gross(row) for row in waiting if row["category"] == "goods"))
        future: list[tuple[date, dict[str, int]]] = []
        for step, guess in enumerate(base["guesses"]):
            month = shift(self.this, step)
            length = last_of(month).day
            first = self.today.day + 1 if step == 0 else 1
            daily = guess * factor / length
            future.append((month, self._future(month, daily * (length - first + 1), each)))
            for number in range(first, length + 1):
                day = month.replace(day=number)
                move(day + timedelta(days=settings.payout_days), "sales", daily * each["gross_sales"])
                buy = daily * each["goods"] * (1 + with_vat * settings.goods_vat / 100)
                covered = min(ordered, buy)
                ordered -= covered
                move(day, "goods", covered - buy)
                move(day, "orders", -daily * ((each["delivery"] + each["packaging"])
                                              * (1 + with_vat * COURIER_VAT / 100) + each["payment"]))
            for cost in self.costs:
                day = month.replace(day=min(cost["starts"].day, length))
                if (cost["monthly"] and day > self.today and day >= cost["starts"]
                        and (cost["ends"] is None or day <= cost["ends"])):
                    move(day, "costs", -_gross(cost))
            if step and settings.owner_pay:
                move(month, "owner", -settings.owner_pay)
        overdue_in = 0
        for row in waiting:
            if row["incoming"] and row["due"] < self.today:
                overdue_in += _gross(row)  # nobody knows when it comes, so it is not counted
            else:
                move(row["due"], "income" if row["incoming"] else "goods" if row["category"] == "goods" else "costs",
                     _gross(row) if row["incoming"] else -_gross(row))
        for row in self.costs:
            if not row["monthly"] and row["due"] is None and row["starts"] > self.today:
                move(row["starts"], "costs", -_gross(row))
        # This month is what happened plus what is still to come. Then taxes follow from the same months.
        months = {month: dict(row) for month, row in self.months.items()}
        for month, row in future:
            known = months.setdefault(month, _zero())
            for name, value in row.items():
                known[name] += value
        for period in self._vat_periods(months.items()):
            if period["pay_on"] >= self.today:
                move(period["pay_on"], "vat", -period["pay"])
        for tax in self._tax_months(months.items()):
            if (day := taxes.pay_day(tax.month, 20)) >= self.today:
                move(day, "tax", -tax.total)
        for extra in extras:
            move(extra.day, "extra", extra.amount)
        return {**self._balance(flows, end), "basis": base["basis"], "overdue_in": overdue_in}

    def _balance(self, flows: dict[date, dict[str, float]], end: date) -> dict[str, Any]:
        balance = float(self.settings.cash or 0)
        points: list[dict[str, Any]] = []
        rows: list[dict[str, Any]] = []
        day = self.today
        low, low_on = balance, day
        while day <= end:
            if day == self.today or day.day == 1:
                rows.append({"month": first_of(day), "opening": round(balance), **dict.fromkeys(FLOWS, 0.0)})
            found = flows.get(day)
            if found:
                balance += sum(found.values())
                for name, value in found.items():
                    rows[-1][name] += value
            rows[-1]["closing"] = round(balance)
            points.append({"day": day, "balance": round(balance)})
            if balance < low:
                low, low_on = balance, day
            day += timedelta(days=1)
        return {"points": points, "low": round(low), "low_on": low_on, "end": round(balance), "rows": [
            {name: round(value) if name in FLOWS else value for name, value in row.items()} for row in rows]}

    def cash_page(self, ahead: int) -> dict[str, Any]:
        plan, weak = self.cash(ahead), self.cash(ahead, factor=WEAK)
        known = self.settings.cash is not None
        return {"settings": self.settings, "known": known, "ahead": ahead, "today": self.today, **plan,
                "weak": {"low": weak["low"], "low_on": weak["low_on"], "end": weak["end"],
                         "points": weak["points"]},
                "free": max(0, plan["low"] - self.settings.reserve) if known else None,
                "empty": not self.payloads}

    # --- key figures ------------------------------------------------------------------------------------------------

    def _group(self, months: Sequence[date]) -> dict[str, int]:
        total = _zero()
        for month in months:
            for name, value in self.months[month].items():
                total[name] += value
        return total

    def fixed_costs(self) -> int:
        """What the next 30 days cost even without a single order: monthly costs and insurance."""
        monthly = [row for row in self.costs if row["monthly"]]
        month = shift(self.this, 1)
        other = sum(_of_month(row, month, last_of(month)) for row in monthly)
        form = self.settings.tax_form
        return other + (self.settings.zus + taxes.health_lowest(month) if form in ("scale", "flat") else
                        self.settings.zus if form == "lump" else 0)

    def usual(self) -> dict[str, Any]:
        """An average month now: orders, profit of an order, and what stays before income tax."""
        base = self.base(0)
        months = base["months"]
        size = len(months) if self.partial(months[-1]) is None else max(1, self.today.day) / 30
        rows = self._group(months)
        return {"orders": round(rows["orders"] / size), "order_profit": round(base["each"]["profit"]),
                "result": round(self.result(rows) / size), "turnover": round(self.turnover(rows) / size)}

    def break_even(self, more: int = 0) -> dict[str, Any]:
        """How many orders pay for the costs that come every month."""
        usual, fixed = self.usual(), self.fixed_costs() + more
        each = usual["order_profit"]
        reached, earned = None, 0
        for order in sorted(self.calculated["orders"], key=lambda found: found["order_date"]):
            if first_of(advice.order_day(order)) == self.this:
                earned += order["contribution"]
                if earned >= fixed:
                    reached = advice.order_day(order)
                    break
        pay = self.settings.owner_pay
        return {"fixed": fixed, "order_profit": each, "orders": usual["orders"], "owner_pay": pay,
                "needed": ceil(Fraction(fixed, each)) if each > 0 else None,
                "needed_with_pay": ceil(Fraction(fixed + pay, each)) if each > 0 and pay else None,
                "reached_on": reached}

    def figures(self) -> dict[str, Any]:
        """The figures that a bank or an accountant asks about, now and three months before."""
        full = [month for month in self.months if self.partial(month) is None]
        now, before = full[-3:], full[-6:-3]

        def of(months: Sequence[date]) -> dict[str, Any] | None:
            if not months:
                return None
            row = self._group(months)
            sales = row["sales"] + row["shipping"] - row["refunds"]
            if sales <= 0 or not row["orders"]:
                return None
            days = sum(last_of(month).day for month in months)
            returned = sum(sum(line["net_sales"] for line in payload["lines"]) for payload in self.payloads
                           if payload["status"] == "refunded" and first_of(self._day(payload["occurred_at"])) in months)
            percent = profit._percent
            return {
                "gross_margin": percent(sales - row["goods"], sales), "net_margin": percent(self.result(row),
                                                                                          self.turnover(row)),
                "order_value": round(sales / row["orders"]), "result": round(self.result(row) / len(months)),
                "returns": percent(row["refunds"] + returned, row["sales"] + returned),
                "ads": percent(row["ads"], sales), "delivery_paid": percent(row["shipping"], row["delivery"]),
                "stock_days": round(self.stock_value * days / row["goods"])
                if self.stock_value and row["goods"] and months is now else None}

        return {"now": of(now), "before": of(before) if len(before) == 3 else None, "months": len(now),
                "from": now[0] if now else None, "to": now[-1] if now else None, "break_even": self.break_even(),
                "usual": self.usual(), "stock_value": self.stock_value, "empty": not self.payloads}

    # --- can I afford it? -------------------------------------------------------------------------------------------

    def afford(self, kind: Literal["monthly", "once", "loan"], amount: int, *, percent: float = 0,
               months: int = 12) -> dict[str, Any]:
        """A new monthly cost, one big purchase, or a loan: what it does to the profit and to the money in the bank."""
        start, usual, extras, loan = self.today + timedelta(days=1), self.usual(), [], None
        monthly, each = 0, usual["order_profit"]
        if kind == "once":
            extras = [Extra(day=start, amount=-amount)]
        elif kind == "monthly":
            monthly = amount
            extras = [Extra(day=shift(self.this, step), amount=-amount) for step in range(1, 13)]
        else:
            rate = percent / 1200
            instalment = ceil(amount * rate / (1 - (1 + rate) ** -months)) if rate else ceil(amount / months)
            loan = {"instalment": instalment, "total": instalment * months, "cost": instalment * months - amount}
            monthly = instalment
            extras = [Extra(day=start, amount=amount),
                      *(Extra(day=shift(self.this, step), amount=-instalment)
                        for step in range(1, min(12, months) + 1))]
        now, then = self.cash(12), self.cash(12, extras=extras)
        after = usual["result"] - monthly
        known = self.settings.cash is not None
        if known and now["low"] < 0 and kind != "loan":
            answer = "short_already"  # the money is not enough even without this
        elif after < 0:
            answer = "no_profit"
        elif known and then["low"] < 0:
            answer = "no_cash"
        elif known and then["low"] < self.settings.reserve or kind == "once" and usual["result"] <= 0:
            answer = "tight"
        else:
            answer = "yes" if known else "profit_only"
        return {"kind": kind, "amount": amount, "answer": answer, "result_now": usual["result"], "result_after": after,
                "more_orders": ceil(Fraction(monthly, each)) if monthly and each > 0 else None,
                "orders_now": usual["orders"], "back_in_months": ceil(Fraction(amount, usual["result"]))
                if kind == "once" and usual["result"] > 0 else None, "loan": loan, "known": known,
                "low_now": now["low"], "low_now_on": now["low_on"], "low": then["low"], "low_on": then["low_on"],
                "reserve": self.settings.reserve}

    # --- bills ------------------------------------------------------------------------------------------------------

    def bills_page(self) -> dict[str, Any]:
        def shown(row: dict[str, Any]) -> dict[str, Any]:
            late = (self.today - row["due"]).days if not row["paid_on"] else 0
            return {**{name: row[name] for name in ("id", "name", "category", "amount", "vat", "starts", "due",
                                                    "paid_on", "incoming")}, "gross": _gross(row), "late": max(0, late)}

        rows = [shown(row) for row in self.bills if row["due"]]
        waiting = sorted((row for row in rows if not row["paid_on"]), key=lambda row: (row["due"], row["id"]))
        soon = self.today + timedelta(days=30)

        def total(incoming: bool, *, late: bool) -> int:
            return sum(row["gross"] for row in waiting if row["incoming"] == incoming
                       and (row["due"] < self.today if late else self.today <= row["due"] <= soon))

        regular = []
        for cost in self.costs:
            if cost["monthly"]:
                for step in (0, 1):
                    month = shift(self.this, step)
                    day = month.replace(day=min(cost["starts"].day, last_of(month).day))
                    if self.today < day <= soon and day >= cost["starts"] and (not cost["ends"] or day <= cost["ends"]):
                        regular.append({"name": cost["name"], "gross": _gross(cost), "on": day})
        return {"today": self.today, "to_pay": [row for row in waiting if not row["incoming"]],
                "to_receive": [row for row in waiting if row["incoming"]],
                "paid": sorted((row for row in rows if row["paid_on"]),
                               key=lambda row: (row["paid_on"], row["id"]), reverse=True)[:30],
                "totals": {"pay_late": total(False, late=True), "pay_soon": total(False, late=False),
                           "receive_late": total(True, late=True), "receive_soon": total(True, late=False)},
                "regular": sorted(regular, key=lambda row: (row["on"], row["name"])), "deadlines": self.deadlines(),
                "vat_payer": self.settings.vat_payer}

    # --- for the accountant -----------------------------------------------------------------------------------------

    def month_csv(self, month: date, language: str) -> str:
        """Every sale, return, cost and invoice of one month, in the form that Polish spreadsheets open."""
        words = WORDS[language if language in WORDS else "en"]
        out = StringIO()
        rows = csv.writer(out, delimiter=";", lineterminator="\r\n")
        rows.writerow(words["head"])
        last = min(self.today, last_of(month))
        found: list[tuple[date, str, str, int, int]] = []
        for payload in self.payloads:
            net = sum(line["net_sales"] for line in payload["lines"]) + payload["shipping"]
            tax, day = max(0, payload["charged"] - net), self._day(payload["occurred_at"])
            number = payload["order_id"]
            if month <= day <= last:
                found.append((day, "sale", number, net, tax))
            back, at = 0, day
            for part in payload["refunds"]:
                amount = part["amount"] + part["shipping"]
                back, at = back + amount, max(at, self._day(part["occurred_at"]))
                if month <= self._day(part["occurred_at"]) <= last:
                    found.append((self._day(part["occurred_at"]), "return", number, -amount,
                                  -round(amount * tax / net) if net else 0))
            if payload["status"] == "refunded" and net > back and month <= at <= last:
                found.append((at, "return", number, back - net, -round((net - back) * tax / net)))
        for row in self.bills:
            kind = "income" if row["incoming"] else "purchase" if row["category"] == "goods" else "cost"
            if row["monthly"]:
                amount = _of_month(row, month, last)
                if amount:
                    found.append((max(month, row["starts"]), kind, row["name"], -amount, -share(amount, row["vat"])))
            elif month <= row["starts"] <= last:
                sign = 1 if row["incoming"] else -1
                found.append((row["starts"], kind, row["name"], sign * row["amount"],
                              sign * share(row["amount"], row["vat"])))
        order = ("cost", "purchase", "income", "sale", "return")
        for day, kind, name, net, tax in sorted(found, key=lambda item: (item[0], order.index(item[1]), item[2])):
            # A name that starts like a formula must stay a text in the spreadsheet.
            safe = "'" + name if name[:1] in "=+-@\t\r" else name
            rows.writerow([day.isoformat(), words[kind], safe, *(_comma(value) for value in (net, tax, net + tax))])
        return "\ufeff" + out.getvalue()


WORDS: dict[str, dict[str, Any]] = {
    "en": {"head": ["date", "kind", "number or name", "net", "VAT", "gross"], "sale": "sale", "return": "return",
           "cost": "cost", "purchase": "purchase of goods", "income": "other income"},
    "pl": {"head": ["data", "rodzaj", "numer lub nazwa", "netto", "VAT", "brutto"], "sale": "sprzedaż",
           "return": "zwrot", "cost": "koszt", "purchase": "zakup towaru", "income": "inny przychód"}}


def _comma(value: int) -> str:
    return f"{value / 100:.2f}".replace(".", ",")


def _zloty(value: int) -> int:
    """VAT is paid in whole zlotys."""
    return (value + 50) // 100 * 100
