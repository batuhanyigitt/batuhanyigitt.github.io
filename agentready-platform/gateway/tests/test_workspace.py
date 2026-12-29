"""Adding stores, test shops with invented sales, and the profit page."""
from __future__ import annotations

import random
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from commerceflow.http import TransportError
from commerceflow.llm.base import LLMError
from commerceflow.llm.fake import FakeProvider
from conftest import sign_in

from agentready_gateway import connector, profit, providers, testshop
from agentready_gateway.ai import KeyBox
from agentready_gateway.insights import displayed_amount
from agentready_gateway.providers import PRESETS

NOW = datetime(2026, 12, 23, 12, tzinfo=UTC)
COSTS = connector.OrderCosts(carrier=1300, packaging=150, payment_bps=150)


def shop(kind="coffee"):
    return {testshop.code_for(item.name, set()): {**item.model_dump(), "sku": testshop.code_for(item.name, set())}
            for item in testshop.sample_products(kind)}


def test_codes_are_short_unique_and_plain():
    taken = {"KAWA-LODZ"}
    assert testshop.code_for("Kawa Łódź", taken) == "KAWA-LODZ-2"
    assert testshop.code_for("☕", set()) == "PRODUKT"
    assert len(testshop.code_for("a" * 120, set())) <= 40


def test_one_order_is_priced_like_a_polish_shop():
    products = {"KAWA": {"sku": "KAWA", "name": "Kawa", "price": 12300, "cost": 6000, "stock": 5, "lowest": None}}
    body = testshop.BasketInput(lines=[{"sku": "KAWA", "qty": 2}], coupon={"kind": "fixed", "value": 5000},
                                fee=1500, free_from=20_000)
    order, priced = testshop.place_order(products, body, 1001, NOW)
    # 246 PLN less 50 PLN is 196 PLN: below 200, so delivery is charged.
    assert (priced["before"], priced["basket"], priced["fee"], priced["charged"]) == (24600, 19600, 1500, 21100)
    assert order.lines[0].net_sales == 15935 and order.shipping == 1220  # the known 50 PLN coupon example
    report = connector.report([order.model_dump(mode="json")], COSTS, [])
    # 159.35 + 12.20 - 120.00 goods - 13.00 delivery - 1.50 packaging - 3.17 payment (1.5% of 211.00)
    assert report["contribution"] == 15935 + 1220 - 12000 - 1300 - 150 - 317
    free, _ = testshop.place_order(products, body.model_copy(update={"coupon": None}), 1002, NOW)
    assert free.shipping == 0 and free.charged == 24600


def test_made_orders_look_like_a_month_of_sales():
    body = testshop.OrdersInput(count=300, days=30, coupon_percent=20, coupon_share=50, refund_share=20)
    orders = testshop.make_orders(shop(), body, 1001, NOW, random.Random(7))
    assert [order.order_id for order in orders] == [f"T-{number}" for number in range(1001, 1301)]
    assert all(NOW - timedelta(days=30) <= order.occurred_at <= NOW for order in orders)
    assert sum(bool(order.refunds) or order.status == "refunded" for order in orders) in range(35, 90)
    report = profit.summary([order.model_dump(mode="json") for order in orders], COSTS, [], 31, NOW)
    assert report["orders"] + report["excluded"] == 300 and report["incomplete"] == 0
    assert report["excluded"] == sum(order.status == "refunded" for order in orders)
    assert 0 < report["margin_percent"] < 60 and report["losing_orders"] > 0


