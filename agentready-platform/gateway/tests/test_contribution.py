import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from agentready_gateway import insights
from agentready_gateway.app import create_app
from agentready_gateway.config import Settings
from agentready_gateway.db import Platform

PATH = "/stores/1/insights/v1/contribution"


@pytest.fixture
def client():
    platform = Mock(spec=Platform)
    platform.has_plan.return_value = False
    platform.session_user.return_value = {"id": 1}
    platform.connector_user.return_value = None
    platform.store_for_user.side_effect = lambda user, store: {
        1: {"role": "owner", "currency": "PLN", "kind": "woocommerce"},
        2: {"role": "support_agent", "currency": "PLN", "kind": "woocommerce"},
        3: {"role": "owner", "currency": "EUR", "kind": "woocommerce"},
    }.get(store)
    with TestClient(create_app(Settings(database_url=""), platform=platform)) as c:
        c.headers["Authorization"] = "Bearer fixture"
        yield c


@pytest.fixture
def order():
    common = dict(cost_source="import", cost_valid_from="2026-01-01T00:00:00Z")
    return dict(order_id="A", occurred_at="2026-02-01T10:00:00+01:00", currency="PLN",
                shipping_collected=1000, carrier=1500, payment=500, packaging=200,
                lines=[dict(common, line_id="1", sku="a", qty=2, net_sales=12000, unit_cost_at_sale=4000),
                       dict(common, line_id="2", sku="b", qty=1, net_sales=8000, unit_cost_at_sale=5000)])


def assert_grosz(case, expected, actual):
    difference = actual - expected if type(actual) is int else "unavailable"
    assert type(actual) is int and actual == expected, (
        f"{case}: expected={expected} actual={actual} difference={difference} grosz"
    )


@pytest.mark.parametrize(("field", "value", "expected"), [
    ("carrier", 1500, 5800), ("carrier", 0, 7300), ("carrier", 7300, 0), ("carrier", 7301, -1),
    ("payment", 0, 6300), ("payment", 501, 5799), ("packaging", 0, 6000), ("packaging", 201, 5799),
    ("shipping_collected", 0, 4800), ("shipping_collected", 1501, 6301),
], ids=[f"C{i:02}" for i in range(1, 11)])
def test_order_costs(request, client, order, field, value, expected):
    result = client.post(PATH, json={**order, field: value}).json()
    case = request.node.callspec.id
    assert_grosz(case, expected, result.get("contribution"))
    assert_grosz(case, expected, sum(result["breakdown"].values()))


def test_repeated_line_and_same_sku(client, order):
    order["lines"][1]["sku"] = "a"
    order["lines"].append(order["lines"][0])
    result = client.post(PATH, json=order).json()
    assert (result["line_count"], result["contribution"]) == (2, 5800)


@pytest.mark.parametrize(("amount", "recovered", "extra", "expected"), [
    (5000, 3000, 500, 3300), (5000, 0, 500, 300), (5800, 0, 0, 0), (5801, 0, 0, -1),
    (21000, 13000, 0, -2200), (21000, 0, 100, -15300), (1, 0, 0, 5799),
    (1000, 0, 0, 4800), (2000, 1000, 50, 4750), (500, 0, 100, 5200),
], ids=[f"C{i:02}" for i in range(11, 21)])
def test_refund_replay(request, client, order, amount, recovered, extra, expected):
    refund = dict(refund_id="r", amount=amount, recovered_cost=recovered, extra_cost=extra)
    order["refunds"] = [refund, refund]
    result = client.post(PATH, json=order).json()
    assert_grosz(request.node.callspec.id, expected, result.get("contribution"))
    assert_grosz(request.node.callspec.id, expected, sum(result["breakdown"].values()))


@pytest.mark.parametrize("change", [{"unit_cost_at_sale": None}, {"cost_source": None},
                                    {"cost_valid_from": "2027-01-01T00:00:00Z"}])
def test_incomplete_cost(client, order, change):
    order["lines"][0].update(change)
    result = client.post(PATH, json=order).json()
    assert result["contribution"] is None and result["costed_lines"] == 1


@pytest.mark.parametrize(("store", "currency"), [(1, "EUR"), (3, "PLN")])
def test_currency(client, order, store, currency):
    result = client.post(PATH.replace("/1/", f"/{store}/"), json={**order, "currency": currency}).json()
    assert result["contribution"] is None and "unsupported_currency" in result["issues"]


@pytest.mark.parametrize(("store", "status"), [(2, 403), (4, 404)])
def test_access(client, order, store, status):
    assert client.post(PATH.replace("/1/", f"/{store}/"), json=order).status_code == status


def test_no_session(client, order):
    del client.headers["Authorization"]
    assert client.post(PATH, json=order).status_code == 401


def test_conflicting_line(client, order):
    order["lines"].append({**order["lines"][0], "qty": 3})
    assert client.post(PATH, json=order).json()["code"] == "invalid_order"


@pytest.mark.parametrize("change", [{"carrier": -1}, {"payment": 1.5}, {"lines": []},
                                    {"occurred_at": "2026-01-01"}, {"buyer": "unexpected"}])
def test_invalid_input(client, order, change):
    assert client.post(PATH, json={**order, **change}).status_code == 422


def test_excess_refunds(client, order):
    order["refunds"] = [dict(refund_id=i, amount=11000, recovered_cost=0, extra_cost=0) for i in ("a", "b")]
    assert client.post(PATH, json=order).status_code == 422


CSV_PATH = PATH + "/csv"
HEADER = ("order_id,line_id,sku,variation_id,qty,net_sales,unit_cost_at_sale,cost_source,cost_valid_from,"
          "occurred_at,currency,shipping_collected,carrier,payment,packaging")
FIRST = "A,1,a,,2,12000,4000,import,2026-01-01T00:00:00Z,2026-02-01T10:00:00+01:00,PLN,1000,1500,500,200"
SECOND = FIRST.replace("A,1,a,,2,12000,4000", "A,2,b,,1,8000,5000")


