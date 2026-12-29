"""Sales now and before, sets, the most an ad may cost, and products the shop does not sell yet."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from commerceflow.llm.fake import FakeProvider
from conftest import sign_in

from agentready_gateway import advice, connector, growth, profit

NOW = datetime(2026, 12, 23, 12, tzinfo=UTC)  # a Wednesday, 13:00 in Poland
COSTS = connector.OrderCosts(carrier=1300, packaging=150, payment_bps=150)


def sold(number, *lines, days_ago=1.0, status="completed", refunds=(), shipping=0):
    lines = [{"line_id": str(index), "sku": sku, "label": sku.title(), "qty": qty, "net_sales": net,
              "unit_cost": cost} for index, (sku, qty, net, cost) in enumerate(lines, 1)]
    net = sum(line["net_sales"] for line in lines) + shipping
    return {"order_id": f"O-{number}", "occurred_at": (NOW - timedelta(days=days_ago)).isoformat(), "status": status,
            "shipping": shipping, "charged": round(net * 1.23), "refund_unassigned": False, "refunds": list(refunds),
            "lines": lines}


def checked(payloads, stock=None):
    payloads = sorted(payloads, key=lambda payload: payload["occurred_at"], reverse=True)
    return growth.sales_check(payloads, profit.calculate(payloads, COSTS, [])["orders"], stock or {}, NOW)


def test_products_are_compared_with_the_same_number_of_days_before():
    kawa, kubek, miod, syrop = (("KAWA", 1, 10_000, 6000), ("KUBEK", 1, 5000, 2000), ("MIOD", 1, 4000, 1000),
                                ("SYROP", 1, 3000, 1000))
    payloads = [*(sold(index, kawa, days_ago=5) for index in range(10)), sold(10, kawa, days_ago=59.5),
                *(sold(20 + index, kubek, days_ago=40) for index in range(10)), sold(30, kubek, days_ago=3),
                *(sold(40 + index, miod, days_ago=35) for index in range(4)), sold(50, syrop, days_ago=2)]
    result = checked(payloads, {"MIOD": 7})
    rows = {row["sku"]: row for row in result["products"]}
    assert result["days"] == 30 and result["products"][0]["sku"] == "MIOD"
    assert {sku: row["state"] for sku, row in rows.items()} == {
        "KAWA": "growing", "KUBEK": "falling", "MIOD": "stopped", "SYROP": "new"}
    assert (rows["KAWA"]["sold"], rows["KAWA"]["before"], rows["MIOD"]["stock"]) == (10, 1, 7)
    assert rows["KAWA"]["profit"] == 10 * (10_000 - 6000 - 1300 - 150 - 185)
    assert result["totals"]["now"]["orders"] == 12 and result["totals"]["before"]["orders"] == 15


@pytest.mark.parametrize(("now", "before", "state"), [
    (6, 4, "steady"), (10, 4, "growing"), (45, 30, "growing"), (31, 30, "steady"), (0, 2, "steady"),
    (0, 3, "stopped"), (1, 0, "new"), (0, 0, "steady"), (4, 10, "falling"), (110, 100, "steady")])
def test_a_small_change_is_not_a_trend(now, before, state):
    assert growth._state(now, before) == state


def test_a_short_history_is_compared_in_shorter_halves_or_not_at_all():
    line = ("KAWA", 1, 10_000, 6000)
    assert checked([sold(1, line, days_ago=19.5), sold(2, line)])["days"] == 10
    assert checked([sold(1, line, days_ago=9), sold(2, line)]) == {"days": None, "products": [], "totals": None}
    assert checked([])["days"] is None


def test_returned_pieces_count_from_part_and_full_refunds():
    line = ("KAWA", 2, 20_000, 6000)
    back = {"refund_id": "R1", "line_id": "1", "occurred_at": NOW.isoformat(), "qty": 1, "amount": 10_000}
    payloads = [sold(1, line, refunds=[back]), sold(2, line, status="refunded"), sold(3, line, days_ago=59)]
    [row] = checked(payloads)["products"]
    assert (row["returned"], row["returned_percent"], row["many_returns"], row["sold"]) == (3, 75, True, 1)


def test_shopping_hours_use_polish_time_and_whole_weeks():
    line = ("KAWA", 1, 10_000, 6000)
    payloads = [sold(1, line, days_ago=1), sold(2, line, days_ago=8), sold(3, line, days_ago=15.5)]
    result = growth.shopping_hours(payloads, NOW)
    assert (result["weeks"], result["orders"], result["enough"]) == (2, 2, False)
    assert (result["best_day"], result["best_block"]) == (1, 4) and result["cells"][1][4] == 2  # Tuesday, 12 to 15
    assert growth.shopping_hours([sold(1, line)], NOW) is None


def books(payloads):
    report = profit.summary(payloads, COSTS, [], 30, NOW)
    known = {"KAWA": 6000, "KUBEK": 2000}
    return advice.product_plan(payloads, report, [], known, COSTS, margin=20, cover=30, vat=23, now=NOW), report


def test_a_set_pays_for_one_parcel():
    kawa, kubek = ("KAWA", 1, 10_000, 6000), ("KUBEK", 1, 5000, 2000)
    payloads = [sold(1, kawa, kubek), sold(2, kubek, kawa), sold(3, kawa), sold(4, kawa, ("MIOD", 1, 100, 10))]
    plan, report = books(payloads)
    result = growth.together(payloads, plan, report, COSTS, 10)
    [row] = result["pairs"]
    assert [item["sku"] for item in row["products"]] == ["KUBEK", "KAWA"] and (row["times"], row["orders"]) == (2, 2)
    assert row["price"] == 12_300 + 6150 and row["offer"] == 16_605 and result["parcel"] == 1450
    assert row["left"] == 13_500 - 8000 - 1450 - 249
    assert row["more"] == row["left"] - (10_000 - 6000 - 1450 - 185) and row["better"] == "Kawa"
    net = row["lowest"] / 1.23
    assert net - 8000 - 1450 - row["lowest"] * 0.015 == pytest.approx(0, abs=1)


def test_an_ad_may_cost_what_the_product_leaves():
    plan, _ = books([sold(1, ("KAWA", 1, 10_000, 6000)), sold(2, ("KUBEK", 1, 3500, 2000))])
    result = growth.ads(plan, COSTS, click=40, buyers_bps=200, budget=50_000)
    rows = {row["sku"]: row for row in result["products"]}
    assert result["per_sale"] == 2000 and result["sales"] == 25
    left = 10_000 - 6000 - 1450 - 185
    assert rows["KAWA"] == {**rows["KAWA"], "left": left, "after_ads": left - 2000, "most_per_click": left // 50,
                            "budget_result": 25 * left - 50_000, "state": "good"}
    assert rows["KUBEK"]["state"] == "never" and rows["KUBEK"]["most_per_click"] == 0


IDEA = {"name": " Kawa  mrożona ", "cost": 4000, "price": 9840, "vat": 23, "delivery": 1300, "delivery_paid": 0,
        "packaging": 200, "payment_bps": 150, "returns_percent": 5, "quantity": 50, "ads": 30_000, "buyers_bps": 200}


def test_a_new_product_is_calculated_one_cost_at_a_time():
    result = growth.check_product(growth.ProductCheck(**IDEA, allegro_bps=1100))
    own, allegro = result["channels"]
    assert own["steps"] == {"price": 8000, "delivery_paid": 0, "goods": -4000, "delivery": -1300, "packaging": -200,
                            "fee": -148, "returns": -200}
    assert own["left"] == 2152 and own["state"] == "good" and result["best"] == "own"
    assert allegro["steps"]["fee"] == -1082 and allegro["left"] == 1218
    assert result["spend"] == 50 * 4000 + 30_000
    assert own["most_ads"] == 50 * 2152 and own["result"] == 50 * 2152 - 30_000
    assert own["most_per_click"] == 43 and own["pieces_ads"] == 14
    assert own["pieces_back"] == 38 and 37 * (2152 + 4000) < result["spend"] <= 38 * (2152 + 4000)
    assert allegro["pieces_back"] == 45


@pytest.mark.parametrize("extra", [{}, {"delivery_paid": 1500}, {"vat": 8, "returns_percent": 20}, {"vat": 0}])
def test_the_lowest_price_for_a_new_product_leaves_nothing(extra):
    idea = growth.ProductCheck(**{**IDEA, **extra}, allegro_bps=1200)
    for index, channel in enumerate(growth.check_product(idea)["channels"]):
        at = lambda price: growth.check_product(idea.model_copy(update={"price": price}))["channels"][index]  # noqa: B023, E731
        assert abs(at(channel["lowest_price"])["left"]) <= 2
        assert at(channel["target_price"])["margin_percent"] == pytest.approx(20, abs=0.1)


def test_a_new_product_that_cannot_earn_says_so():
    result = growth.check_product(growth.ProductCheck(**{**IDEA, "price": 5000, "ads": 0}))["channels"][0]
    assert result["state"] == "loss" and result["most_ads"] == 0 and result["pieces_back"] is None
    much = growth.check_product(growth.ProductCheck(**{**IDEA, "ads": 200_000}))["channels"][0]
    assert much["state"] == "ads" and much["result"] < 0
    assert growth.check_product(growth.ProductCheck(**IDEA, amazon_bps=9000))["channels"][1]["lowest_price"] is None


# --- through the API --------------------------------------------------------------------------------------------------

FIND = {"name": "Milk frother", "why": "Coffee buyers use milk.", "buyers": "People who make coffee at home.",
        "reach": "Coffee groups on Facebook.", "sell": ["own_shop", "allegro"], "buy": "wholesaler",
        "search_pl": "spieniacz do mleka", "search_en": "milk frother", "test": "Order a few pieces first.",
        "risk": "It is electric, so check the safety papers."}


@pytest.fixture
def example(make_client, world):
    answers = []
    client = make_client(provider=FakeProvider(responder=lambda _s, user, _n: (
        answers.append(json.loads(user)), {"ideas": [FIND]})[1]))
    client.headers.update(sign_in(client, "owner@a.example"))
    store = client.post(f"/organizations/{world['agency']}/example", json={"language": "en"}).json()["store_id"]
    return client, f"/stores/{store}", answers


def test_ideas_are_saved_and_calculated_again(example):
    client, path, _ = example
    empty = client.get(path + "/ideas").json()
    assert empty["items"] == [] and empty["usual"]["delivery"] == 1300 and empty["usual"]["payment_bps"] == 150
    assert client.post(path + "/ideas/check", json=IDEA).json()["channels"][0]["left"] == 2152
    assert client.get(path + "/ideas").json()["items"] == []  # a check saves nothing
    number = client.post(path + "/ideas", json=IDEA).json()["id"]
    [saved] = client.get(path + "/ideas").json()["items"]
    assert saved["idea"]["name"] == "Kawa mrożona" and saved["channels"][0]["left"] == 2152
    assert client.delete(f"{path}/ideas/{number}").status_code == 200
    assert client.delete(f"{path}/ideas/{number}").status_code == 404
    for wrong in ({"price": 0}, {"vat": 7}, {"name": " "}, {"returns_percent": 91}, {"extra": 1}):
        assert client.post(path + "/ideas", json={**IDEA, **wrong}).status_code == 422


def test_a_store_keeps_a_limited_number_of_ideas(example, monkeypatch):
    client, path, _ = example
    monkeypatch.setattr(growth, "MAX_IDEAS", 1)
    assert client.post(path + "/ideas", json=IDEA).status_code == 201
    assert client.post(path + "/ideas", json=IDEA).json()["code"] == "too_many_ideas"


def test_only_the_owner_of_this_shop_can_open_these_pages(example, make_client, world):
    client, path, _ = example
    number = client.post(path + "/ideas", json=IDEA).json()["id"]
    for person, status in (("operator@a.example", 403), ("support@a.example", 403), ("owner@b.example", 404)):
        headers = sign_in(client, person)
        for page in ("/sales", "/together", "/ads", "/ideas", "/months"):
            assert client.get(path + page, headers=headers).status_code == status
        assert client.post(path + "/ideas", json=IDEA, headers=headers).status_code == status
        assert client.delete(f"{path}/ideas/{number}", headers=headers).status_code == status
        assert client.post(path + "/ai/find-products", json={}, headers=headers).status_code == status
    # The number of an idea of another shop opens nothing.
    other = client.post(f"/organizations/{world['agency']}/stores", json={"name": "Second", "kind": "test"}).json()
    assert client.delete(f"/stores/{other['store_id']}/ideas/{number}").status_code == 404


def test_a_new_shop_has_empty_pages_and_no_errors(example, world):
    client, _, _ = example
    created = client.post(f"/organizations/{world['agency']}/stores", json={"name": "New", "kind": "test"}).json()
    path = f"/stores/{created['store_id']}"
    assert client.get(path + "/sales").json() == {
        "days": None, "products": [], "totals": None, "hours": None, "orders": 0}
    assert client.get(path + "/together").json()["pairs"] == [] and client.get(path + "/ads").json()["products"] == []
    assert client.get(path + "/ideas").json()["usual"]["returns_percent"] == 0
    assert client.post(path + "/ai/find-products", json={}).json()["code"] == "nothing_to_start_from"
    assert client.post(path + "/ai/find-products", json={"wish": "gifts for coffee drinkers"}).status_code == 200


def test_the_finder_sends_products_and_no_profit_or_order(example):
    client, path, sent = example
    result = client.post(path + "/ai/find-products", json={"wish": "gifts under 100 PLN", "language": "en"}).json()
    assert result["ideas"] == [FIND]
    assert set(sent[0]) == {"shop", "wish_of_the_owner"} and sent[0]["wish_of_the_owner"] == "gifts under 100 PLN"
    text = json.dumps(sent[0]["shop"])
    assert "Ceramic dripper" in sent[0]["shop"]["growing"] and "profit" not in text and "T-1" not in text


@pytest.mark.parametrize("wrong", [{"why": "Sells 5000 pieces a month."}, {"name": "Ceramic dripper"},
                                   {"sell": ["ebay"]}])
def test_the_finder_refuses_invented_figures_and_products_the_shop_has(make_client, world, wrong):
    client = make_client(provider=FakeProvider(responder=lambda *_: {"ideas": [{**FIND, **wrong}]}))
    client.headers.update(sign_in(client, "owner@a.example"))
    store = client.post(f"/organizations/{world['agency']}/example", json={"language": "en"}).json()["store_id"]
    assert client.post(f"/stores/{store}/ai/find-products", json={}).status_code == 502