def test_profit_adds_up_by_day_and_by_product():
    orders = testshop.make_orders(shop("home"), testshop.OrdersInput(count=300, days=60, refund_share=10), 1, NOW,
                                  random.Random(3))
    payloads = [order.model_dump(mode="json") for order in orders]
    report = profit.summary(payloads, COSTS, [], 30, NOW)
    for part in ("daily", "products"):
        assert sum(row["profit"] for row in report[part]) == report["profit"]
    parts = report["shipping_collected"] - sum(report[name] for name in profit.COSTS) - report["refunds"]
    assert sum(row["revenue"] for row in report["products"]) + parts == report["profit"] - report["refunds"]
    assert report["revenue"] - sum(report[name] for name in profit.COSTS) == report["profit"]
    assert len(report["daily"]) == 31 and report["previous"]["orders"] > 50
    assert all(row["profit"] < 0 for row in report["worst"]) and len(report["worst"]) <= 10
    lines = profit.orders_csv(payloads, COSTS, [], 30, NOW).splitlines()
    assert len(lines) == report["orders"] + 1 and lines[0].startswith("\ufefforder;date;net_sales")
    assert sum(round(float(line.split(";")[-1].replace(",", ".")) * 100) for line in lines[1:]) == report["profit"]


def test_profit_without_costs_says_what_is_missing():
    products = {"KAWA": {"sku": "KAWA", "name": "Kawa", "price": 5000, "cost": None, "stock": None, "lowest": None}}
    orders = testshop.make_orders(products, testshop.OrdersInput(count=5, refund_share=0), 1, NOW, random.Random(1))
    report = profit.summary([order.model_dump(mode="json") for order in orders], COSTS, [], 31, NOW)
    assert report["orders"] == 0 and report["incomplete"] == 5 and report["margin_percent"] is None
    assert report["missing_costs"][0]["sku"] == "KAWA"


def test_what_a_model_sees_has_no_order_and_no_date():
    orders = testshop.make_orders(shop(), testshop.OrdersInput(count=50), 1001, NOW, random.Random(1))
    seen = str(profit.facts(profit.summary([order.model_dump(mode="json") for order in orders], COSTS, [], 31, NOW)))
    assert "T-10" not in seen and "2026" not in seen and "Kawa" in seen


def test_catalog_uses_the_lowest_price_typed_by_the_owner():
    rows = [{"sku": "A", "name": "A", "price": 12300, "cost": None, "stock": 3, "lowest": 9840},
            {"sku": "B", "name": "B", "price": 12300, "cost": None, "stock": None, "lowest": None}]
    days = testshop.catalog(rows, date(2026, 12, 23))
    coupon = connector.ProductCoupon(kind="percent", value=10)
    check = connector.check_catalog(connector.CatalogCheck(coupons=[coupon], price_vat_bps=2300,
                                                           sold={"A": 5, "B": 5}), days)
    items = {item["sku"]: item for item in check["items"]}
    assert check["observed_days"] == 30
    assert items["A"]["lowest_seen"] == 8000 and items["A"]["not_a_new_low"] and items["A"]["stock_short"]
    assert displayed_amount(items["B"]["campaign_price"], 2300) == 11070 and not items["B"]["not_a_new_low"]


# --- through the API --------------------------------------------------------------------------------------------------

pytest_db = pytest.mark.db


@pytest.fixture
def owner(make_client, world):
    ideas = {"products": [{"name": "Miód lipowy", "price_with_vat": 39.99, "purchase_cost": 18.5, "stock": 30}]}
    client = make_client(provider=FakeProvider(responder=lambda *_: ideas))
    client.headers.update(sign_in(client, "owner@a.example"))
    return client


def add(client, world, **fields):
    return client.post(f"/organizations/{world['agency']}/stores", json={"name": "Moja kawa", "kind": "test", **fields})