def test_csv_replay_501_orders(client):
    rows = [FIRST.replace("A,", f"A{i},") for i in range(501)]
    rows.extend([SECOND.replace("A,", "A0,"), rows[0]])
    payload = {"data": "\n".join([HEADER, *rows])}
    result = client.post(CSV_PATH, json=payload).json()
    assert result == client.post(CSV_PATH, json=payload).json()
    assert result["accepted_orders"] == 501
    assert (result["input_rows"], result["accepted_rows"], result["duplicate_rows"], result["rejected_rows"]) == (
        503, 502, 1, 0)
    assert result["contribution"] == 5800 + 500 * 2800


@pytest.mark.parametrize(("bad", "reason"), [
    (SECOND.replace("5000", ""), "incomplete_cost_snapshot"),
    (SECOND.replace("5000", "oops"), "invalid_row"),
    (SECOND.replace("1500", "1800"), "conflicting_order"),
    (SECOND.replace("A,2,", "A,1,"), "conflicting_line"),
    (SECOND + ",x", "invalid_row"),
])
def test_bad_row_excludes_entire_order(client, bad, reason):
    data = "\n".join([HEADER, FIRST, FIRST.replace("A,", "B,"), bad])
    result = client.post(CSV_PATH, json={"data": data}).json()
    assert result["contribution"] == 2800
    assert result["rejected_rows"] == 2
    assert result["review"] == [{"order_id": "A", "line": 4, "reason": reason, "rows": 2}]


def test_foreign_orders_excluded_and_paginated(client):
    eur = FIRST.replace("PLN", "EUR")
    data = "\n".join([HEADER, eur, eur.replace("A,", "B,"), FIRST.replace("A,", "C,")])
    result = client.post(CSV_PATH + "?limit=1", json={"data": data}).json()
    assert result["contribution"] == 2800 and result["next_offset"] == 1
    assert result["review"][0]["reason"] == "unsupported_currency"
    page = client.post(CSV_PATH + "?offset=1&limit=1", json={"data": data}).json()
    assert page["review"][0]["order_id"] == "B" and page["next_offset"] is None


def test_legacy_csv(client):
    header = "order,buyer,sku,units,stock,subtotal,cost,shipping,quoted,charged"
    row = "1,B,C,2,4,50,20,5,55,55"
    result = client.post(CSV_PATH, json={"data": "\n".join([header, row, row])}).json()
    assert result["format"] == "v1" and result["contribution"] == 3000 and result["duplicate_rows"] == 1


@pytest.mark.parametrize("data", [HEADER, HEADER + ",extra\n" + FIRST, HEADER + "\n,broken",
                                  HEADER + ("\n" + FIRST) * 5001, "x" * 1000001])
def test_csv_limits(client, data):
    assert client.post(CSV_PATH, json={"data": data}).status_code == 422


@pytest.mark.parametrize(("store", "status"), [(2, 403), (4, 404)])
def test_csv_access(client, store, status):
    response = client.post(CSV_PATH.replace("/1/", f"/{store}/"), json={"data": HEADER + "\n" + FIRST})
    assert response.status_code == status


def test_t01_contribution_bridge(client, order):
    report = client.post(PATH, json=order).json()
    assert report["net_revenue"] == 21000
    assert report["expenses"] == 15200
    assert report["contribution"] == 5800
    assert report["margin_percent"] == "27.62"
    assert report["breakdown"] == {"net_sales": 20000, "shipping_collected": 1000, "goods": -13000,
                                   "carrier": -1500, "payment": -500, "packaging": -200,
                                   "refunds": 0, "recovered_cost": 0, "extra_cost": 0}


@pytest.mark.parametrize(("refund", "revenue", "margin"), [(21000, 0, None), (5000, 16000, "20.63")])
def test_after_refund_margin(client, order, refund, revenue, margin):
    order["refunds"] = [dict(refund_id="R", amount=refund, recovered_cost=3000, extra_cost=500)]
    result = client.post(PATH, json=order).json()
    assert result["net_revenue"] == revenue
    assert result["expenses"] == 12700
    assert result["margin_percent"] == margin


def test_t02_order_pages(client):
    payload = {"data": "\n".join([HEADER, FIRST, SECOND, FIRST, FIRST.replace("A,", "B,")])}
    first = client.post(CSV_PATH + "?limit=1", json=payload).json()
    assert first == client.post(CSV_PATH + "?limit=1", json=payload).json()
    assert first["next_order_offset"] == 1 and len(first["orders"]) == 1
    assert first["orders"][0]["contribution"] == 5800
    assert first["orders"][0]["breakdown"]["carrier"] == -1500
    last = client.post(CSV_PATH + "?limit=1&offset=1", json=payload).json()
    assert last["orders"][0]["order_id"] == "B" and last["next_order_offset"] is None
    assert first["contribution"] == last["contribution"] == 8600


def return_event(**changes):
    return {**dict(order_id="A", line_id="1", refund_id="R1", occurred_at="2026-02-05T12:00:00Z",
                   qty=1, product_amount=5000, shipping_amount=0, extra_cost=500, condition="resalable"), **changes}


RETURN_CSV = "\n".join([HEADER, FIRST.replace("4000", "3000"), SECOND.replace("5000", "7000")])


@pytest.mark.parametrize(("condition", "expected"), [("resalable", 3300), ("damaged", 300), ("unknown", 300)],
                         ids=["resalable", "damaged", "unknown"])
def test_t03_return_ledger(client, condition, expected):
    event = return_event(condition=condition)
    payload = {"data": RETURN_CSV, "returns": [event]}
    report = client.post(CSV_PATH, json=payload).json()
    assert report["contribution"] == expected
    assert len(report["orders"][0]["ledger"]) == 1
    assert report == client.post(CSV_PATH, json={**payload, "returns": [event, event]}).json()


@pytest.mark.parametrize("event", [return_event(qty=2, refund_id="R2"), return_event(product_amount=4000),
                                   return_event(line_id="other"), return_event(shipping_amount=1001),
                                   return_event(occurred_at="2025-01-01T00:00:00Z")])
def test_bad_event_excludes_whole_order(client, event):
    result = client.post(CSV_PATH, json={"data": RETURN_CSV, "returns": [return_event(), event]}).json()
    assert result["review_orders"] == 1 and result["contribution"] is None


