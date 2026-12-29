"""The adviser of the owner: the next steps that bring the most money, and answers that are counted, not guessed.

The steps need no AI. A hosted model only chooses which of the calculations below fits a question, and explains the
result; it never does arithmetic itself, and nothing is saved before the owner presses the button.
"""
from __future__ import annotations

from datetime import date, timedelta
from fractions import Fraction
from math import ceil
from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import Field

from . import accounting, advice, ai, profit
from .accounting import Ledger
from .accounting_pages import ledger_of
from .common import StoreId, User
from .tools import Books, owned

router = APIRouter()
RAISE = 15  # a bigger step at once frightens buyers
MAX_STEPS = 7
MONEY = {"price_now", "price_new", "profit_now", "profit_new", "change", "lowest_price", "sales", "profit", "kept",
         "other_costs", "owner_pay", "amount", "result_now", "result_after", "low_now", "low", "reserve", "fixed",
         "order_profit", "instalment", "total", "cost"}


def round_up(price: int) -> int:
    """The next price that looks like a price: 54.90 instead of 54.31."""
    return ceil((price - 90) / 100) * 100 + 90 if price > 90 else 90


def price_change(books: Books, row: dict[str, Any], new: int) -> dict[str, Any]:
    """The last 30 days with another price and the same pieces."""
    plan = books.plan()
    fee = Fraction(books.costs.payment_bps, 10_000)
    net = Fraction(100, 100 + plan["vat"]) - fee  # what one more zloty on the label leaves
    earned = row["earned"] or 0
    change = round(row["sold"] * (new - row["price"]) * net)
    after = earned + change
    fewer = None
    if row["sold"] and change > 0 and earned * 10 > after:  # with fewer buyers the profit is the same as now
        fewer = int(100 - earned * 100 / after)
    return {"price_now": row["price"], "price_new": new, "profit_now": earned, "profit_new": after, "change": change,
            "pieces": row["sold"], "buyers_you_can_lose_percent": fewer, "lowest_price": row["lowest_price"]}