@pytest_db
def test_add_change_and_delete_a_store(owner, world, make_client):
    created = add(owner, world, sample="coffee")
    assert created.status_code == 201
    store = created.json()["store_id"]
    assert add(owner, world).json()["code"] == "name_taken"
    assert owner.post(f"/organizations/{world['other']}/stores", json={"name": "X", "kind": "test"}).status_code == 404
    assert add(owner, world, name="Adres", domain="not a domain").status_code == 422
    real = add(owner, world, name="Prawdziwy", kind="woocommerce", domain="https://Sklep.pl/koszyk").json()["store_id"]
    stores = {item["id"]: item for org in owner.get("/me").json()["organizations"] for item in org["stores"]}
    assert stores[real]["domain"] == "sklep.pl" and stores[store]["kind"] == "test"
    assert owner.patch(f"/stores/{store}", json={"name": "Nowa nazwa", "domain": ""}).status_code == 200
    assert owner.delete(f"/stores/{real}").json()["code"] == "not_a_test_shop"
    assert owner.delete(f"/stores/{world['oakline']}").status_code == 409
    other = make_client()
    for email in ("operator@a.example", "support@a.example"):
        headers = sign_in(other, email)
        assert other.post(f"/organizations/{world['agency']}/stores", headers=headers,
                          json={"name": "Y", "kind": "test"}).status_code == 403
        assert other.delete(f"/stores/{store}", headers=headers).status_code == 403
    assert owner.delete(f"/stores/{store}").status_code == 200
    assert owner.get(f"/stores/{store}/profit").status_code == 404


@pytest_db
def test_a_new_address_needs_a_new_permission(owner, world, platform):
    platform.authorize_readiness(world["oakline"], "shop.example.com", "Jan")
    path = f"/stores/{world['oakline']}"
    owner.patch(path, json={"name": "Oakline", "domain": "shop.example.com"})
    assert platform.store_for_user(world["owner@a.example"], world["oakline"])["readiness_authorized_by"] == "Jan"
    owner.patch(path, json={"name": "Oakline", "domain": "other.example.com"})
    assert platform.store_for_user(world["owner@a.example"], world["oakline"])["readiness_authorized_by"] is None


@pytest_db
def test_products_orders_and_reports_of_a_test_shop(owner, world):
    path = f"/stores/{add(owner, world).json()['store_id']}"
    assert owner.post(path + "/test/orders", json={}).json()["code"] == "no_products"
    product = {"name": "Kawa Łódź", "price": 12300, "cost": 6000, "stock": 2, "lowest": None}
    assert owner.post(path + "/test/products", json={"products": [product]}).json() == {"saved": ["KAWA-LODZ"]}
    assert len(owner.post(path + "/test/products/sample", json={"kind": "coffee"}).json()["saved"]) == 8
    assert owner.post(path + "/test/products/sample", json={"kind": "coffee"}).json()["saved"] == []
    idea = owner.post(path + "/test/products/ideas", json={"description": "Miody z pasieki", "count": 1})
    assert idea.json() == {"saved": ["MIOD-LIPOWY"]}
    basket = {"lines": [{"sku": "KAWA-LODZ", "qty": 2}], "coupon": {"kind": "fixed", "value": 5000}, "fee": 1500}
    order = owner.post(path + "/test/order", json=basket)
    assert order.json() == {"order_id": "T-1001", "before": 24600, "discount": 5000, "delivery": 1500, "charged": 21100,
                            "profit": 3388}
    assert owner.post(path + "/test/order", json=basket).json()["code"] == "out_of_stock"
    owner.post(path + "/test/products", json={"products": [{"sku": "NEW", "name": "New", "price": 1000}]})
    unknown = owner.post(path + "/test/order", json={"lines": [{"sku": "NEW", "qty": 1}]}).json()
    assert unknown["charged"] == 2499 and unknown["profit"] is None
    owner.delete(path + "/test/products/NEW")
    assert owner.post(path + "/test/orders", json={"count": 40, "days": 20}).json() == {"orders": 40}
    state = owner.get(path + "/test/products").json()
    assert state["orders"] == 42 and next(row for row in state["products"] if row["sku"] == "KAWA-LODZ")["stock"] == 0
    report = owner.get(path + "/profit?days=30").json()
    assert report["orders"] + report["excluded"] + report["incomplete"] == 42
    assert report["profit"] and len(report["daily"]) == 31
    assert owner.get(path + "/profit.csv").text.count("\r\n") == report["orders"] + 1
    campaign = owner.post(path + "/insights/v1/orders/report", json={"days": 30}).json()
    assert campaign["accepted_orders"] == report["orders"]
    check = owner.post(path + "/insights/v1/catalog/check", json={"sold": {"KAWA-LODZ": 2}}).json()
    assert check["observed_days"] == 30 and check["items"][0]["stock_short"]
    assert owner.post(path + "/connector/key").json()["code"] == "test_shop"
    assert owner.delete(path + "/test/products/KAWA-LODZ").status_code == 200
    assert owner.delete(path + "/insights/v1/orders").json() == {"deleted": 42}