def test_partial_then_full_return(client):
    events = [return_event(refund_id="R3", line_id="2", product_amount=8000, shipping_amount=1000,
                           occurred_at="2026-02-07T12:00:00Z"),
              return_event(refund_id="R2", product_amount=7000), return_event()]
    report = client.post(CSV_PATH, json={"data": RETURN_CSV, "returns": events}).json()["orders"][0]
    assert [r["refund_id"] for r in report["ledger"]] == ["R1", "R2", "R3"]
    assert report["net_revenue"] == 0 and report["contribution"] == -3700


def test_pending_return_reconciles_on_resubmission(client):
    payload = {"data": RETURN_CSV.replace("A,", "B,"), "returns": [return_event()]}
    result = client.post(CSV_PATH, json=payload).json()
    assert result["pending_orders"] == ["A"] and result["contribution"] == 5800
    payload["data"] += "\n" + RETURN_CSV.split("\n", 1)[1]
    result = client.post(CSV_PATH, json=payload).json()
    assert result["pending_count"] == 0 and result["contribution"] == 9100


def test_t04_quality_counts_unique_orders(client):
    rows = [FIRST.replace("A,", f"S{i},") for i in range(8)]
    rows.extend([rows[0], FIRST.replace("4000", ""), FIRST.replace("A,", "B,").replace("PLN", "EUR"), "C,bad"])
    result = client.post(CSV_PATH, json={"data": "\n".join([HEADER, *rows])}).json()
    quality = result["quality"]
    assert (quality["valid_orders"], quality["rejected_orders"], quality["coverage_percent"]) == (10, 1, "80.00")
    assert [i["code"] for i in quality["fixes"]] == ["missing_cost", "unknown_exchange_rate", "invalid_row"]
    assert result["contribution"] == 8 * 2800


def test_invalid_orders_have_no_percentage_or_total(client):
    result = client.post(CSV_PATH, json={"data": HEADER + "\nA,bad"}).json()
    assert result["quality"]["coverage_percent"] is None and result["contribution"] is None
    assert result["quality"]["fixes"][0]["line"] == 2


def test_cost_history_uses_latest_eligible_version(client):
    cost = dict(sku="a", currency="PLN", unit_cost=4000, cost_valid_from="2026-02-01T09:00:00Z", cost_source="woo")
    future = {**cost, "cost_valid_from": "2026-03-01T00:00:00Z", "unit_cost": 12000}
    past = {**cost, "cost_valid_from": "2025-11-01T00:00:00Z", "unit_cost": 100}
    payload = {"data": HEADER + "\n" + FIRST.replace("4000", ""), "cost_history": [future, cost, past]}
    original = client.post(CSV_PATH, json=payload).json()
    assert original["contribution"] == 2800
    assert original["orders"][0]["cost_basis"][0]["cost_source"] == "woo"
    future["unit_cost"] = 1
    assert client.post(CSV_PATH, json=payload).json() == original
    cost["variation_id"] = "other"
    payload["cost_history"] = [future, cost]
    assert client.post(CSV_PATH, json=payload).json()["contribution"] is None


def test_sale_cost_beats_catalog_and_rejects_conflicting_versions(client):
    cost = dict(sku="a", currency="PLN", unit_cost=1, cost_valid_from="2026-01-01T00:00:00Z", cost_source="woo")
    payload = {"data": HEADER + "\n" + FIRST, "cost_history": [cost]}
    assert client.post(CSV_PATH, json=payload).json()["contribution"] == 2800
    payload["cost_history"].append({**cost, "unit_cost": 2})
    assert client.post(CSV_PATH, json=payload).status_code == 422


def test_quality_separates_zero_and_mixed_currency(client):
    rows = [FIRST.replace("4000", "0"), FIRST.replace("A,", "B,"),
            SECOND.replace("A,", "B,").replace("PLN", "EUR")]
    result = client.post(CSV_PATH, json={"data": "\n".join([HEADER, *rows])}).json()
    assert [i["code"] for i in result["quality"]["fixes"]] == ["zero_cost", "currency_mismatch"]
    assert result["contribution"] is None


def test_reordered_lines_preserve_exact_costs(client, order):
    order["lines"][0].update(qty=3, unit_cost_at_sale=1333, net_sales=6001)
    order["lines"][1].update(unit_cost_at_sale=1001, net_sales=4000)
    # 10001 + 1000 - (3 * 1333 + 1001) - 1500 - 500 - 200
    before = client.post(PATH, json=order).json()
    assert_grosz("line-order", 3801, before["contribution"])
    order["lines"].reverse()
    assert client.post(PATH, json=order).json() == before


def test_zero_revenue_keeps_expenses_without_margin(client, order):
    order["shipping_collected"] = 0
    for line in order["lines"]:
        line["net_sales"] = 0
    result = client.post(PATH, json=order).json()
    assert_grosz("zero-revenue", -15200, result["contribution"])
    assert result["margin_percent"] is None


@pytest.mark.parametrize(("carrier", "expected"), [(1500, 5800), (8000, -700)])
def test_interim_report_reconciles_lines_and_order(client, carrier, expected):
    data = RETURN_CSV.replace(",1000,1500,500,200", f",1000,{carrier},500,200")
    order = client.post(CSV_PATH, json={"data": data}).json()["orders"][0]
    assert [(r["qty"], r["net_sales"], r["goods_cost"]) for r in order["cost_basis"]] == [
        (2, 12000, 6000), (1, 8000, 7000)]
    assert order["order_total"] == 21000
    assert_grosz("interim", expected, order["contribution"])
    assert order["expenses"] == 13000 + carrier + 500 + 200


REPLAY = "/stores/1/insights/v1/replay"


@pytest.fixture
def snapshot():
    return json.loads(Path(__file__).with_name("replay_t05.json").read_text(encoding="utf-8"))


def test_t05_replay(client, snapshot):
    first = client.post(REPLAY, json=snapshot).json()
    assert first == client.post(REPLAY, json=snapshot).json()
    assert first["matched"] and first["mismatches"] == 0
    assert first["reference"] == first["trial"] == 6100
    assert [(r["order_id"], r["reference"], r["trial"], r["difference"]) for r in first["items"]] == [
        ("A", 3300, 3300, 0), ("B", 2800, 2800, 0)]
    page = client.post(REPLAY + "?offset=1&limit=1", json=snapshot).json()
    assert page["snapshot_id"] == first["snapshot_id"] and page["items"] == first["items"][1:]
    changed = client.post(REPLAY, json={**snapshot, "cost_version": "feb-2"}).json()
    assert changed["snapshot_id"] != first["snapshot_id"]


