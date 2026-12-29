"""One source of orders for the calculators and the simulation: the shop, a file, or the example."""

from datetime import date, timedelta

import pytest
from conftest import sign_in

from agentready_gateway import connector, numbers

pytestmark = pytest.mark.db
COSTS = connector.OrderCosts(carrier=1500, packaging=200, payment_bps=200)


def row(order="A1", day="2026-12-01", **more):
    return {"order": order, "day": day, "product": "Mug", "sales": 10_000, "goods": 4_000, **more}


def upload(rows, **more):
    return {"name": "orders.csv", "rows": rows, **more}


def test_a_file_becomes_orders():
    rows = [row(shipping=1_200), row(product="Lamp", sales=20_000, goods=9_000, shipping=1_200, refund=5_000, buyer=3),
            row("A2", carrier=0, packaging=0, payment=0, stock=7)]
    data = numbers.from_file(upload(rows, vat=23), COSTS)
    first, second = data["orders"]
    # The delivery stands in both lines and counts once. The fee is 2% of what the shopper paid, VAT included.
    assert (first["sales"], first["shipping"], first["goods"], first["refunds"]) == (30_000, 1_200, 13_000, 5_000)
    assert first["payment"] == round(31_200 * 1.23 * 0.02) and first["carrier"] == 1_500 and first["buyer"] == 3
    assert first["profit"] == 30_000 + 1_200 - 5_000 - 13_000 - 1_500 - 200 - first["payment"]
    assert second["profit"] == 6_000 and data["stock"] == {"Mug": 7}


def test_goods_without_a_price_use_the_share_or_leave_the_order_out():
    rows = [row(goods=None), row("A2")]
    assert numbers.from_file(upload(rows, goods_percent=60), COSTS)["orders"][0]["goods"] == 6_000
    left = numbers.from_file(upload(rows), COSTS)
    assert [order["id"] for order in left["orders"]] == ["A2"] and left["no_cost"] == 1 and left["missing"] == ["Mug"]


def test_the_example_is_the_same_all_day():
    numbers.example.cache_clear()
    once = numbers.example(date(2026, 12, 25))["orders"]
    numbers.example.cache_clear()
    assert numbers.example(date(2026, 12, 25))["orders"] == once and len(once) > 230
    assert any(order["profit"] < 0 for order in once)


def test_the_owner_chooses_the_source(make_client, world):
    client, headers = make_client(), None
    headers = sign_in(client, "owner@a.example")
    url = f"/stores/{world['oakline']}/numbers"
    first = client.get(url, headers=headers).json()
    assert first["source"] == "example" and first["sources"] == {"shop": 0, "file": None} and first["before"]
    assert 60 < len(first["orders"]) < 130 and first["products"][0]["name"] and first["currency"] == "PLN"

    rows = [row(f"A{index}", (date(2026, 9, 1) + timedelta(days=index)).isoformat()) for index in range(60)]
    saved = client.put(f"{url}/file", headers=headers, json=upload(rows, left_out=2)).json()
    assert saved == {"rows": 60, "orders": 60}
    mine = client.get(f"{url}?days=30", headers=headers).json()  # counted back from the newest order of the file
    assert mine["source"] == "file" and mine["sources"]["file"]["orders"] == 60 and mine["left_out"] == 2
    assert (mine["from"], mine["to"], len(mine["orders"])) == ("2026-10-01", "2026-10-30", 30)
    assert mine["before"] == {"orders": 30, "sales": 300_000, "profit": 180_000}
    assert len(client.get(f"{url}?days=0", headers=headers).json()["orders"]) == 60
    assert client.get(f"{url}?source=example", headers=headers).json()["source"] == "example"

    bergwerk = f"/stores/{world['bergwerk']}/numbers"  # a shop that sells in EUR has no connection, a file works
    assert client.get(bergwerk, headers=headers).json()["currency"] == "EUR"
    assert client.delete(f"{url}/file", headers=headers).status_code == 200
    assert client.delete(f"{url}/file", headers=headers).status_code == 404


@pytest.mark.parametrize("bad", [
    upload([]), upload([row(goods=None)]), upload([row(day="yesterday")]), upload([row(sales=-1)]),
    upload([{**row(), "email": "kasia@example.com"}]), upload([row(buyer="kasia@example.com")]),
])
def test_a_bad_file_or_one_with_people_is_refused(make_client, world, bad):
    client = make_client()
    headers = sign_in(client, "owner@a.example")
    assert client.put(f"/stores/{world['oakline']}/numbers/file", headers=headers, json=bad).status_code == 422


def test_only_the_owner_sees_the_numbers(make_client, world):
    client = make_client()
    for email, status in (("operator@a.example", 403), ("support@a.example", 403), ("owner@b.example", 404)):
        headers = sign_in(client, email)
        for path in ("numbers", "numbers/simulation"):
            assert client.get(f"/stores/{world['oakline']}/{path}", headers=headers).status_code == status


def test_the_simulation_starts_from_real_orders_and_costs(make_client, world):
    client = make_client()
    headers = sign_in(client, "owner@a.example")
    root = f"/stores/{world['oakline']}"
    for name, category, amount in (("Google", "ads", 100_000), ("Rent", "rent", 200_000), ("Ewa", "people", 400_000)):
        cost = {"name": name, "category": category, "amount": amount, "monthly": True, "starts": "2026-01-01"}
        assert client.post(f"{root}/expenses", headers=headers, json=cost).status_code == 201
    # A year and a bit: one order a day, three a day in every December.
    begin = date(2025, 9, 1)
    rows = [row(f"{day}-{number}", (begin + timedelta(days=day)).isoformat(), shipping=1_000, carrier=1_500,
                packaging=100, payment=110, refund=1_000)
            for day in range(487) for number in range(3 if (begin + timedelta(days=day)).month == 12 else 1)]
    assert client.put(f"{root}/numbers/file", headers=headers, json=upload(rows)).status_code == 200
    plan = client.get(f"{root}/numbers/simulation", headers=headers).json()
    values = plan["values"]
    assert plan["source"] == "file" and plan["full_months"] == 16 and plan["days"] == 90
    assert values["basket"] == 10_000 and values["goods"] == 40 and values["returns"] == 10
    assert (values["delivery"], values["shipping"], values["packaging"], values["payment"]) == (1_500, 1_000, 100, 1.0)
    outside = [values[name] for name in ("ads", "fixed", "wages")]
    assert outside == pytest.approx([100_000, 200_000, 400_000], rel=.04)
    assert plan["season"].index(max(plan["season"])) == 11 and plan["saved"] == {}

    typed = {"cash": 1_500_000, "estimate": {"orders": 120, "goods": 55.5}}
    assert client.put(f"{root}/numbers/simulation", headers=headers, json=typed).status_code == 200
    again = client.get(f"{root}/numbers/simulation?source=example", headers=headers).json()
    assert again["saved"] == typed and again["source"] == "example" and again["values"]["orders"] > 50
    assert client.put(f"{root}/numbers/simulation", headers=headers, json={"estimate": {"x": "y"}}).status_code == 422