@pytest_db
def test_a_real_shop_never_gets_invented_data(owner, world):
    path = f"/stores/{world['oakline']}/test"
    product = {"products": [{"name": "X", "price": 100}]}
    for call in (owner.get(path + "/products"), owner.post(path + "/products", json=product),
                 owner.post(path + "/orders", json={}), owner.post(path + "/products/sample", json={"kind": "home"}),
                 owner.post(path + "/order", json={"lines": [{"sku": "X", "qty": 1}]})):
        assert call.status_code == 409 and call.json()["code"] == "not_a_test_shop"


@pytest_db
def test_rules_and_reply_through_the_api(make_client, world, platform):
    answer = {"language": "en", "topic": "delivery", "urgent": False, "summary": "Late parcel.",
              "sources": ["shop-rules#1"], "reply": "Delivery takes 3 days. [name]", "missing": ""}
    client = make_client(provider=FakeProvider(responder=lambda *_: answer))
    support, boss = sign_in(client, "support@a.example"), sign_in(client, "owner@a.example")
    path = f"/stores/{world['oakline']}"
    assert client.put(path + "/rules", headers=support, json={"body": "x"}).status_code == 403
    assert client.put(path + "/rules", headers=boss, json={"body": "Delivery takes 3 days."}).status_code == 200
    message = {"message": "My name is Jan Nowak. Where is my parcel?", "language": "en"}
    draft = client.post(path + "/ai/reply", headers=support, json=message)
    assert draft.status_code == 200 and draft.json()["sources"] == {"shop-rules#1": "Delivery takes 3 days."}
    with platform.pool.connection() as conn:
        assert "Nowak" not in str(conn.execute("SELECT details::text FROM audit_events").fetchall())
    off = make_client()
    refused = off.post(path + "/ai/reply", headers=sign_in(off, "support@a.example"), json=message)
    assert refused.status_code == 409 and "Settings" in refused.json()["message"]


@pytest_db
def test_explanations_need_orders(make_client, world):
    advice = {"summary": "All good.", "actions": []}
    provider = FakeProvider(responder=lambda *_: advice)
    client = make_client(provider=provider)
    client.headers.update(sign_in(client, "owner@a.example"))
    path = f"/stores/{add(client, world, sample='home').json()['store_id']}"
    assert client.post(path + "/ai/profit", json={}).json()["code"] == "no_orders"
    client.post(path + "/test/orders", json={"count": 30})
    assert client.post(path + "/ai/profit", json={"language": "pl"}).json() == advice
    order = {"order_id": "SECRET-1", "shipping": 0, "expenses": 15800,
             "lines": [{"line_id": "1", "sku": "KAWA", "qty": 1, "net_sales": 20000}]}
    plan = {"orders": [order], "scenario": "coupons", "sku": None, "vat_bps": 2300, "sequential": False,
            "coupons": [{"kind": "percent", "value": 20}, {"kind": "fixed", "value": 1000}],
            "threshold": 0, "alternative_threshold": 0, "fee": 0}
    assert client.post(path + "/ai/campaign", json={"plan": plan}).json() == advice
    sent = provider.calls[-1].user
    assert "SECRET" not in sent and "20% off" in sent and "10.00 PLN off the basket" in sent