def test_replay_does_not_cancel_opposite_errors(client, snapshot, monkeypatch):
    from agentready_gateway import insights

    original = insights.unchanged_contribution
    monkeypatch.setattr(insights, "unchanged_contribution",
                        lambda order, ledger: original(order, ledger) + (1 if order.order_id == "A" else -1))
    result = client.post(REPLAY, json=snapshot).json()
    assert result["reference"] == result["trial"]
    assert not result["matched"] and result["mismatches"] == 2
    assert not any(row["eligible"] for row in result["items"])


def test_replay_local_midnight_and_missing_prices(client, snapshot):
    snapshot["data"] = "\n".join([HEADER, FIRST.replace("10:00:00+01:00", "00:30:00+01:00"),
                                  FIRST.replace("A,", "B,").replace("12000", ""),
                                  FIRST.replace("A,", "C,").replace("4000", "")])
    snapshot["returns"] = []
    result = client.post(REPLAY, json=snapshot).json()
    assert result["compared"] == 1 and result["excluded"] == 2
    assert [r["excluded"] for r in result["items"][1:]] == ["missing_sale_price", "missing_cost"]
    utc = client.post(REPLAY, json={**snapshot, "timezone": "UTC"}).json()
    assert utc["outside_period"] == 1 and not utc["matched"] and utc["trial"] is None


@pytest.mark.parametrize(("store", "status"), [(2, 403), (3, 422), (4, 404)])
def test_replay_access(client, snapshot, store, status):
    assert client.post(REPLAY.replace("/1/", f"/{store}/"), json=snapshot).status_code == status


@pytest.mark.parametrize("change", [{"timezone": "Invalid/Zone"}, {"end": "2025-01-01"}, {"rules": "unknown"}])
def test_replay_bad_snapshot(client, snapshot, change):
    assert client.post(REPLAY, json={**snapshot, **change}).status_code == 422


def test_shipping_thresholds(client, snapshot):
    amounts = [14999, 15000, 15001, 17500, 19999, 20000, 20001]
    rows = [FIRST.replace("A,", f"{i},").replace("12000", str(amount)) for i, amount in enumerate(amounts)]
    snapshot.update(data="\n".join([HEADER, *rows]), returns=[])
    baseline = client.post(REPLAY, json=snapshot).json()
    snapshot["shipping_fee"] = 1500
    report = client.post(REPLAY, json=snapshot).json()
    assert report["snapshot_id"] == baseline["snapshot_id"] and report["reference"] == baseline["reference"]
    assert [r["fee_150"] for r in report["items"]] == [1500, 0, 0, 0, 0, 0, 0]
    assert [r["fee_200"] for r in report["items"]] == [1500] * 5 + [0, 0]
    assert report["shipping"]["affected"] == 4 and report["shipping"]["change"] == 6000
    page = client.post(REPLAY + "?offset=3&limit=1", json=snapshot).json()
    assert page["items"][0]["contribution_change"] == 1500 and page["shipping"] == report["shipping"]


def test_shipping_invalid(client, snapshot):
    for fee in (0, -1, True, 1.5, 1000001):
        assert client.post(REPLAY, json={**snapshot, "shipping_fee": fee}).status_code == 422
    assert client.post(REPLAY, json={**snapshot, "shipping_fee": 1500, "end": snapshot["start"],
                                     "start": "2000-01-01", "data": HEADER}).status_code == 422


OPTIMIZER = "/stores/1/insights/v1/optimizer"
OFFER = {"sku": "A", "list_price": 10000, "cost": 6000}
PLAN = {"products": [OFFER], "target_percent": 25, "step_percent": 1, "max_percent": 50}


def test_t06_optimizer(client):
    result = client.post(OPTIMIZER, json=PLAN).json()["items"][0]
    assert len(result["candidates"]) == 51
    assert result["best"]["discount_percent"] == 20 and result["best"]["price"] == 8000
    assert result["next_rejected"] == {"discount_percent": 21, "price": 7900, "shipping": 0,
                                       "revenue": 7900, "cost": 6000, "contribution": 1900, "reason": "below_target"}


def test_optimizer_shipping_recovery(client):
    plan = {**PLAN, "shipping": {"threshold": 7900, "fee": 1000}}
    result = client.post(OPTIMIZER, json=plan).json()["items"][0]
    assert result["candidates"][21]["reason"] == "below_target"
    assert result["best"]["discount_percent"] == 30
    assert result["best"]["shipping"] == 1000


def test_optimizer_exceptions(client):
    plan = {**PLAN, "products": [OFFER, {**OFFER, "sku": "B", "cost": 11000}], "max_percent": 100}
    first = client.post(OPTIMIZER + "?limit=1", json=plan).json()
    assert first["next_offset"] == 1 and first["items"][0]["candidates"][-1]["reason"] == "zero_revenue"
    page = client.post(OPTIMIZER + "?offset=1", json=plan).json()
    assert page["items"][0]["best"] is None and "B,no_discount_meets_target" in page["exceptions_csv"]


@pytest.mark.parametrize("change", [{"step_percent": 0}, {"target_percent": 0.25}, {"max_percent": 101},
                                     {"products": [{**OFFER, "list_price": 0}]}])
def test_optimizer_invalid(client, change):
    assert client.post(OPTIMIZER, json={**PLAN, **change}).status_code == 422


@pytest.mark.parametrize(("store", "status"), [(2, 403), (3, 422), (4, 404)])
def test_optimizer_access(client, store, status):
    assert client.post(OPTIMIZER.replace("/1/", f"/{store}/"), json=PLAN).status_code == status


COUPONS = "/stores/1/insights/v1/coupons"
ITEM = {"line_id": "a", "sku": "A", "amount": 10000, "categories": ["beans"]}
PERCENT = {"code": "SAVE", "kind": "percent", "percent": 20}
FIXED = {"code": "TEN", "kind": "fixed", "amount": 1000}
CART = {"as_of": "2026-02-01", "lines": [ITEM], "coupons": [PERCENT, FIXED]}


