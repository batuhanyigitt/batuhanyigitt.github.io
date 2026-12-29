"""Income and costs, VAT, taxes, cash, bills and the adviser."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from conftest import sign_in

from agentready_gateway import accounting, advice, connector, outlook, taxes
from agentready_gateway.accounting import Extra, Ledger, Settings

NOW = datetime(2026, 12, 16, 12, tzinfo=UTC)
COSTS = connector.OrderCosts(carrier=1000, packaging=200, payment_bps=0)


def order(number: int, at: datetime, **more) -> dict:
    """100.00 net and 10.00 delivery, 23% VAT on both. Goods cost 40.00, so 58.00 stay."""
    line = {"line_id": "1", "sku": "TEA", "label": "Tea", "qty": 2, "net_sales": 10_000, "unit_cost": 2_000}
    return connector.SoldOrder.model_validate({
        "order_id": str(number), "occurred_at": at.isoformat(), "status": "completed", "shipping": 1_000,
        "charged": 13_530, "lines": [line], **more}).model_dump(mode="json")


def sales(counts: dict[date, int]) -> list[dict]:
    found = []
    for first, count in counts.items():
        last = min(outlook.last_of(first), NOW.date()).day
        for index in range(count):
            found.append(order(len(found) + 1, datetime(first.year, first.month, 1 + index * last // count, 9,
                                                        tzinfo=UTC)))
    return found[::-1]


def bill(category: str = "other", amount: int = 10_000, starts: date = date(2026, 12, 1), *, monthly=False, vat=23,
         due: date | None = None, paid_on: date | None = None, ends: date | None = None, name="Bill", number=1) -> dict:
    return {"id": number, "name": name, "category": category, "amount": amount, "monthly": monthly, "starts": starts,
            "ends": ends, "vat": vat, "due": due, "paid_on": paid_on, "incoming": category == "income"}


def books(payloads, bills=(), **settings) -> Ledger:
    return Ledger(payloads, COSTS, [], list(bills), Settings(**settings), NOW, stock_value=1_000_000)


YEAR = {date(2026, month, 1): 30 for month in range(1, 12)} | {date(2026, 12, 1): 16}


def test_the_statement_is_the_same_as_the_profit_pages():
    bills = [bill("rent", 31_000, date(2026, 6, 1), monthly=True), bill("ads", 5_000, date(2026, 11, 3)),
             bill("goods", 90_000, date(2026, 11, 4), due=date(2026, 11, 20)),
             bill("income", 40_000, date(2026, 11, 5), due=date(2026, 11, 20))]
    payloads = sales(YEAR)
    rows = books(payloads, bills).statement(12)["rows"]
    months = outlook.months(payloads, COSTS, [], [row for row in bills if row["category"] in ("rent", "ads")], {},
                            count=12, ahead=3, now=NOW)["rows"]
    assert [row["month"] for row in rows] == [row["month"] for row in months]
    for mine, theirs in zip(rows, months, strict=True):
        assert mine["result"] - mine["income"] == theirs["kept"] and mine["orders"] == theirs["orders"]
    november = rows[-2]
    assert november["turnover"] == 30 * 11_000 + 40_000 and november["goods"] == 30 * 4_000  # not the supplier's bill
    assert november["rent"] == 31_000 and november["ads"] == 5_000 and november["left"] == november["result"]


def test_an_order_without_a_purchase_price_is_sold_but_marked():
    unknown = order(99, NOW, lines=[{"line_id": "1", "sku": "NEW", "label": "New", "qty": 1, "net_sales": 5_000}],
                    charged=7_380)
    row = books([unknown, *sales({date(2026, 12, 1): 2})]).statement(1)["rows"][0]
    assert row["orders"] == 3 and row["no_cost"] == 1 and row["no_cost_sales"] == 6_000
    assert row["sales"] == 25_000 and row["goods"] == 8_000


def test_vat_follows_the_month_of_the_return_and_waits_when_costs_are_higher():
    back = {"refund_id": "R", "line_id": "1", "occurred_at": datetime(2026, 11, 5, tzinfo=UTC).isoformat(), "qty": 1,
            "amount": 5_000}
    payloads = [order(3, datetime(2026, 11, 20, tzinfo=UTC), status="refunded"),
                order(2, datetime(2026, 11, 2, tzinfo=UTC)),
                order(1, datetime(2026, 10, 30, tzinfo=UTC), refunds=[back])]
    ledger = books(payloads, [bill(amount=20_000, starts=date(2026, 10, 9))], goods_vat=8)
    october, november, _ = ledger.vat()
    # 23% of 110.00 sold, 8% of goods for 40.00, 23% of 12.00 for the courier and the box, 23% of a bill for 200.00.
    assert (october["sales"], october["goods"], october["orders"], october["costs"]) == (2_530, 320, 276, 4_600)
    assert october["pay"] == 0 and october["over"] == 2_666
    assert november["sales"] == 2_530 - 1_150 and november["carried"] == 2_666 and november["pay"] == 0
    assert ledger.vat()[0]["pay_on"] == date(2026, 11, 25)
    assert books(payloads, vat_payer=False).vat() == []


def test_goods_vat_comes_from_bills_once_there_are_bills_and_quarters_add_up():
    payloads = sales(YEAR)
    supplies = [bill("goods", 100_000, date(2026, 11, 10), vat=5, due=date(2026, 12, 1))]
    rows = {row["from"].month: row for row in books(payloads, supplies).vat()}
    assert rows[10]["goods"] == 30 * 920 and rows[11]["goods"] == 5_000 and rows[12]["goods"] == 0
    quarters = books(payloads, vat_every="quarter").vat()
    assert [row["from"].month for row in quarters] == [1, 4, 7, 10] and quarters[-1]["state"] == "open"
    assert quarters[2]["sales"] == 90 * 2_530 and quarters[2]["pay_on"] == date(2026, 10, 26)  # the 25th is a Sunday


def test_a_shop_with_taxes_switched_off_is_told():
    payloads = [{**payload, "charged": 11_000} for payload in sales(YEAR)]
    assert books(payloads).tax_page()["no_vat_in_shop"] and not books(sales(YEAR)).tax_page()["no_vat_in_shop"]


def test_days_to_pay_skip_free_days():
    assert taxes.pay_day(date(2026, 11, 1), 25) == date(2026, 12, 28)  # Christmas, then a weekend
    assert taxes.pay_day(date(2026, 12, 1), 20) == date(2027, 1, 20)
    assert taxes.free_day(date(2026, 4, 6)) and taxes.free_day(date(2026, 6, 4)) and taxes.free_day(date(2025, 12, 24))
    assert not taxes.free_day(date(2026, 12, 28))


def months_of(income: int, revenue: int = 0, zus: int = 0) -> list[taxes.MonthIncome]:
    return [taxes.MonthIncome(date(2026, number, 1), income, revenue, zus) for number in range(1, 13)]


def test_each_form_of_income_tax():
    # 10,000 a month on the scale: 120,000 x 12% - 3,600 = 10,800. Health insurance 9%.
    scale = taxes.year("scale", 30, months_of(1_000_000))
    assert sum(row.tax for row in scale) == 1_080_000 and {row.health for row in scale} == {90_000}
    # 20,000 a month: 10,800 + 32% of 120,000 = 49,200.
    assert sum(row.tax for row in taxes.year("scale", 30, months_of(2_000_000))) == 4_920_000
    # Flat: 19% of 240,000 less health insurance of 4.9% (980 a month, 11,760 a year).
    flat = taxes.year("flat", 30, months_of(2_000_000))
    assert sum(row.tax for row in flat) == pytest.approx((24_000_000 - 1_176_000) * 0.19, abs=100)
    # The deduction stops at 14,100 in 2026.
    rich = sum(row.tax for row in taxes.year("flat", 30, months_of(5_000_000)))
    assert rich == pytest.approx((60_000_000 - 1_410_000) * 0.19, abs=100)
    # Lump sum 3% of sales, less half of the health insurance. Above 60,000 and 300,000 a year it grows.
    lump = taxes.year("lump", 30, months_of(0, 2_600_000))
    assert [row.health for row in lump[:3]] == [49_835, 49_835, 83_058] and lump[-1].health == 149_504
    assert sum(row.tax for row in taxes.year("company", 30, months_of(1_000_000))) == 1_080_000
    assert taxes.year("company", 30, months_of(1_000_000))[0].health == 0


def test_a_bad_month_lowers_the_next_tax_but_not_the_insurance():
    months = [taxes.MonthIncome(date(2026, 1, 1), 1_000_000, 0), taxes.MonthIncome(date(2026, 2, 1), -1_000_000, 0),
              taxes.MonthIncome(date(2026, 3, 1), 1_000_000, 0), taxes.MonthIncome(date(2026, 4, 1), 1_000_000, 0)]
    rows = taxes.year("flat", 30, months)
    assert rows[0].tax > 0 and rows[1].tax == 0 and rows[2].tax == 0 and rows[3].tax > 0
    assert rows[1].health == 43_254 == rows[2].health
    assert taxes.health_lowest(date(2027, 1, 1)) == 43_254 and taxes.health_lowest(date(2027, 2, 1)) == 44_550


def test_the_money_in_the_bank_day_by_day():
    ledger = books([], [bill("rent", 100_000, date(2026, 5, 20), monthly=True), bill(
        "goods", 200_000, date(2026, 12, 2), vat=5, due=date(2026, 12, 30)), bill(
        "income", 50_000, date(2026, 12, 2), due=date(2027, 1, 8)), bill(
        "income", 70_000, date(2026, 11, 2), due=date(2026, 12, 1)), bill(
        "ads", 10_000, date(2026, 12, 2), due=date(2026, 12, 10), paid_on=date(2026, 12, 9))],
        cash=300_000, vat_payer=False, owner_pay=20_000)
    plan = ledger.cash(1)
    at = {point["day"]: point["balance"] for point in plan["points"]}
    assert at[date(2026, 12, 19)] == 300_000 and at[date(2026, 12, 20)] == 300_000 - 123_000
    assert at[date(2026, 12, 30)] == 177_000 - 210_000 and at[date(2027, 1, 1)] == -53_000
    assert (plan["low"], plan["low_on"]) == (-53_000 + 61_500 - 123_000, date(2027, 1, 20))
    assert plan["overdue_in"] == 86_100  # an invoice that is late is not counted: nobody knows when it comes
    assert [row["closing"] for row in plan["rows"]] == [-33_000, plan["end"]]
    for row in plan["rows"]:
        assert row["closing"] == pytest.approx(row["opening"] + sum(row[name] for name in accounting.FLOWS), abs=2)


def test_orders_bring_money_later_and_a_weak_month_is_worse():
    ledger = books(sales(YEAR), cash=0, payout_days=10)
    plan, weak = ledger.cash(3), ledger.cash(3, factor=0.8)
    assert plan["basis"] == "months" and weak["end"] < plan["end"]
    # 30 orders a month, 135.30 each, less goods 49.20 and 14.76 for sending; VAT of the same months goes out too.
    february = next(row for row in plan["rows"] if row["month"] == date(2027, 2, 1))
    assert february["sales"] == pytest.approx(30 * 13_530, rel=0.05)
    assert february["goods"] == pytest.approx(-30 * 4_920, rel=0.01)
    assert february["orders"] == pytest.approx(-30 * 1_476, rel=0.01)
    assert february["vat"] == -accounting._zloty(30 * (2_530 - 920 - 276))
    page = books(sales(YEAR), cash=1_000_000, reserve=100_000).cash_page(3)
    assert page["free"] == page["low"] - 100_000 and page["known"]
    assert books(sales(YEAR)).cash_page(3)["free"] is None


def test_stock_that_is_ordered_is_not_bought_twice():
    usual = books(sales(YEAR), cash=0).cash(2)
    waiting = books(sales(YEAR), [bill("goods", 120_000, date(2026, 12, 10), due=date(2027, 1, 5))], cash=0).cash(2)
    goods = [sum(row["goods"] for row in plan["rows"]) for plan in (usual, waiting)]
    assert goods[0] == pytest.approx(goods[1], abs=5)


def test_can_i_afford_it():
    ledger = books(sales(YEAR), cash=5_000_000, reserve=100_000)
    assert ledger.usual() == {"orders": 30, "order_profit": 5_800, "result": 174_000, "turnover": 330_000}
    cost = ledger.afford("monthly", 100_000)
    assert cost["result_after"] == 74_000 and cost["more_orders"] == 18 and cost["answer"] == "yes"
    assert cost["low"] <= cost["low_now"] and ledger.afford("monthly", 200_000)["answer"] == "no_profit"
    assert ledger.afford("once", 500_000)["back_in_months"] == 3
    assert ledger.afford("once", 6_500_000)["answer"] == "no_cash"
    loan = ledger.afford("loan", 1_000_000, percent=12, months=12)["loan"]
    assert loan["instalment"] == 88_849 and loan["cost"] == 12 * 88_849 - 1_000_000  # the annuity formula
    assert ledger.afford("loan", 1_200_000, months=12)["loan"] == {"instalment": 100_000, "total": 1_200_000, "cost": 0}
    assert books(sales(YEAR)).afford("monthly", 100)["answer"] == "profit_only"
    assert books(sales(YEAR), cash=-900_000_000).afford("once", 100)["answer"] == "short_already"
    extra = ledger.cash(1, extras=[Extra(day=date(2026, 12, 17), amount=-7)])
    assert extra["end"] == ledger.cash(1)["end"] - 7


def test_key_figures():
    ledger = books(sales(YEAR), [bill("rent", 58_000, date(2026, 1, 1), monthly=True)], owner_pay=58_000)
    page = ledger.figures()
    assert page["now"]["gross_margin"] == pytest.approx(63.6) and page["now"]["order_value"] == 11_000
    assert page["break_even"]["needed"] == 10 and page["break_even"]["needed_with_pay"] == 20
    assert page["break_even"]["reached_on"] == date(2026, 12, 10) and page["before"]["result"] == page["now"]["result"]
    assert page["now"]["stock_days"] == round(1_000_000 * 91 / (90 * 4_000))
    young = books(sales({date(2026, 12, 1): 5})).figures()
    assert young["now"] is None and young["break_even"]["needed"] == 0
    assert books([]).figures()["empty"] and books([]).statement(6)["rows"][0]["turnover"] == 0


def test_forms_of_tax_are_compared_for_a_year():
    forms = books(sales(YEAR), tax_form="flat").compare_forms()
    totals = {row["form"]: row["total"] for row in forms["forms"]}
    assert forms["income"] == 12 * 174_000 and forms["best"] == "scale" and forms["saves"] == totals["flat"] - min(
        totals.values())
    assert books(sales(YEAR), tax_form="company").compare_forms() is None


def test_the_file_for_the_accountant():
    payloads = [order(2, datetime(2026, 12, 5, tzinfo=UTC), status="refunded"),
                order(1, datetime(2026, 11, 2, tzinfo=UTC))]
    text = books(payloads, [bill(name="=1+1", starts=date(2026, 12, 3)), bill(
        "income", 5_000, date(2026, 12, 4), name="Cafe", due=date(2026, 12, 20))]).month_csv(date(2026, 12, 1), "pl")
    assert text.splitlines() == [
        "\ufeffdata;rodzaj;numer lub nazwa;netto;VAT;brutto", "2026-12-03;koszt;'=1+1;-100,00;-23,00;-123,00",
        "2026-12-04;inny przychód;Cafe;50,00;11,50;61,50", "2026-12-05;sprzedaż;2;110,00;25,30;135,30",
        "2026-12-05;zwrot;2;-110,00;-25,30;-135,30"]


# --- through the API --------------------------------------------------------------------------------------------------

@pytest.fixture
def owner(make_client, world):
    client = make_client()
    client.headers.update(sign_in(client, "owner@a.example"))
    return client


@pytest.fixture
def shop(owner, world):
    created = owner.post(f"/organizations/{world['agency']}/example", json={"language": "en"})
    return f"/stores/{created.json()['store_id']}"


@pytest.mark.db
def test_the_example_shop_has_books(owner, shop):
    page = owner.get(shop + "/accounting?months=12").json()
    assert len(page["rows"]) == 12 and page["totals"]["turnover"] > 0 and page["tax_form"] == "flat"
    months = owner.get(shop + "/months?months=12").json()["rows"]
    for mine, theirs in zip(page["rows"], months, strict=True):
        assert mine["result"] - mine["income"] == theirs["kept"]
    taxes_page = owner.get(shop + "/accounting/taxes").json()
    assert taxes_page["set_aside"] > 0 and taxes_page["goods_from"] == "bills"
    assert len(taxes_page["forms"]["forms"]) == 3
    cash = owner.get(shop + "/accounting/cash?months=3").json()
    assert cash["known"] and cash["rows"][0]["opening"] == 1_850_000 and cash["weak"]["end"] < cash["end"]
    assert owner.get(shop + "/accounting/figures").json()["stock_value"] > 0
    afford = shop + "/accounting/afford?kind=loan&percent=9&months=24&amount="
    assert owner.get(afford + "1000000").json()["loan"]["cost"] > 0 and owner.get(afford + "0").status_code == 422
    month = advice.today().isoformat()[:7]
    assert owner.get(f"{shop}/accounting.csv?month={month}&language=en").text.startswith("\ufeffdate;kind;")
    assert owner.get(shop + "/accounting.csv?month=2026-13").status_code == 422


@pytest.mark.db
def test_settings_are_kept_one_form_at_a_time(owner, shop, platform):
    path = shop + "/accounting/settings"
    saved = owner.put(path, json={"vat_payer": False, "tax_form": "lump", "zus": 180_000}).json()
    assert saved["cash"] == 1_850_000 and saved["tax_form"] == "lump" and saved["vat_payer"] is False
    typed = owner.put(path, json={"vat_payer": True, "tax_form": "none", "cash": 5}).json()
    assert typed["cash_on"] == str(advice.today())
    after = owner.get(shop + "/accounting/taxes").json()["settings"]
    assert after["tax_form"] is None and after["vat_payer"] and after["zus"] == 180_000
    assert owner.put(path, json={"goods_vat": 7}).status_code == 422


@pytest.mark.db
def test_bills_are_paid_and_never_change_the_profit_twice(owner, shop):
    today = advice.today()
    before = owner.get(shop + "/profit?days=30").json()["other_costs"]["total"]
    body = {"name": " Beans  GmbH ", "category": "goods", "amount": 100_000, "vat": 5,
            "starts": (today - timedelta(days=3)).isoformat(), "due": (today - timedelta(days=1)).isoformat()}
    goods = owner.post(shop + "/bills", json=body).json()["id"]
    owner.post(shop + "/bills", json={**body, "name": "Cafe", "category": "income"})
    assert owner.get(shop + "/profit?days=30").json()["other_costs"]["total"] == before
    assert {item["name"] for item in owner.get(shop + "/expenses").json()["items"]} == {"Shop software"}
    owner.post(shop + "/bills", json={**body, "name": "Printer", "category": "other", "paid": True})
    assert owner.get(shop + "/profit?days=30").json()["other_costs"]["total"] == before + 100_000
    page = owner.get(shop + "/bills").json()
    mine = next(row for row in page["to_pay"] if row["id"] == goods)
    assert mine["name"] == "Beans GmbH" and mine["gross"] == 105_000 and mine["late"] == 1
    assert page["totals"]["pay_late"] == 105_000 and "Printer" in {row["name"] for row in page["paid"]}
    kinds = {step["kind"] for step in owner.get(shop + "/adviser").json()["steps"]}
    assert {"collect", "pay_late"} <= kinds
    assert owner.post(f"{shop}/bills/{goods}/paid", json={"paid": True}).json() == {"status": "paid"}
    assert goods not in {row["id"] for row in owner.get(shop + "/bills").json()["to_pay"]}
    assert owner.post(f"{shop}/bills/{goods}/paid", json={"paid": False}).status_code == 200
    assert owner.delete(f"{shop}/bills/{goods}").status_code == 200
    assert owner.delete(f"{shop}/bills/{goods}").status_code == 404
    assert owner.post(shop + "/bills", json={**body, "due": "2020-01-01"}).status_code == 422


@pytest.mark.db
def test_the_books_belong_to_the_owner_and_to_one_shop(owner, shop, make_client, world):
    other = make_client()
    paths = ("/accounting", "/accounting/taxes", "/accounting/cash", "/accounting/figures", "/bills", "/adviser",
             "/accounting.csv?month=2026-11", "/accounting/afford?kind=once&amount=100")
    for email in ("operator@a.example", "support@a.example"):
        headers = sign_in(other, email)
        for path in paths:
            assert other.get(shop + path, headers=headers).status_code == 403
        assert other.put(shop + "/accounting/settings", headers=headers, json={"cash": 1}).status_code == 403
    first = owner.get(shop + "/bills").json()["to_pay"][0]["id"]
    elsewhere = f"/stores/{world['oakline']}/bills/{first}"
    assert owner.delete(elsewhere).status_code == 404
    assert owner.post(elsewhere + "/paid", json={"paid": True}).status_code == 404
    assert owner.get(f"/stores/{world['bergwerk']}/accounting").json()["code"] == "unsupported_currency"
    assert owner.get(f"/stores/{world['oakline']}/accounting/cash").json()["empty"]
