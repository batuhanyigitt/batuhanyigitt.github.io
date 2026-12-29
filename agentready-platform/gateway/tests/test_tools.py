"""Prices and stock, other costs and the goal, campaign results, open problems, questions and texts, and people."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from commerceflow.llm.fake import FakeProvider
from conftest import PASSWORD, choose_password, sign_in

from agentready_gateway import advice, connector
from agentready_gateway.insights import CatalogDay, CatalogItem

NOW = datetime(2026, 12, 23, 12, tzinfo=UTC)
COSTS = connector.OrderCosts(carrier=1300, packaging=150, payment_bps=150)


def expense(amount, starts, *, monthly=True, ends=None, category="rent"):
    return {"name": "Biuro", "category": category, "amount": amount, "monthly": monthly, "starts": starts, "ends": ends}


def order(day, profit, revenue=10_000):
    return {"order_date": f"{day.isoformat()}T12:00:00+01:00", "net_revenue": revenue, "contribution": profit}


def test_monthly_costs_count_by_day_and_single_costs_once():
    first, last = date(2026, 11, 16), date(2026, 12, 15)
    # 15 of 30 November days and 15 of 31 December days
    assert advice.other_costs([expense(3000, date(2026, 1, 1))], first, last)["total"] == 1500 + 1452
    assert advice.other_costs([expense(3000, date(2026, 12, 15))], first, last)["total"] == 97
    assert advice.other_costs([expense(3000, date(2026, 1, 1), ends=date(2026, 11, 20))], first, last)["total"] == 500
    assert advice.other_costs([expense(3000, date(2026, 1, 1), ends=date(2026, 11, 1))], first, last)["total"] == 0
    once = expense(700, date(2026, 12, 1), monthly=False, category="ads")
    assert advice.other_costs([once], first, last) == {
        "total": 700, "ads": 700, "items": [{"name": "Biuro", "category": "ads", "amount": 700}]}
    assert advice.other_costs([once], first, date(2026, 11, 30))["total"] == 0


def test_the_goal_counts_costs_that_are_still_to_come():
    day = date(2026, 12, 21)
    result = advice.month([order(date(2026, 12, 1), 40_000), order(date(2026, 11, 30), 99_999)],
                          [expense(31_000, date(2026, 1, 1))], 100_000, day)
    assert result["orders"] == 1 and result["profit"] == 40_000 - 21_000
    assert (result["percent"], result["expected"], result["days_left"]) == (19, 67_741, 10)
    # 81,000 to the goal and 10,000 of rent for ten more days
    assert result["needed_per_day"] == 9_100
    assert advice.month([], [], None, day)["needed_per_day"] is None
    assert advice.month([], [], 100, date(2026, 12, 31))["needed_per_day"] is None


def sold(number, sku, qty, net, *, days_ago=1, shipping=0, unit_cost=None):
    return {"order_id": f"O-{number}", "occurred_at": (NOW - timedelta(days=days_ago)).isoformat(),
            "status": "completed", "shipping": shipping, "charged": round((net + shipping) * 1.23),
            "refund_unassigned": False, "refunds": [],
            "lines": [{"line_id": "1", "sku": sku, "label": sku.title(), "qty": qty, "net_sales": net,
                       "unit_cost": unit_cost}]}


def plan(payloads, catalog, costs, **options):
    from agentready_gateway import profit
    report = profit.summary(payloads, COSTS, [], 30, NOW)
    return advice.product_plan(payloads, report, catalog, costs, COSTS, now=NOW,
                               **{"margin": 20, "cover": 30, "vat": 23, **options})


def test_the_lowest_price_really_earns_nothing_and_the_target_price_earns_the_margin():
    payloads = [sold(1, "KAWA", 2, 20_000, days_ago=29, unit_cost=6000), sold(2, "KAWA", 1, 10_000, unit_cost=6000)]
    result = plan(payloads, [], {"KAWA": 6000})
    row = result["products"][0]
    assert result["overhead"] == 967  # two orders cost 29.00 PLN to send and pack, for three pieces
    for gross, margin in ((row["lowest_price"], 0), (row["target_price"], 0.2)):
        net = gross / 1.23
        assert net - 6000 - 967 - gross * 0.015 == pytest.approx(net * margin, abs=1)
    assert row["price"] == 12_300 and row["price_state"] == "good" and not row["listed"]
    assert plan(payloads, [], {"KAWA": 9500})["products"][0]["price_state"] == "loss"
    assert plan(payloads, [], {"KAWA": 7500})["products"][0]["price_state"] == "low"
    # A product cannot keep 99% after a payment fee: there is no such price.
    assert plan(payloads, [], {"KAWA": 6000}, margin=99)["products"][0]["target_price"] is None


def test_label_prices_are_the_round_ones():
    from agentready_gateway.insights import net_amount
    for price in (4500, 8900, 19_999, 1999, 12_300, 4990):
        assert advice.shelf_price(net_amount(price, 2300), 23) == price
    assert advice.shelf_price(1000, 0) == 1000


def test_stock_lasts_as_long_as_the_sales_say():
    items = {"KAWA": (10_000, 3), "HERBATA": (5000, 40), "KUBEK": (5000, 0), "MIOD": (5000, None), "SYROP": (5000, 0)}
    catalog = [CatalogDay(source="snapshot", day="2026-12-23", currency="PLN", items={
        sku: CatalogItem(net_unit_price=price, stock=stock, label=sku.title())
        for sku, (price, stock) in items.items()})]
    payloads = [sold(1, "KAWA", 9, 90_000, days_ago=29, unit_cost=6000), sold(2, "SYROP", 1, 5000, unit_cost=100)]
    result = plan(payloads, catalog, {"HERBATA": 2000}, cover=60)
    rows = {row["sku"]: row for row in result["products"]}
    assert (rows["KAWA"]["stock_state"], rows["KAWA"]["days_left"], rows["KAWA"]["order_more"]) == ("soon", 10, 15)
    assert rows["HERBATA"]["stock_state"] == "idle" and result["idle"] == 80_000
    assert rows["KUBEK"]["stock_state"] == "empty" and rows["SYROP"]["stock_state"] == "out"
    assert rows["MIOD"]["stock_state"] == "untracked" and rows["MIOD"]["price_state"] == "no_cost"


def test_a_campaign_is_compared_with_the_same_number_of_days_before():
    campaign = {"starts": date(2026, 12, 10), "ends": date(2026, 12, 14), "ad_spend": 500}
    orders = [order(date(2026, 12, 4), 9000), order(date(2026, 12, 5), 1000), order(date(2026, 12, 9), 1000),
              *(order(date(2026, 12, 10), 700) for _ in range(5))]
    result = advice.campaign_result(orders, campaign, date(2026, 12, 23), date(2026, 9, 25))
    assert result["days"] == 5 and result["before"]["profit"] == 2000 and result["during"]["orders"] == 5
    assert result["change"] == 3500 - 2000 - 500 and result["comparable"]
    running = advice.campaign_result(orders, campaign, date(2026, 12, 11), date(2026, 9, 25))
    assert running["days"] == 2 and running["before"]["orders"] == 1
    assert advice.campaign_result(orders, campaign, date(2026, 12, 9), date(2026, 9, 25)) is None
    assert advice.campaign_result(orders, campaign, date(2026, 12, 23), date(2026, 12, 6)) is None


# --- through the API --------------------------------------------------------------------------------------------------

@pytest.fixture
def owner(make_client, world):
    text = {"title": "Kawa", "text": "Świeżo palona, 250 g."}
    client = make_client(provider=FakeProvider(
        responder=lambda _s, _u, name: text if name == "write" else {
            "calculate": [], "answer": "KAWA earned the most.", "save": {
                "kind": "nothing", "name": "", "category": "other", "amount_without_vat": 0, "vat_percent": 0,
                "bill_date": "", "pay_by": ""}}))
    client.headers.update(sign_in(client, "owner@a.example"))
    return client


@pytest.fixture
def shop(owner, world):
    created = owner.post(f"/organizations/{world['agency']}/stores",
                         json={"name": "Test", "kind": "test", "sample": "coffee"}).json()
    path = f"/stores/{created['store_id']}"
    assert owner.post(path + "/test/orders", json={"count": 200, "days": 60}).status_code == 201
    return path


@pytest.mark.db
def test_other_costs_goal_and_profit(owner, shop):
    today = advice.today()
    ads = {"name": " Google  Ads ", "category": "ads", "amount": 50_000, "monthly": False, "starts": today.isoformat()}
    first = owner.post(shop + "/expenses", json=ads).json()["id"]
    rent = owner.post(shop + "/expenses", json={**ads, "name": "Biuro", "category": "rent", "monthly": True,
                                                "starts": (today - timedelta(days=90)).isoformat()}).json()["id"]
    assert owner.put(shop + "/goal", json={"goal": 10_000_000}).json() == {"goal": 10_000_000}
    state = owner.get(shop + "/expenses").json()
    assert {item["name"] for item in state["items"]} == {"Google Ads", "Biuro"} and state["month"]["goal"] == 10_000_000
    other = owner.get(shop + "/profit?days=30").json()["other_costs"]
    assert other["ads"] == 50_000 and 95_000 < other["total"] < 105_000
    assert owner.post(f"{shop}/expenses/{first}/stop").status_code == 404  # a single cost cannot be stopped
    assert owner.post(f"{shop}/expenses/{rent}/stop").status_code == 200
    assert owner.delete(f"{shop}/expenses/{first}").status_code == 200
    assert owner.delete(f"{shop}/expenses/{first}").status_code == 404
    assert owner.put(shop + "/goal", json={"goal": None}).status_code == 200
    owner.post(shop + "/test/order", json={"lines": [{"sku": "ESPRESSO-BLEND-1-KG", "qty": 1}],
                                           "coupon": {"kind": "percent", "value": 50}})
    kinds = {item["kind"] for item in owner.get(shop + "/attention").json()["items"]}
    assert "losing_orders" in kinds and "goal" not in kinds


@pytest.mark.db
def test_prices_and_stock_of_a_test_shop(owner, shop, world):
    result = owner.get(shop + "/plan?margin=30&cover=45&vat=23").json()
    assert len(result["products"]) == 8 and result["catalog"] and result["overhead"] > 0
    mill = next(row for row in result["products"] if row["sku"] == "MLYNEK-RECZNY-STALOWY")
    assert mill["price"] == 19_900 and mill["cost"] == 14_800 and mill["price_state"] in {"low", "loss"}
    assert mill["target_price"] > mill["lowest_price"] > 18_204
    assert owner.get(shop + "/plan?margin=95").status_code == 422
    assert owner.get(f"/stores/{world['bergwerk']}/plan").json()["code"] == "unsupported_currency"


@pytest.mark.db
def test_a_campaign_can_be_tried_in_a_test_shop_only(owner, shop, world, platform):
    today = advice.today()
    body = {"name": "Black Week", "kind": "percent", "value": 40, "ad_spend": 10_000,
            "starts": (today - timedelta(days=10)).isoformat(), "ends": (today - timedelta(days=4)).isoformat()}
    created = owner.post(shop + "/campaigns", json=body).json()["id"]
    before = owner.get(shop + "/campaigns").json()["items"][0]
    assert before["status"] == "finished" and before["result"]["days"] == 7
    sold = owner.post(f"{shop}/campaigns/{created}/simulate", json={"extra_percent": 100}).json()["orders"]
    after = owner.get(shop + "/campaigns").json()["items"][0]["result"]
    assert after["before"] == before["result"]["before"] and sold >= 2 * after["before"]["orders"]
    assert after["change"] < 0  # 40% off is a loss on these products
    assert "campaign" in {item["kind"] for item in owner.get(shop + "/attention").json()["items"]}
    # The result stays when its orders are gone.
    owner.delete(shop + "/insights/v1/orders")
    stored = platform.campaigns(int(shop.split("/")[-1]))[0]["result"]
    assert stored == after
    for wrong in ({"ends": (today + timedelta(days=60)).isoformat()}, {"value": 0}, {"value": 101},
                  {"ends": (today - timedelta(days=11)).isoformat()}):
        assert owner.post(shop + "/campaigns", json={**body, **wrong}).status_code == 422
    real = f"/stores/{world['oakline']}"
    kept = owner.post(real + "/campaigns", json=body).json()["id"]
    assert owner.post(f"{real}/campaigns/{kept}/simulate", json={}).json()["code"] == "not_a_test_shop"
    assert owner.post(f"{real}/campaigns/{created}/simulate", json={}).status_code in {404, 409}
    assert owner.delete(f"{real}/campaigns/{created}").status_code == 404
    assert owner.delete(f"{shop}/campaigns/{created}").status_code == 200


@pytest.mark.db
def test_questions_and_texts(owner, shop, world):
    answer = owner.post(shop + "/ai/ask", json={"question": "En iyi ürün hangisi?", "earlier": [
        {"question": "Merhaba", "answer": "Merhaba"}]})
    assert answer.json() == {"answer": "KAWA earned the most.", "calculated": [], "save": None}
    request = {"kind": "description", "product": "Kawa", "details": "250 g, palona w Łodzi"}
    assert owner.post(shop + "/ai/write", json=request).json()["title"] == "Kawa"
    # 250 is not among the facts now, so the text is refused.
    assert owner.post(shop + "/ai/write", json={**request, "details": ""}).json()["code"] == "ai_answer"
    assert owner.post(f"/stores/{world['bergwerk']}/ai/ask", json={"question": "Zysk?"}).status_code == 422


@pytest.mark.db
def test_only_the_owner_sees_the_books(owner, shop, make_client):
    other = make_client()
    for email in ("operator@a.example", "support@a.example"):
        headers = sign_in(other, email)
        for path in ("/plan", "/attention", "/expenses", "/campaigns"):
            assert other.get(shop + path, headers=headers).status_code == 403
        assert other.put(shop + "/goal", headers=headers, json={"goal": 1}).status_code == 403
        assert other.post(shop + "/ai/ask", headers=headers, json={"question": "Zysk?"}).status_code == 403
    stranger = sign_in(other, "owner@b.example")
    assert other.get(shop + "/plan", headers=stranger).status_code == 404


@pytest.mark.db
def test_an_owner_manages_the_team(owner, world, make_client):
    team = f"/organizations/{world['agency']}/people"
    added = owner.post(team, json={"name": "Ewa Nowak", "email": " Ewa@Sklep.pl ", "role": "operator"}).json()
    other = make_client()
    first, second = "ewa has a good password", "ewa has a better password"
    headers = choose_password(other, added["token"], first)
    assert other.get("/me", headers=headers).json()["organizations"][0]["role"] == "operator"
    assert other.get(team, headers=headers).status_code == 403
    again = owner.post(team, json={"name": "Ewa", "email": "ewa@sklep.pl", "role": "owner"})
    assert again.json()["code"] == "already_here"
    assert owner.patch(f"{team}/{added['id']}", json={"role": "support_agent"}).status_code == 200
    renewed = owner.post(f"{team}/{added['id']}/password").json()["token"]
    assert other.get("/me", headers=headers).status_code == 200  # the old password works until the link is used
    choose_password(other, renewed, second)
    assert other.get("/me", headers=headers).status_code == 401
    assert other.post("/auth/login", json={"email": "ewa@sklep.pl", "password": first}).status_code == 401
    listed = {row["email"]: row for row in owner.get(team).json()["people"]}
    assert listed["ewa@sklep.pl"]["role"] == "support_agent" and "password_hash" not in listed["ewa@sklep.pl"]
    me = world["owner@a.example"]
    for call in (owner.delete(f"{team}/{me}"), owner.patch(f"{team}/{me}", json={"role": "operator"}),
                 owner.post(f"{team}/{me}/password")):
        assert call.json()["code"] == "own_account"
    # An account of another company cannot be pulled in: its owner might know the password.
    guest = owner.post(team, json={"name": "B", "email": "owner@b.example", "role": "operator"})
    assert guest.status_code == 409 and guest.json()["code"] == "other_company"
    assert owner.delete(f"{team}/{added['id']}").status_code == 200
    assert other.post("/auth/login", json={"email": "ewa@sklep.pl", "password": second}).status_code == 200
    # Back in the team: the old password, which others may know, no longer works.
    back = owner.post(team, json={"name": "Ewa", "email": "ewa@sklep.pl", "role": "operator"}).json()
    assert back["id"] == added["id"] and back["token"]
    assert other.post("/auth/login", json={"email": "ewa@sklep.pl", "password": second}).status_code == 401
    assert owner.get(f"/organizations/{world['other']}/people").status_code == 404
    assert owner.post(team, json={"name": "X", "email": "not an address", "role": "operator"}).status_code == 422


@pytest.mark.db
def test_everyone_changes_their_own_password(make_client, world):
    client = make_client()
    here, elsewhere = sign_in(client, "support@a.example"), sign_in(client, "support@a.example")
    path, new = "/account/password", "a much better password 7"
    assert client.post(path, headers=here, json={"current": "wrong", "new": new}).json()["code"] == "wrong_password"
    assert client.post(path, headers=here, json={"current": PASSWORD, "new": "short"}).json()["code"] == "weak_password"
    assert client.post(path, headers=here, json={"current": PASSWORD, "new": new}).status_code == 200
    assert client.get("/me", headers=here).status_code == 200
    assert client.get("/me", headers=elsewhere).status_code == 401
    assert client.post("/auth/login", json={"email": "support@a.example", "password": new}).status_code == 200
    for _ in range(5):
        client.post(path, headers=here, json={"current": "wrong", "new": new})
    assert client.post(path, headers=here, json={"current": new, "new": PASSWORD}).status_code == 429