def test_coupon_order(client):
    for coupons, expected in [([PERCENT, FIXED], 7000), ([FIXED, PERCENT], 7000)]:
        result = client.post(COUPONS, json={**CART, "coupons": coupons}).json()
        assert result["total"] == expected
        assert [step["code"] for step in result["trace"]] == ["SAVE", "TEN"]


def test_coupon_allocation(client):
    lines = [{**ITEM, "line_id": key, "amount": value} for key, value in [("b", 105), ("a", 107), ("c", 303)]]
    lines += [{**ITEM, "line_id": "d", "categories": ["gift"]}, {**ITEM, "line_id": "e", "sku": "E"}]
    excluded = {"exclude_categories": ["gift"], "exclude_skus": ["E"]}
    for order in [lines, lines[::-1]]:
        # 10% of 515 is 51.5, rounded half down. The spare grosz goes to the most expensive line.
        coupon = {**PERCENT, "percent": 10, **excluded}
        result = client.post(COUPONS, json={**CART, "lines": order, "coupons": [coupon]}).json()
        assert result["trace"][0]["shares"] == {"a": 10, "b": 10, "c": 31}
        assert result["total"] == 20464
        # WooCommerce refuses a whole basket coupon when an excluded product is in the basket.
        result = client.post(COUPONS, json={**CART, "lines": order, "coupons": [{**FIXED, **excluded}]}).json()
        assert result["incompatibilities"][0]["reason"] == "excluded_item_in_basket"
        assert result["total"] == 20515


def test_fixed_coupon_splits_per_unit(client):
    lines = [{**ITEM, "line_id": "one"}, {**ITEM, "line_id": "two", "amount": 5000}]
    result = client.post(COUPONS, json={**CART, "lines": lines, "coupons": [FIXED]}).json()
    assert result["lines"] == {"one": 9500, "two": 4500}
    lines[1] = {**lines[1], "quantity": 3}
    result = client.post(COUPONS, json={**CART, "lines": lines, "coupons": [FIXED]}).json()
    assert result["lines"] == {"one": 9750, "two": 4250}


def test_coupon_shipping(client):
    for basis, subtotal, fee in [("before", 10000, 0), ("after", 7000, 1500)]:
        result = client.post(COUPONS, json={**CART, "shipping_basis": basis,
                                           "shipping": {"threshold": 10000, "fee": 1500}}).json()
        assert result["shipping"] == {"basis": basis, "subtotal": subtotal, "fee": fee, "threshold": 10000}
        assert result["total"] == 7000 + fee


@pytest.mark.parametrize(("coupons", "reason"), [
    ([{**PERCENT, "stackable": False}, FIXED], "not_stackable"),
    ([PERCENT, {**FIXED, "stackable": False}], "not_stackable"),
    ([PERCENT, {**PERCENT, "code": "save"}], "duplicate_code"),
    ([PERCENT, {**FIXED, "minimum": 10001}], "minimum_not_met"),
    ([PERCENT, {**FIXED, "valid_until": "2026-01-31"}], "expired"),
    ([PERCENT, {**FIXED, "valid_from": "2026-02-02"}], "not_started"),
    ([PERCENT, {**FIXED, "exclude_categories": ["beans"]}], "no_eligible_lines"),
])
def test_coupon_rejection(client, coupons, reason):
    result = client.post(COUPONS, json={**CART, "coupons": coupons}).json()
    assert result["total"] == 8000 and result["incompatibilities"][0]["reason"] == reason


def test_coupon_staging(client):
    result = client.post(COUPONS, json={**CART, "pricing_engine": "custom"}).json()
    assert result["status"] == "staging_required" and "total" not in result


@pytest.mark.parametrize("change", [{"as_of": 0}, {"lines": [ITEM, ITEM]}, {"coupons": [{**PERCENT, "percent": 101}]},
                                    {"coupons": [{**FIXED, "valid_from": "2026-02-02", "valid_until": "2026-02-01"}]}])
def test_coupon_invalid(client, change):
    assert client.post(COUPONS, json={**CART, **change}).status_code == 422


@pytest.mark.parametrize(("store", "status"), [(2, 403), (3, 422), (4, 404)])
def test_coupon_access(client, store, status):
    assert client.post(COUPONS.replace("/1/", f"/{store}/"), json=CART).status_code == status


STRESS = "/stores/1/insights/v1/campaign-stress"
CAMPAIGN = {"as_of": CART["as_of"], "coupons": [PERCENT, {**PERCENT, "code": "MORE", "percent": 10}],
            "shipping": {"threshold": 20000, "fee": 1500}, "target_percent": 25}


def test_t07_campaign(client):
    def run():
        return client.post(STRESS + "?limit=25", json=CAMPAIGN).json()

    report = run()
    assert report["status"] == "complete" and report["untested_rules"] == []
    assert report["generated"] == report["executed"] == 200 and report["elapsed_ms"] > 0
    assert report["items"] == run()["items"]
    rows = report["items"]
    assert len(rows) == 25
    while report["next_offset"] is not None:
        report = client.post(STRESS + f'?limit=25&offset={report["next_offset"]}', json=CAMPAIGN).json()
        rows.extend(report["items"])
    assert len({row["id"] for row in rows}) == len(rows) == 200
    assert rows == sorted(rows, key=lambda row: (row["target_gap_x100"], row["id"]))
    assert report["risky"] == sum(row["below_target"] for row in rows)
    pair = {row["shipping"]["basis"]: row for row in rows
            if row["basket"] == {"low": 20000} and row["applied"] == ["MORE", "SAVE"]}
    assert pair["before"]["revenue"] == 14000 and pair["before"]["contribution"] == -1800
    assert pair["after"]["shipping"]["fee"] == 1500 and pair["after"]["contribution"] == -300


def test_campaign_recovery(client):
    plan = {**CAMPAIGN, "shipping": {"threshold": 1, "fee": 0}, "coupons": [PERCENT, PERCENT]}
    report = client.post(STRESS, json=plan).json()
    assert report["generated"] > 200 and report["executed"] >= 100
    assert report["removed"] + report["executed"] == report["generated"]
    assert report["removal_reasons"]["duplicate"] and report["removal_reasons"]["invalid_amount"]
    assert report["status"] == "incomplete" and "stacked" in report["untested_rules"]
    assert "below" in report["untested_rules"] and report["rejections"]["duplicate_code"]


