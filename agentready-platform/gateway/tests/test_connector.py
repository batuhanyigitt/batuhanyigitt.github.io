"""The WordPress connector: keys, order storage without customer data, and the profit report built from it."""
from __future__ import annotations

import base64
import json
from datetime import UTC, datetime, timedelta

import pytest
from conftest import sign_in

from agentready_gateway import automation, connector, insights

NOW = datetime.now(UTC).replace(microsecond=0)


def sold(order_id="101", **change):
    line = {"line_id": "1", "sku": "KAWA", "label": "Kawa 250 g", "qty": 2, "net_sales": 20000, "unit_cost": 6000}
    return {"order_id": order_id, "occurred_at": (NOW - timedelta(days=2)).isoformat(), "status": "completed",
            "shipping": 1000, "charged": 25830, "lines": [line], "refunds": [], **change}


def refund(**change):
    return {"refund_id": "900", "line_id": "1", "occurred_at": NOW.isoformat(), "qty": 1, "amount": 10000,
            "shipping": 0, **change}


def test_report_uses_store_costs_refunds_and_order_fees():
    costs = connector.OrderCosts(carrier=1200, packaging=200, payment_bps=150)
    result = connector.report([sold(refunds=[refund()])], costs, [])
    parts = result["orders"][0]["breakdown"]
    assert parts == {"net_sales": 20000, "shipping_collected": 1000, "goods": -12000, "carrier": -1200,
                     "payment": -387, "packaging": -200, "refunds": -10000, "recovered_cost": 0, "extra_cost": 0}
    assert result["contribution"] == -2787 and result["labels"] == {"KAWA": "Kawa 250 g"}


def saved_cost(cost, since, sku="KAWA"):
    return {"sku": sku, "label": "", "unit_cost": cost, "valid_from": since}


def test_missing_cost_is_listed_and_a_saved_cost_fills_it():
    order = sold(lines=[{**sold()["lines"][0], "unit_cost": None}])
    result = connector.report([order], connector.OrderCosts(), [])
    assert result["contribution"] is None
    assert result["missing_costs"] == [{"sku": "KAWA", "label": "Kawa 250 g", "sold": 2}]
    # The order is two days old: yesterday's new cost does not touch it.
    costs = [saved_cost(7000, datetime(2000, 1, 1, tzinfo=UTC)), saved_cost(9000, NOW - timedelta(days=1))]
    result = connector.report([order], connector.OrderCosts(), costs)
    assert result["contribution"] == 7000 and not result["missing_costs"]
    # A cost WooCommerce recorded at the time of sale wins.
    assert connector.report([sold()], connector.OrderCosts(), costs)["contribution"] == 9000


def test_unplaceable_refunds_stay_out_of_the_total():
    result = connector.report([sold(), sold("102", status="refunded"), sold("103", refund_unassigned=True)],
                              connector.OrderCosts(), [])
    assert result["accepted_orders"] == 1 and result["review_orders"] == 2
    assert [row["reason"] for row in result["review"]] == ["fully_refunded", "refund_without_products"]
    result = connector.report([sold(status="refunded")], connector.OrderCosts(), [])
    assert result["accepted_orders"] == 0 and result["contribution"] is None


@pytest.mark.parametrize("extra", ["billing_email", "customer", "note"])
def test_customer_fields_are_refused(extra):
    with pytest.raises(ValueError):
        connector.OrderBatch(currency="PLN", orders=[{**sold(), extra: "PRIVATE"}])
    with pytest.raises(ValueError):
        connector.OrderBatch(currency="PLN", orders=[sold()], removed=["101"])


def day(offset, price, stock=5):
    return insights.CatalogDay(day=(NOW.date() - timedelta(days=offset)).isoformat(), currency="PLN", source="snapshot",
                               items={"KAWA": {"net_unit_price": price, "stock": stock, "label": "Kawa 250 g"}})


def test_catalog_check_flags_short_stock_and_a_price_that_is_not_lower():
    days = [day(0, 10000), day(1, 7000), day(2, 9000)]
    result = connector.check_catalog(connector.CatalogCheck(
        coupons=[{"kind": "percent", "value": 20}, {"kind": "percent", "value": 10}],
        sold={"KAWA": 8, "GONE": 1}), days)
    assert result["missing"] == 1 and result["observed_days"] == 2
    assert result["items"] == [{"sku": "KAWA", "label": "Kawa 250 g", "price": 10000, "campaign_price": 7000,
                                "lowest_seen": 7000, "days_seen": 2, "stock": 5, "sold": 8,
                                "stock_short": True, "not_a_new_low": True}]
    gross = connector.CatalogCheck(coupons=[{"kind": "fixed_product", "value": 1230}], sold={"KAWA": 8},
                                   price_vat_bps=2300)
    untracked = connector.check_catalog(gross, [day(0, 10000, None)])
    assert untracked["items"][0]["campaign_price"] == 9000
    assert not untracked["items"][0]["stock_short"] and untracked["items"][0]["lowest_seen"] is None
    assert connector.check_catalog(connector.CatalogCheck(sold={"A": 1}), [])["day"] is None