def steps(books: Books, ledger: Ledger) -> list[dict[str, Any]]:
    """What to do next, with what each step is worth. `per` says how often: every month, or once."""
    today, found = ledger.today, []

    def add(kind: str, amount: int = 0, per: str | None = None, *, urgent: bool = False, **more: Any) -> None:
        found.append({"kind": kind, "amount": amount, "per": per, "urgent": urgent, **more})

    plan, report = books.plan(), books.report()

    def name(row: dict[str, Any]) -> str:
        return str(row["label"] or row["sku"])

    for row in plan["products"]:
        if row["price_state"] in ("loss", "low") and row["sold"] and row["target_price"]:
            limit = row["price"] * (100 + RAISE) // 100
            new = round_up(max(row["lowest_price"], min(row["target_price"], limit)))
            result = price_change(books, row, new)
            if result["change"] >= 1000:
                add("raise_price", result["change"], "month", names=[name(row)], price=row["price"], new=new,
                    fewer=result["buyers_you_can_lose_percent"],
                    loses=row["price_state"] == "loss" or (row["earned"] or 0) < 0)
        each = Fraction(row["earned"] or 0, row["sold"]) if row["sold"] else Fraction(0)
        if row["stock_state"] in ("out", "soon") and each > 0:
            days = plan["days"] if row["stock_state"] == "out" else max(0, advice.SELL_DAYS - (row["days_left"] or 0))
            add("order_stock", round(each * row["sold"] * days / plan["days"]), "month", names=[name(row)],
                count=row["order_more"], days=row["days_left"] or 0, urgent=row["stock_state"] == "out")
    idle = [row for row in plan["products"] if row["stock_state"] == "idle" and row["tied_up"]]
    if idle:
        idle.sort(key=lambda row: -row["tied_up"])
        add("clear_stock", sum(row["tied_up"] for row in idle), "once", names=[name(row) for row in idle[:3]],
            count=len(idle))
    gap = report["carrier"] - report["shipping_collected"]
    if report["orders"] >= 20 and gap > report["carrier"] // 4:
        add("delivery_gap", gap, "month", count=report["orders"], price=round(gap / report["orders"]))
    for campaign in books.campaigns():
        result = campaign["result"]
        if campaign["status"] == "running" and result and result["comparable"] and result["change"] < 0:
            add("stop_campaign", -result["change"], "once", names=[campaign["name"]], urgent=True)
    falling = [row for row in books.sales_check()["products"] if row["state"] == "falling" and row["stock"] != 0]
    lost = sum(max(0, round(Fraction(row["profit"], row["sold"]) * (row["before"] - row["sold"])))
               for row in falling if row["sold"])
    if lost:
        add("falling_sales", lost, "month", names=[name(row) for row in falling[:3]], count=len(falling))

    page = ledger.bills_page()
    late_in = [row for row in page["to_receive"] if row["late"]]
    if late_in:
        add("collect", page["totals"]["receive_late"], "once", names=[row["name"] for row in late_in[:3]],
            count=len(late_in), days=late_in[0]["late"], urgent=True)
    late_out = [row for row in page["to_pay"] if row["late"]]
    if late_out:
        add("pay_late", page["totals"]["pay_late"], None, names=[row["name"] for row in late_out[:3]],
            count=len(late_out), days=late_out[0]["late"], urgent=True)
    due = [row for row in ledger.deadlines() if not row["running"] and row["on"] <= today + timedelta(days=14)
           and row["amount"]]
    if due:
        add("tax_due", sum(row["amount"] for row in due if row["on"] == due[0]["on"]), None, on=due[0]["on"],
            taxes=sorted({row["kind"] for row in due if row["on"] == due[0]["on"]}),
            urgent=due[0]["on"] <= today + timedelta(days=7))
    if ledger.payloads:
        if ledger.settings.cash is None:
            add("say_cash")
        else:
            cash = ledger.cash(3)
            if cash["low"] < ledger.settings.reserve:
                add("cash_short", cash["low"], None, on=cash["low_on"], urgent=True)
    forms = ledger.compare_forms() if ledger.settings.tax_form else None
    if forms and forms["saves"] and forms["saves"] >= 50_000:
        add("tax_form", forms["saves"], "year", form=forms["best"])
    if report["incomplete"]:
        add("missing_costs", count=report["incomplete"], names=[name(row) for row in report["missing_costs"][:3]],
            urgent=report["incomplete"] * 5 > report["orders"] + report["incomplete"])

    def weight(step: dict[str, Any]) -> tuple:  # type: ignore[type-arg]
        worth = step["amount"] / {"year": 12, "once": 3}.get(step["per"] or "", 1) if step["per"] else 0
        return not step["urgent"], -worth

    return sorted(found, key=weight)[:MAX_STEPS]


# --- calculations that a question can start -------------------------------------------------------------------------

class Calculation(ai.Shape):
    """Fields that a calculation does not need are 0 or empty."""
    kind: Literal["price", "discount", "orders_change", "monthly_cost", "purchase", "loan", "days", "break_even"]
    product: str = Field(max_length=120)
    amount: float = Field(ge=0, le=99_999_999)
    percent: float = Field(ge=-99, le=1000)
    months: int = Field(ge=0, le=360)
    first_day: str = Field(max_length=10)
    last_day: str = Field(max_length=10)


class Reply(ai.Shape):
    calculate: list[Calculation] = Field(max_length=4)
    answer: str = Field(max_length=2000)
    save: ai.Save


def _find(books: Books, wanted: str) -> dict[str, Any] | None:
    wanted = wanted.casefold().strip()
    rows = books.plan()["products"]
    exact = [row for row in rows if wanted in (row["label"].casefold(), row["sku"].casefold())]
    part = [row for row in rows if wanted and wanted in row["label"].casefold()]
    return (exact or part or [None])[0]


def _missing(books: Books) -> dict[str, Any]:
    return {"problem": "There is no product with this name.",
            "products": [row["label"] or row["sku"] for row in books.plan()["products"][:40]]}


def _day(value: str, otherwise: date) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return otherwise