def test_campaign_unknown(client):
    report = client.post(STRESS, json={**CAMPAIGN, "pricing_engine": "custom"}).json()
    assert report["status"] == "staging_required" and report["untested"] == 200
    assert not report["items"] and report["executed"] == 0


@pytest.mark.parametrize(("store", "status"), [(2, 403), (3, 422), (4, 404)])
def test_campaign_access(client, store, status):
    assert client.post(STRESS.replace("/1/", f"/{store}/"), json=CAMPAIGN).status_code == status


def test_t07_loss_explanation():
    from agentready_gateway import insights

    basket = insights.CampaignBasket.model_validate({
        **CART, "coupons": CAMPAIGN["coupons"], "lines": [{**ITEM, "amount": 20000}],
        "shipping": CAMPAIGN["shipping"], "shipping_basis": "before",
    })
    costs = insights.StressInput.model_validate(CAMPAIGN).costs
    result = insights.explain_loss(basket, costs, {"A": 15800}, "example")
    assert result["baseline"]["contribution"] == 4200
    assert [s["after"] for s in result["current"]["trace"]] == [18000, 14000]
    assert result["current"]["contribution"] == -1800
    assert result["alternative"]["contribution"] == 200 and result["scenario_effect"] == 2000
    assert result["removed_coupon"] == "MORE"

    basket.shipping_basis = "after"
    basket.shipping.threshold = 16000
    costs.free_carrier = 500
    costs.paid_carrier = 200
    changed = insights.explain_loss(basket, costs, {"A": 15800}, "example")
    assert changed["scenario_effect"] == 200
    assert {row["field"] for row in changed["changes"]} >= {"shipping_fee", "carrier", "cost", "contribution"}
    costs.free_carrier = None
    blocked = insights.explain_loss(basket, costs, {"A": 15800}, "example")
    assert blocked["scenario_effect"] is None and blocked["alternative"]["missing_cost"] == "free_carrier"


def test_loss_ranking(client):
    result = client.post(STRESS, json=CAMPAIGN).json()
    worst = result["worst_loss"]
    assert result["positive_below_target"] > 0 and result["loss_count"] > 0
    assert worst["current"]["contribution"] < 0
    assert worst == client.post(STRESS + "?offset=50", json=CAMPAIGN).json()["worst_loss"]
    missing = client.post(STRESS, json={**CAMPAIGN, "costs": {"standard": 50, "free_carrier": 0,
                                                             "paid_carrier": 0}}).json()
    assert missing["missing_costs"] == {"low": missing["untested"]} and missing["untested"] > 0
    assert missing["worst_loss"] is None and missing["status"] == "incomplete"


SCENARIOS = "/stores/1/v1/scenarios"


def test_t09_scenarios(client, monkeypatch, caplog):
    import secrets
    from uuid import uuid4

    import httpx

    from agentready_gateway import scenarios

    name = uuid4().hex
    email = f"{name}@example.invalid"
    body = {"run_id": str(uuid4()), "currency": "PLN", "rules": "discount-v1", "discount_percent": 20,
            "lines": [{"quantity": 2, "amount": 20000, "name": name, "email": email}]}
    monkeypatch.setenv("AR_SCENARIO_KEY", secrets.token_hex(32))
    monkeypatch.setenv("AR_SCENARIO_STORES", "1")
    sent = []
    private = TestClient(scenarios.private_app())

    async def forward(self, url, **kwargs):
        sent.append(kwargs["json"])
        return private.post("/v1/scenarios", **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "post", forward)
    assert client.post(SCENARIOS, json=body).json()["mode"] == "local"
    assert not sent
    body["send_now"] = True
    result = client.post(SCENARIOS, json=body).json()
    assert client.get(SCENARIOS).json()["transfer_fields"] == result["transfer_fields"]
    assert client.get(SCENARIOS.replace("/1/", "/2/")).status_code == 403
    assert result["mode"] == "private" and result["discounted_subtotal"] == 16000
    assert sent[0] == {"store_id": 1, "run_id": body["run_id"], "currency": "PLN", "rules": "discount-v1",
                       "discount_percent": 20, "lines": [{"quantity": 2, "amount": 20000}]}
    assert client.post(SCENARIOS, json=body).json() == result
    assert client.post(SCENARIOS, json={**body, "discount_percent": 30}).status_code == 409
    assert private.post("/v1/scenarios", json=sent[0]).status_code == 403
    monkeypatch.setenv("AR_SCENARIO_STORES", "")
    assert client.post(SCENARIOS, json=body).json()["attempts"] == 0
    monkeypatch.setenv("AR_SCENARIO_STORES", "1")
    assert client.post(SCENARIOS, json={**body, "send_now": False}).json()["mode"] == "local"
    assert client.post(SCENARIOS, json={**body, "notes": email}).status_code == 422
    for store, status in [(2, 403), (3, 422), (4, 404)]:
        assert client.post(SCENARIOS.replace("/1/", f"/{store}/"), json=body).status_code == status
    assert len(sent) == 3
    assert name not in json.dumps(sent) + caplog.text + json.dumps(result)

    async def timeout(self, url, **kwargs):
        sent.append(kwargs["json"])
        raise httpx.ReadTimeout("test")

    monkeypatch.setattr(httpx.AsyncClient, "post", timeout)
    fallback = client.post(SCENARIOS, json=body).json()
    assert fallback["mode"] == "local" and fallback["attempts"] == 2 and len(sent) == 5
    assert fallback["scenario_id"] == result["scenario_id"]


@pytest.fixture
def local_chat_sample():
    return {
        "data": "order,buyer,sku,units,stock,subtotal,cost,shipping,quoted,charged\n"
                "ORDER_PRIVATE,BUYER_PRIVATE,SKU_PRIVATE,1,0,100,105,5,120,100",
        "discount": 10,
    }


def hosted_model(client, *answers):
    """The console's assistant with scripted answers instead of a provider."""
    from commerceflow.llm.fake import FakeProvider

    script = list(answers)
    assistant = client.app.state.assistant
    assistant.provider = FakeProvider(responder=lambda *_: script.pop(0))
    assistant.platform.reserve_ai_call.return_value = True
    return assistant.provider