@pytest.mark.db
def test_key_is_store_bound_write_only_and_revocable(make_client, world, platform, monkeypatch, tmp_path):
    monkeypatch.setattr(automation, "ROOT", tmp_path)
    client = make_client()
    owner = sign_in(client, "owner@a.example")
    base = f"/stores/{world['oakline']}"
    assert client.post(base + "/connector/key", headers=sign_in(client, "operator@a.example")).status_code == 403
    created = client.post(base + "/connector/key", headers=owner)
    assert created.status_code == 201
    key = created.json()["key"]
    assert created.json()["code"] is None  # a shop on the internet cannot reach a panel without https
    monkeypatch.setenv("AR_PUBLIC_API_URL", "https://panel.example/")
    created = client.post(base + "/connector/key", headers=owner).json()
    key, code = created["key"], created["code"]
    assert code.startswith("AR1-") and json.loads(base64.urlsafe_b64decode(code[4:] + "===")) == {
        "url": "https://panel.example", "store": str(world["oakline"]), "key": key}
    with platform.pool.connection() as conn:
        assert key not in str(conn.execute("SELECT * FROM connector_keys").fetchall())
    plugin = {"X-AgentReady-Catalog": key}
    orders = base + "/insights/v1/orders"
    batch = {"currency": "PLN", "orders": [sold(), sold("102")]}
    assert client.put(orders, headers=plugin, json=batch).json() == {"orders": 2, "removed": 0}

    # The key can write this store's data. It cannot read anything or reach another store.
    assert client.post(orders + "/report", headers=plugin, json={}).status_code == 401
    assert client.get(base + "/connector", headers=plugin).status_code == 401
    for other in ("bergwerk", "lale"):
        assert client.put(f"/stores/{world[other]}/insights/v1/orders", headers=plugin, json=batch).status_code == 401

    # Sending again replaces. A cancelled order disappears.
    batch = {"currency": "PLN", "orders": [sold(refunds=[refund()])], "removed": ["102"]}
    assert client.put(orders, headers=plugin, json=batch).status_code == 200
    result = client.post(orders + "/report", headers=owner, json={"days": 30}).json()
    assert result["accepted_orders"] == 1 and result["orders"][0]["breakdown"]["refunds"] == -10000
    assert client.get(base + "/connector", headers=owner).json()["orders"] == 1

    old = sold("103", occurred_at=(NOW - timedelta(days=connector.KEEP_DAYS + 5)).isoformat())
    assert client.put(orders, headers=plugin, json={"currency": "PLN", "orders": [old]}).status_code == 200
    assert client.get(base + "/connector", headers=owner).json()["orders"] == 1

    replaced = client.post(base + "/connector/key", headers=owner).json()["key"]
    assert client.put(orders, headers=plugin, json=batch).status_code == 401
    plugin = {"X-AgentReady-Catalog": replaced}
    assert client.delete(orders, headers=plugin).json() == {"deleted": 1}
    assert client.delete(base + "/connector/key", headers=owner).status_code == 200
    assert client.put(orders, headers=plugin, json=batch).status_code == 401
    actions = [event["action"] for event in platform.events(world["oakline"], before_id=None, limit=10)]
    assert "connector.key_created" in actions and "connector.orders_deleted" in actions


@pytest.mark.db
def test_costs_are_saved_per_store_with_history(make_client, world, platform):
    client = make_client()
    owner = sign_in(client, "owner@a.example")
    path = f"/stores/{world['oakline']}/costs"
    assert client.get(path, headers=owner).json() == {
        "order_costs": {"carrier": 0, "packaging": 0, "payment_bps": 0}, "products": []}
    body = {"order_costs": {"carrier": 1200, "packaging": 200, "payment_bps": 150},
            "products": {"KAWA": 7000, "KUBEK": 900}, "labels": {"KAWA": "Kawa 250 g"}}
    assert client.put(path, headers=sign_in(client, "operator@a.example"), json=body).status_code == 403
    assert client.put(path, headers=owner, json=body).json() == {"changed": 2}
    assert client.put(path, headers=owner, json=body).json() == {"changed": 0}
    saved = client.get(path, headers=owner).json()
    assert saved["order_costs"]["carrier"] == 1200
    assert [(row["sku"], row["label"], row["unit_cost"]) for row in saved["products"]] == [
        ("KAWA", "Kawa 250 g", 7000), ("KUBEK", "", 900)]

    def history():
        return [(row["unit_cost"], row["valid_from"].year) for row in platform.cost_history(world["oakline"])
                if row["sku"] == "KAWA"]

    # A slip noticed on the same day is replaced. A change on a later day keeps the earlier cost for earlier sales.
    client.put(path, headers=owner, json={"products": {"KAWA": 7100}})
    assert history() == [(7100, 2000)]
    with platform.pool.connection() as conn:
        conn.execute("UPDATE product_costs SET updated_at = now() - interval '3 days'")
    client.put(path, headers=owner, json={"products": {"KAWA": 8000}})
    assert history() == [(7100, 2000), (8000, NOW.year)]
    assert client.get(path, headers=owner).json()["products"][0]["label"] == "Kawa 250 g"
    client.put(path, headers=owner, json={"products": {"KAWA": 8200}, "correct_past": True})
    assert history() == [(8200, 2000)]
    client.put(path, headers=owner, json={"products": {"KAWA": None}})
    assert history() == []

    for bad in ({"KAWA": 0}, {"KAWA": -1}, {"ka wa": 5}):
        assert client.put(path, headers=owner, json={"products": bad}).status_code == 422
    for other in ("bergwerk", "lale"):
        assert client.put(f"/stores/{world[other]}/costs", headers=owner, json=body).status_code in {404, 422}

    orders = f"/stores/{world['oakline']}/insights/v1/orders"
    line = {**sold()["lines"][0], "sku": "KUBEK", "unit_cost": None}
    batch = {"currency": "PLN", "orders": [sold(lines=[line])]}
    assert client.put(orders, headers=owner, json=batch).status_code == 200
    parts = client.post(orders + "/report", headers=owner, json={}).json()["orders"][0]["breakdown"]
    assert (parts["goods"], parts["carrier"], parts["packaging"], parts["payment"]) == (-1800, -1200, -200, -387)