def calculate(books: Books, ledger: Ledger, asked: Calculation) -> dict[str, Any]:
    """One result, in grosz. The page shows it next to the answer, so the owner sees where a figure comes from."""
    amount = round(asked.amount * 100)
    if asked.kind == "price" and not asked.product:  # every price, by the same percent
        rows = [price_change(books, row, max(1, round(row["price"] * (100 + asked.percent) / 100)))
                for row in books.plan()["products"] if row["sold"]]
        now, change = sum(row["profit_now"] for row in rows), sum(row["change"] for row in rows)
        fewer = int(100 - now * 100 / (now + change)) if change > 0 and now > 0 else None
        return {"product": "", "percent": asked.percent, "profit_now": now, "profit_new": now + change,
                "change": change, "buyers_you_can_lose_percent": fewer}
    if asked.kind == "price":
        row = _find(books, asked.product)
        if row is None:
            return _missing(books)
        new = amount or round(row["price"] * (100 + asked.percent) / 100)
        return {"product": row["label"] or row["sku"], **price_change(books, row, max(1, new))}
    if asked.kind == "discount":
        report = books.report()
        rows = report["products"]
        if asked.product:
            row = _find(books, asked.product)
            if row is None:
                return _missing(books)
            rows = [item for item in rows if item["sku"] == row["sku"]]
        revenue, earned = sum(row["revenue"] for row in rows), sum(row["profit"] for row in rows)
        percent = min(99.0, abs(asked.percent))
        after = earned - round(revenue * percent / 100)
        return {"product": rows[0]["label"] if asked.product and rows else "", "percent": percent,
                "profit_now": earned, "profit_new": after, "change": after - earned,
                "more_orders_needed_percent": ceil((earned / after - 1) * 100) if after > 0 and earned > 0 else None}
    if asked.kind == "orders_change":
        usual = ledger.usual()
        more = round(usual["orders"] * asked.percent / 100)
        return {"percent": asked.percent, "orders_now": usual["orders"], "orders_new": usual["orders"] + more,
                "result_now": usual["result"], "result_after": usual["result"] + more * usual["order_profit"]}
    if asked.kind == "days":
        last = min(ledger.today, _day(asked.last_day, ledger.today))
        first = min(last, _day(asked.first_day, last - timedelta(days=29)))
        total = advice.window(ledger.calculated["orders"], first, last)
        other = advice.other_costs(ledger.costs, first, last)["total"]
        return {"first_day": first, "last_day": last, "orders": total["orders"], "sales": total["revenue"],
                "profit": total["profit"], "other_costs": other, "kept": total["profit"] - other}
    if asked.kind == "break_even":
        return ledger.break_even()
    kind: Literal["monthly", "once", "loan"] = {"monthly_cost": "monthly", "purchase": "once"}.get(  # type: ignore[assignment]
        asked.kind, "loan")
    if amount < 100:
        return {"problem": "Ask for the amount."}
    result = ledger.afford(kind, amount, percent=max(0.0, asked.percent), months=max(1, asked.months))
    loan = result.pop("loan") or {}
    if not result["known"]:
        for name in ("low_now", "low_now_on", "low", "low_on", "reserve"):
            del result[name]
    return {key: value for key, value in {**result, **loan}.items() if value is not None and key != "kind"}


def spoken(result: dict[str, Any]) -> dict[str, Any]:
    """The same result for a model: amounts as text, so that it copies them."""
    return {name: profit.money(value) if name in MONEY and isinstance(value, int) else
            value.isoformat() if isinstance(value, date) else value for name, value in result.items()}


def names_of(books: Books, ledger: Ledger) -> profit.Names:
    return profit.Names([*books.expenses, *ledger.bills])