def test_chat_sends_aggregate_metrics_only(client, local_chat_sample):
    provider = hosted_model(client, {"answer": "-10.00 PLN"})
    response = client.post("/stores/1/insights/chat", json=dict(
        local_chat_sample, question="What is the contribution? PRIVATE@example.test, ORDER_PRIVATE"))
    assert response.json() == {"answer": "-10.00 PLN"}
    [call] = provider.calls
    assert "PRIVATE" not in call.system + call.user
    assert json.loads(call.user) == {
        "question": "What is the contribution?",
        "metrics": {"orders": 1, "revenue": "100.00 PLN", "contribution": "-10.00 PLN",
                    "scenario": "-20.00 PLN", "discount": 10, "loss": "10.00 PLN",
                    "negative": 1, "buyers": 1, "repeat": 0, "mismatches": 1, "low": 1, "skuCount": 1}}


def test_chat_outage_and_invented_figures_use_the_calculated_answer(client, local_chat_sample):
    from commerceflow.llm.base import LLMTransientError

    path = "/stores/1/insights"
    question = "What does this discount cost?"
    expected = {"answer": "A 10% discount costs 10.00 PLN at the same volume and costs.", "source": "template"}
    before = client.post(path, json=local_chat_sample).json()
    assert client.post(path + "/chat", json=dict(local_chat_sample, question=question)).json() == expected  # AI is off
    hosted_model(client, LLMTransientError("offline"))
    assert client.post(path + "/chat", json=dict(local_chat_sample, question=question)).json() == expected
    provider = hosted_model(client, {"answer": "About 77 PLN."}, {"answer": "Exactly 78 PLN."})
    assert client.post(path + "/chat", json=dict(local_chat_sample, question=question)).json() == expected
    assert len(provider.calls) == 2 and "77" in provider.calls[1].system
    assert client.post(path, json=local_chat_sample).json() == before


def test_chat_unknown_question_stays_local(client, local_chat_sample):
    provider = hosted_model(client)
    response = client.post("/stores/1/insights/chat", json=dict(local_chat_sample, question="PRIVATE@example.test"))
    assert response.json()["source"] == "template" and not provider.calls
    assert "PRIVATE" not in response.text


@pytest.mark.parametrize(("sequential", "expected"), [(False, 14000), (True, 14400)])
@pytest.mark.parametrize("minimum", [0, 18000])
def test_woo_114_original_minimum(client, sequential, expected, minimum):
    body = {**CART, "lines": [{**ITEM, "amount": 20000}], "sequential": sequential,
            "coupons": [PERCENT, {**PERCENT, "code": "MORE", "percent": 10, "minimum": minimum}]}
    result = client.post(COUPONS, json=body).json()
    assert result["total"] == expected and not result["incompatibilities"]


@pytest.mark.parametrize(("vat", "threshold", "fee"), [(0, 20000, 1500), (2300, 20000, 0),
                                                       (2300, 20910, 0), (2300, 20911, 1500)])
def test_woo_114_displayed_shipping_threshold(client, vat, threshold, fee):
    body = {**CART, "lines": [{**ITEM, "amount": 18000}], "coupons": [FIXED],
            "shipping": {"threshold": threshold, "fee": 1500, "display_vat_bps": vat}}
    result = client.post(COUPONS, json=body).json()
    assert result["shipping"]["fee"] == fee
    assert result["total"] == 17000 + fee


def test_woo_114_fixed_cart_after_percent_even_in_sequential_mode(client):
    result = client.post(COUPONS, json={**CART, "coupons": [FIXED, PERCENT], "sequential": True}).json()
    assert result["total"] == 7000
    assert [step["position"] for step in result["trace"]] == [2, 1]


def test_woo_114_coupon_discount_cannot_exceed_remaining_price(client):
    coupons = [{**PERCENT, "code": code, "percent": 80} for code in ("X", "Y")]
    result = client.post(COUPONS, json={**CART, "coupons": coupons}).json()
    assert result["lines"] == {"a": 0} and result["total"] == 0


def test_campaign_checks_stock_across_split_lines(client):
    lines = [{**ITEM, "stock": 1, "line_id": name} for name in ("left", "right")]
    result = client.post(COUPONS, json={**CART, "lines": lines}).json()
    assert result["status"] == "blocked" and "total" not in result
    assert result["incompatibilities"][0]["requested"] == 2


def test_campaign_prior_low_requires_complete_previous_30_days(client):
    prices = {f"2026-01-{day:02d}": 9000 for day in range(2, 32)}
    prices.update({"2026-01-01": 1, "2026-02-01": 1, "2026-01-02": 7500})
    body = {**CART, "lines": [{**ITEM, "daily_prices": prices, "stock": 1}]}
    check = client.post(COUPONS, json=body).json()["checks"][0]
    assert check["lowest_30d"] == 7500 and check["below_prior_low"] and check["stock_checked"]
    del prices["2026-01-02"]
    assert client.post(COUPONS, json=body).json()["checks"][0]["lowest_30d"] is None
    prices["2026-02-30"] = 1
    assert client.post(COUPONS, json=body).status_code == 422


CATALOG = "/stores/1/insights/v1/catalog/daily"


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    from agentready_gateway import automation

    monkeypatch.setattr(automation, "ROOT", tmp_path)
    return {"day": CART["as_of"], "currency": "PLN", "items": {"A": {"net_unit_price": 1, "stock": 1}}}


def test_catalog_campaign_date_excluded_and_previous_30_days_required(client, catalog):
    body = {**CART, "use_catalog": True}
    assert client.put(CATALOG, json=catalog).status_code == 200
    for day in range(1, 32):
        snapshot = {"day": f"2026-01-{day:02d}", "currency": "PLN",
                    "items": {"A": {"net_unit_price": 1 if day == 1 else 8000 + day, "stock": 0}}}
        assert client.put(CATALOG, json=snapshot).status_code == 200
        if day == 30:
            check = client.post(COUPONS, json=body).json()["checks"][0]
            assert check["price_days"] == 29 and check["lowest_30d"] is None
    result = client.post(COUPONS, json=body).json()
    assert result["total"] == 7000
    assert result["checks"] == [{"line_id": "a", "stock_checked": True, "price_days": 30,
                                 "lowest_30d": 8002, "below_prior_low": True}]