KEY = "sk-ant-" + "a1B2" * 8


@pytest_db
def test_an_owner_connects_ai_with_a_key(make_client, world, platform, caplog):
    working, used = [True], []

    def connect(connection):
        used.append((connection.provider, connection.key))
        return FakeProvider(responder=lambda *_: {"ok": True} if working[0] else LLMError("x", status=401))

    client = make_client(connect=connect)
    boss, support = sign_in(client, "owner@a.example"), sign_in(client, "support@a.example")
    path = f"/stores/{world['oakline']}/ai"
    assert client.put(path, headers=support, json={"provider": "anthropic", "key": KEY}).status_code == 403
    assert client.put(path, headers=boss, json={"provider": "anthropic", "key": "my password"}).json()["code"] == "ai_format"
    working[0] = False
    assert client.put(path, headers=boss, json={"provider": "anthropic", "key": KEY}).json()["code"] == "ai_key"
    assert client.get(path, headers=boss).json()["on"] is False  # a refused key is not kept
    working[0] = True
    assert client.put(path, headers=boss, json={"provider": "anthropic", "key": f" {KEY}\n"}).status_code == 200
    status = client.get(path, headers=boss)
    assert status.json()["on"] is True and status.json()["key_end"] == KEY[-4:] and KEY not in status.text
    assert used[-1] == ("anthropic", KEY)

    # The key serves every store of this organization and no other one. It is stored encrypted and logged nowhere.
    stores = [store for org in client.get("/me", headers=boss).json()["organizations"] for store in org["stores"]]
    assert all(store["capabilities"]["ai"] for store in stores)
    assistant = client.app.state.assistant
    assert assistant.on(world["bergwerk"]) and not assistant.on(world["lale"])
    with platform.pool.connection() as conn:
        saved = conn.execute("SELECT key_encrypted FROM organization_ai").fetchone()
        assert KEY.encode() not in bytes(saved["key_encrypted"])
        assert KEY not in str(conn.execute("SELECT * FROM audit_events").fetchall())
    assert KEY not in caplog.text
    assistant.box = KeyBox("y" * 32)  # a database restored next to another secret: off, not an error
    assert client.get(path, headers=boss).json()["on"] is False
    assistant.box = KeyBox("x" * 32)
    assert client.delete(path, headers=support).status_code == 403
    assert client.delete(path, headers=boss).status_code == 200
    assert client.get(path, headers=boss).json()["on"] is False


def test_the_console_and_the_terminal_use_the_same_models():
    script = (Path(__file__).resolve().parents[2] / "scripts" / "ai_key.py").read_text()
    for name in ("openai", "anthropic", "gemini", "chatllm"):
        assert f'"LLM_MODEL": "{PRESETS[name].model}"' in script
        assert name in {"openai", "anthropic"} or PRESETS[name].base_url in script