def facts(ledger: Ledger, found: list[dict[str, Any]], names: profit.Names) -> dict[str, Any]:
    """The books in words that a model can copy."""
    money = profit.money
    if not ledger.payloads:
        return {}
    settings, rows = ledger.settings, ledger.statement(13)["rows"]
    page = ledger.bills_page()
    even = ledger.break_even()
    cash = ledger.cash(3)
    return {
        "months": [{
            "month": row["month"].isoformat()[:7], **({"so_far": True} if row["partial"] == "now" else {}),
            "orders": row["orders"], "income_without_vat": money(row["turnover"]), "goods": money(row["goods"]),
            "delivery_packaging_payment": money(row["delivery"] + row["packaging"] + row["payment"]),
            "other_costs": money(sum(row[name] for name in accounting.COST_KINDS)),
            "result_before_income_tax": money(row["result"]),
            **({"income_tax_and_insurance": money(row["tax"] + row["insurance"]), "left": money(row["left"])}
               if settings.tax_form else {})} for row in rows],
        "form_of_income_tax": {"scale": "tax scale 12% and 32%", "flat": "flat tax 19%", "company": "company tax 9%",
                               "lump": "lump-sum tax on sales"}.get(settings.tax_form or "", "not chosen yet"),
        "payments_to_the_tax_office_and_zus": [{
            "what": {"vat": "VAT", "tax": "income tax", "zus": "ZUS and health insurance"}[row["kind"]],
            "for": row["for"].isoformat()[:7], "estimate": money(row["amount"]), "pay_by": row["on"].isoformat(),
            **({"month_not_finished": True} if row["running"] else {})} for row in ledger.deadlines()],
        "money_in_the_bank": {
            "now": money(settings.cash), "lowest_in_the_next_3_months": money(cash["low"]),
            "lowest_on": cash["low_on"].isoformat(), "safe_to_take_out": money(max(0, cash["low"] - settings.reserve)),
            } if settings.cash is not None else "not typed yet, on the page Cash flow",
        "bills_to_pay": [{"name": names(row["name"]), "with_vat": money(row["gross"]),
                          "pay_by": row["due"].isoformat(), "days_late": row["late"]} for row in page["to_pay"][:20]],
        "money_to_receive": [{"name": names(row["name"]), "with_vat": money(row["gross"]),
                              "due": row["due"].isoformat(), "days_late": row["late"]}
                             for row in page["to_receive"][:20]],
        "break_even": {"costs_every_month": money(even["fixed"]), "profit_of_one_order": money(even["order_profit"]),
                       "orders_needed_in_a_month": even["needed"], "orders_in_a_usual_month": even["orders"]},
        "best_next_steps": [{"step": STEP_WORDS[step["kind"]], **({"worth": f"{money(step['amount'])} {step['per']}"}
                             if step["per"] else {"amount": money(step["amount"])} if step["amount"] else {}),
                             **({"about": [names(name) if step["kind"] in ("collect", "pay_late") else name
                                          for name in step["names"]]} if step.get("names") else {}),
                             **({"new_price_with_vat": money(step["new"])} if "new" in step else {}),
                             **({"pay_by": step["on"].isoformat()} if "on" in step else {})} for step in found]}


def ask(assistant: ai.Assistant, books: Books, ledger: Ledger, question: str,
        earlier: list[dict[str, str]]) -> dict[str, Any]:
    def work(asked: Calculation) -> tuple[dict[str, Any], dict[str, Any]]:
        result = calculate(books, ledger, asked.model_copy(update={"product": names.show(asked.product)}))
        return result, spoken(result)

    names = names_of(books, ledger)
    known = {**books.facts(names), "books": facts(ledger, steps(books, ledger), names)}
    return ai.ask_shop(assistant, books.store["id"], question, earlier, known, names, Reply, work)


STEP_WORDS = {
    "raise_price": "raise the price", "order_stock": "order this product again", "clear_stock": "sell the stock that "
    "nobody buys", "delivery_gap": "buyers pay less for delivery than it costs", "stop_campaign": "stop this sale",
    "falling_sales": "these products sell less than before", "collect": "ask for this overdue money",
    "pay_late": "pay these overdue bills", "tax_due": "pay the tax office", "say_cash": "type the money in the bank",
    "cash_short": "the money in the bank gets too low", "tax_form": "ask the accountant about another form of tax",
    "missing_costs": "enter the purchase prices"}


@router.get("/stores/{store_id}/adviser")
def adviser(store_id: StoreId, request: Request, user: User) -> dict:
    store = owned(request, user, store_id)
    books = Books(request, store)
    ledger = ledger_of(request, store)
    found = steps(books, ledger)
    return {"steps": found, "a_month": sum(step["amount"] for step in found if step["per"] == "month"),
            "today": ledger.today, "empty": not ledger.payloads}