def test_catalog_immutable_retries_and_missing_stock(client, catalog):
    body = {**CART, "use_catalog": True}
    assert client.post(COUPONS, json=body).json()["incompatibilities"][0]["reason"] == "missing_campaign_stock"
    catalog["items"]["A"]["stock"] = 0
    for _ in range(2):
        assert client.put(CATALOG, json=catalog).json() == {"day": CART["as_of"], "items": 1}
    catalog["items"]["A"]["stock"] = 99
    assert client.put(CATALOG, json=catalog).status_code == 409
    assert client.post(COUPONS, json=body).json()["incompatibilities"][0]["reason"] == "insufficient_stock"
    assert client.post(COUPONS, json={**body, "lines": [{**ITEM, "stock": 99}]}).status_code == 422
    assert client.post(COUPONS, json=CART).json()["status"] == "preview"


@pytest.mark.parametrize(("store", "status"), [(2, 403), (3, 422), (4, 404)])
def test_catalog_access(client, catalog, store, status):
    assert client.put(CATALOG.replace("/1/", f"/{store}/"), json=catalog).status_code == status


def test_catalog_invalid_or_corrupted_data(client, catalog, tmp_path):
    catalog["items"]["A"]["stock"] = -1
    assert client.put(CATALOG, json=catalog).status_code == 422
    path = tmp_path / "catalog" / "1"
    path.mkdir(parents=True)
    (path / "2026-02-01.json").write_text("PRIVATE")
    response = client.post(COUPONS, json={**CART, "use_catalog": True})
    assert response.status_code == 503 and "PRIVATE" not in response.text


def test_catalog_connector_is_write_only_and_store_bound(client, catalog, monkeypatch):
    import secrets

    key = secrets.token_urlsafe(32)
    monkeypatch.setenv("AR_CATALOG_STORE_ID", "1")
    monkeypatch.setenv("AR_CATALOG_OWNER_ID", "1")
    monkeypatch.setenv("AR_CATALOG_KEY", key)
    del client.headers["Authorization"]
    client.headers["X-AgentReady-Catalog"] = key
    assert client.put(CATALOG, json=catalog).status_code == 422
    catalog["source"] = "snapshot"
    assert client.put(CATALOG, json=catalog).status_code == 200
    assert client.put(CATALOG.replace("/1/", "/2/"), json=catalog).status_code == 401
    assert client.post(COUPONS, json=CART).status_code == 401
    monkeypatch.setenv("AR_CATALOG_KEY", secrets.token_urlsafe(32))
    assert client.put(CATALOG, json=catalog).status_code == 401


def test_catalog_snapshots_are_not_verified_daily_lows(client, catalog):
    assert client.put(CATALOG, json=catalog).status_code == 200
    catalog["source"] = "snapshot"
    catalog["items"]["A"]["net_unit_price"] = 9000
    for day in range(2, 32):
        catalog["day"] = f"2026-01-{day:02d}"
        assert client.put(CATALOG, json=catalog).status_code == 200
    check = client.post(COUPONS, json={**CART, "use_catalog": True}).json()["checks"][0]
    assert check["lowest_observed_30d"] == 9000
    assert check["lowest_30d"] is None and check["below_prior_low"] is None


RECORDED = json.loads((Path(__file__).parent / "data/woocommerce_11_4_coupons.json").read_text())


@pytest.mark.parametrize("tax", ["net", "gross"])
def test_coupons_match_recorded_woocommerce_11_4_carts(tax):
    """Real carts: percentages, basket coupons, minimum spend and excluded products, recorded with tests/data."""
    carts = [row for row in RECORDED if bool(row["price_vat_bps"]) == (tax == "gross")]
    assert len(carts) == 150
    # A gross price becomes a rounded net input here, so a gross store may differ by up to 3 grosz.
    margin = 3 if tax == "gross" else 1
    for row in carts:
        scale = 10000 + row["price_vat_bps"]
        lines = [{"line_id": sku, "sku": sku, "categories": [], "quantity": qty,
                  "amount": round(price * qty * 10000 / scale)} for sku, price, qty in row["items"]]
        coupons = [{"code": code, "minimum": minimum * 100, "exclude_skus": ["P0"] if excluded else [],
                    **({"kind": "percent", "percent": amount} if kind == "percent"
                       else {"kind": "fixed" if kind == "fixed_cart" else kind, "amount": amount * 100})}
                   for code, kind, amount, minimum, excluded in row["coupons"]]
        result = insights.preview_coupons(insights.CouponInput(
            as_of="2026-12-23", lines=lines, coupons=coupons, sequential=row["sequential"],
            price_vat_bps=row["price_vat_bps"], display_vat_bps=row["display_vat_bps"]))
        assert abs(result["subtotal"] - row["total"]) <= margin, row
        assert abs(result["shipping"]["subtotal"] - row["shown"]) <= margin, row
        assert all(abs(result["lines"][sku] - value) <= margin for sku, value in row["lines"].items()), row
        # WooCommerce accepts a coupon that finds an already free basket. It then takes nothing off.
        refused = {step["code"] for step in result["incompatibilities"]
                   if step["reason"] != "no_eligible_lines" or step["code"] in row["rejected"]}
        assert refused == set(row["rejected"]), row


def test_fixed_coupon_is_gross_when_the_store_enters_gross_prices(client):
    body = {**CART, "lines": [{**ITEM, "amount": 20000}], "coupons": [{**FIXED, "amount": 5000}]}
    assert client.post(COUPONS, json=body).json()["total"] == 15000
    result = client.post(COUPONS, json={**body, "price_vat_bps": 2300}).json()
    assert result["total"] == 15935 and result["trace"][0]["discount"] == 4065


def test_minimum_uses_displayed_vat_without_a_shipping_rule(client):
    body = {**CART, "lines": [{**ITEM, "amount": 17000}], "coupons": [{**PERCENT, "minimum": 20000}]}
    assert client.post(COUPONS, json=body).json()["incompatibilities"][0]["reason"] == "minimum_not_met"
    assert client.post(COUPONS, json={**body, "display_vat_bps": 2300}).json()["total"] == 13600


def test_conflicting_display_vat_is_rejected(client):
    shipping = {"threshold": 20000, "fee": 1500, "display_vat_bps": 2300}
    assert client.post(COUPONS, json={**CART, "display_vat_bps": 800, "shipping": shipping}).status_code == 422