@pytest_db
def test_any_provider_and_model_can_be_connected(make_client, world):
    used = []

    def connect(connection):
        used.append(connection)
        return FakeProvider(responder=lambda *_: LLMError("x", status=404) if connection.model == "gone"
                            else {"ok": True})

    client = make_client(connect=connect)
    client.app.state.assistant.models = lambda connection: ["one", "two"] if connection.key == "gsk_12345678" else []
    headers = sign_in(client, "owner@a.example")
    path = f"/stores/{world['oakline']}/ai"
    save = lambda **body: client.put(path, headers=headers, json=body)  # noqa: E731

    assert save(provider="gemini", key="AIzaSyExample0123").status_code == 200  # no "sk-" needed
    assert (used[-1].base_url, used[-1].model) == (PRESETS["gemini"].base_url, PRESETS["gemini"].model)
    assert save(provider="chatllm", key="s2_abcdef0123").status_code == 200 and used[-1].model == "route-llm"

    groq = {"provider": "groq", "key": "gsk_12345678"}
    assert client.post(path + "/models", headers=headers, json=groq).json() == {"models": ["one", "two"]}
    assert save(**groq).json()["code"] == "ai_choose"  # this provider has no default model
    assert save(**groq, model="gone").json()["code"] == "ai_model"
    assert save(**groq, model="two").status_code == 200
    assert save(provider="groq", model="one").status_code == 200 and used[-1].key == "gsk_12345678"  # the saved key
    assert save(provider="mistral", model="one").json()["code"] == "ai_key_needed"

    own = {"provider": "other", "key": "secret-key", "model": "m", "base_url": "https://llm.example.com/v1/"}
    assert save(**own).status_code == 200 and used[-1].base_url == "https://llm.example.com/v1"
    assert client.get(path, headers=headers).json()["base_url"] == "https://llm.example.com/v1"
    # The saved key never goes to another address.
    moved = {"provider": "other", "model": "m", "base_url": "https://thief.example.com/v1"}
    assert save(**moved).json()["code"] == "ai_key_needed"
    for wrong in ("http://llm.example.com", "https://127.0.0.1/v1", "https://localhost/v1", "https://a@b.example.com",
                  "https://db.internal/v1", "https://llm.example.com:5432/v1", "https://llm.example.com/v1?x=1", ""):
        assert save(**{**own, "base_url": wrong}).json()["code"] == "ai_address", wrong


@pytest.mark.parametrize("answers", [["10.0.0.5"], ["127.0.0.1"], ["93.184.216.34", "192.168.1.1"], ["::1"], []])
def test_a_typed_address_cannot_lead_into_the_server(monkeypatch, answers):
    monkeypatch.setattr(providers.socket, "getaddrinfo", lambda *_a, **_k: [(0, 0, 0, "", (ip, 443)) for ip in answers])
    with pytest.raises(TransportError, match="not public"):
        providers.PublicTransport().request("GET", "https://llm.example.com/v1/models")


@pytest_db
@pytest.mark.parametrize("language", ["en", "pl"])
def test_one_click_opens_a_finished_example(make_client, world, language):
    client = make_client()
    boss, helper = sign_in(client, "owner@a.example"), sign_in(client, "operator@a.example")
    path = f"/organizations/{world['agency']}/example"
    assert client.post(path, headers=helper, json={}).status_code == 403
    assert client.post(path, headers=sign_in(client, "owner@b.example"), json={}).status_code == 404
    store = client.post(path, headers=boss, json={"language": language}).json()["store_id"]
    assert client.post(path, headers=boss, json={"language": "en"}).json()["store_id"] == store  # not a second one
    get = lambda what: client.get(f"/stores/{store}{what}", headers=boss).json()  # noqa: E731
    report, [sale] = get("/profit?days=30"), get("/campaigns")["items"]
    assert report["profit"] > 0 and report["incomplete"] == 0 and len(report["products"]) == 7  # one stopped selling
    sales = get("/sales")
    assert {"growing", "stopped"} <= {row["state"] for row in sales["products"]} and sales["hours"]["enough"]
    assert sales["hours"]["best_block"] == 6 and get("/together")["pairs"] and get("/ads")["products"]
    # The story of the example: more orders, less money.
    assert sale["status"] == "finished" and sale["result"]["during"]["orders"] > sale["result"]["before"]["orders"]
    assert sale["result"]["change"] < 0
    state = get("/attention")
    assert {"campaign", "losing_products"} & {item["kind"] for item in state["items"]} and state["month"]["goal"]


def test_samples_have_the_same_products_in_both_languages():
    for kind in testshop.SAMPLES:
        polish, english = testshop.sample_products(kind), testshop.sample_products(kind, "en")
        assert [item.price for item in polish] == [item.price for item in english]
        assert not {item.name for item in polish} & {item.name for item in english} - {"Espresso Blend 1 kg"}
