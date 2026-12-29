"""The gateway's promises: one sign-in, store-scoped access, roles, and credentials that never leave the server."""

import psycopg
import pytest
from conftest import PASSWORD, sign_in

from agentready_gateway.cli import seed_demo
from agentready_gateway.db import migrate

pytestmark = pytest.mark.db


def test_sign_in_me_and_sign_out(make_client, world):
    client = make_client()
    assert client.get("/me").status_code == 401
    wrong = client.post("/auth/login", json={"email": "owner@a.example", "password": "not the password"})
    assert wrong.status_code == 401 and wrong.json()["code"] == "invalid_credentials"
    unknown = client.post("/auth/login", json={"email": "nobody@a.example", "password": PASSWORD})
    assert unknown.json() == wrong.json()  # an unknown address looks the same as a wrong password

    headers = sign_in(client, "OWNER@a.example ")
    me = client.get("/me", headers=headers).json()
    assert me["user"]["email"] == "owner@a.example"
    [org] = me["organizations"]
    assert org["name"] == "Agency A" and org["role"] == "owner"
    stores = {store["name"]: store for store in org["stores"]}
    assert set(stores) == {"Oakline Home", "Bergwerk Outdoor"}  # never another organization's store
    assert stores["Oakline Home"]["capabilities"] == {"orders": True, "knowledge": True, "readiness": True,
                                                      "ai": False}
    assert stores["Bergwerk Outdoor"]["capabilities"]["orders"] is False
    assert "cf-key" not in str(me) and "commerceflow_instance" not in str(me)

    assert client.post("/auth/logout", headers=headers).status_code == 200
    assert client.get("/me", headers=headers).status_code == 401


def test_repeated_failures_are_throttled(make_client, world):
    client = make_client()
    for _ in range(5):
        client.post("/auth/login", json={"email": "owner@a.example", "password": "wrong password here"})
    blocked = client.post("/auth/login", json={"email": "owner@a.example", "password": PASSWORD})
    assert blocked.status_code == 429
    assert client.post("/auth/login", json={"email": "operator@a.example", "password": PASSWORD}).status_code == 200


def test_disabled_people_cannot_sign_in(make_client, world, platform):
    client = make_client()
    headers = sign_in(client, "operator@a.example")
    with platform.pool.connection() as conn:
        conn.execute("UPDATE users SET disabled_at = now() WHERE email = 'operator@a.example'")
    assert client.get("/me", headers=headers).status_code == 401
    assert client.post("/auth/login", json={"email": "operator@a.example", "password": PASSWORD}).status_code == 401


def test_other_organizations_stores_do_not_exist_for_you(make_client, world, modules):
    client = make_client()
    headers = sign_in(client, "owner@b.example")
    for path in ("/overview", "/orders", "/reviews", "/tickets", "/readiness", "/activity"):
        response = client.get(f"/stores/{world['oakline']}{path}", headers=headers)
        assert response.status_code == 404, path
    ask = client.post(f"/stores/{world['oakline']}/knowledge/ask", headers=headers, json={"question": "Returns?"})
    assert ask.status_code == 404
    assert modules.cf_requests == [] and modules.kc_requests == []


def test_roles_decide_what_each_person_can_do(make_client, world, modules):
    client = make_client()
    oakline = world["oakline"]
    support = sign_in(client, "support@a.example")
    assert client.get(f"/stores/{oakline}/orders", headers=support).status_code == 403
    assert client.post(f"/stores/{oakline}/reviews/7/decision", headers=support,
                       json={"decision": "approve", "reason": "Customer confirmed"}).status_code == 403
    assert client.get(f"/stores/{oakline}/tickets", headers=support).status_code == 200

    operator = sign_in(client, "operator@a.example")
    decided = client.post(f"/stores/{oakline}/reviews/7/decision", headers=operator,
                          json={"decision": "approve", "reason": "Customer confirmed by phone"})
    assert decided.status_code == 200 and decided.json()["status"] == "approved"
    forwarded = modules.cf_requests[-1]
    assert forwarded.headers["x-reviewer"] == "operator@a.example"
    conflict = client.post(f"/stores/{oakline}/reviews/8/decision", headers=operator,
                           json={"decision": "reject", "reason": "Address cannot be verified"})
    assert conflict.status_code == 409 and "internal detail" not in conflict.text
    assert client.post(f"/stores/{oakline}/readiness/authorization", headers=operator,
                       json={"domain": "shop.example.com", "authorized_by": "A. Owner", "confirmed": True}
                       ).status_code == 403

    activity = client.get(f"/stores/{oakline}/activity", headers=operator).json()["items"]
    assert [item["action"] for item in activity] == ["review.decided"]
    assert activity[0]["actor"] == "operator@a.example"


def test_stores_without_order_operations_say_so(make_client, world, modules):
    client = make_client()
    headers = sign_in(client, "owner@a.example")
    response = client.get(f"/stores/{world['bergwerk']}/orders", headers=headers)
    assert response.status_code == 409 and response.json()["code"] == "not_connected"
    assert modules.cf_requests == []
    overview = client.get(f"/stores/{world['bergwerk']}/overview", headers=headers).json()
    assert overview["orders"] is None and overview["knowledge"]["tenant"] == "bergwerk"


def test_overview_combines_modules_and_survives_an_outage(make_client, world, modules):
    client = make_client()
    headers = sign_in(client, "owner@a.example")
    overview = client.get(f"/stores/{world['oakline']}/overview", headers=headers).json()
    assert overview["orders"]["pending_reviews"] == 1 and overview["orders"]["agreement_rate"] == 1.0
    assert overview["tickets"] == {"waiting": 1, "total": 1, "triaged": 1, "new": 0, "failed": 0,
                                   "with_policy_source": 1}
    assert overview["knowledge"] == {"tenant": "oakline", "reachable": True}
    modules.cf_down = True
    degraded = client.get(f"/stores/{world['oakline']}/overview", headers=headers)
    assert degraded.status_code == 200 and degraded.json()["orders_error"]
    assert client.get(f"/stores/{world['oakline']}/orders", headers=headers).status_code == 503


def test_knowledge_tokens_carry_the_store_tenant_and_the_callers_clearance(make_client, world, modules, platform):
    client = make_client()
    question = {"question": "My name is Jan Nowak. How long do I have to return a chair?", "language": "en"}
    for email, view, clearance in (("owner@a.example", "team", "staff"),
                                   ("support@a.example", "team", "support_agent"),
                                   ("owner@a.example", "customer", "customer")):
        headers = sign_in(client, email)
        response = client.post(f"/stores/{world['bergwerk']}/knowledge/ask", headers=headers,
                               json=question | {"view": view})
        assert response.status_code == 200 and response.json()["clearance"] == clearance
        claims = modules.kc_claims()
        assert (claims["tenant"], claims["role"]) == ("bergwerk", clearance)
        assert claims["exp"] - claims["iat"] <= 120
    assert response.json()["sources"]
    with platform.pool.connection() as conn:
        details = conn.execute("SELECT details::text FROM audit_events WHERE action = 'knowledge.asked'").fetchall()
    assert details and all("Nowak" not in row["details"] for row in details)
    tampered = client.post(f"/stores/{world['bergwerk']}/knowledge/ask", headers=headers,
                           json=question | {"tenant": "lale"})
    assert tampered.status_code == 422


def test_readiness_needs_written_permission_and_respects_the_interval(make_client, world, modules):
    calls = []

    async def reader(url):
        calls.append(url)
        if url.endswith("/.well-known/ucp"):
            return "http_404", b""
        if "/products" in url:
            return "ok", (b'[{"id": 5, "name": "Mug", "is_in_stock": true,'
                          b' "prices": {"price": "4900", "currency_code": "PLN"}}]')
        return "ok", b'{"namespaces": ["wc/store/v1"]}'

    client = make_client(scanner=reader)
    oakline = world["oakline"]
    owner = sign_in(client, "owner@a.example")
    refused = client.post(f"/stores/{oakline}/readiness/scan", headers=owner)
    assert refused.status_code == 409 and calls == []
    for bad in ("https://shop.example.com", "shop.example.com/path", "localhost", "10.0.0.1", "shop.local"):
        response = client.post(f"/stores/{oakline}/readiness/authorization", headers=owner,
                               json={"domain": bad, "authorized_by": "A. Owner", "confirmed": True})
        assert response.status_code == 422, bad
    assert client.post(f"/stores/{oakline}/readiness/authorization", headers=owner,
                       json={"domain": "Shop.Example.com", "authorized_by": "A. Owner", "confirmed": False}
                       ).status_code == 422
    granted = client.post(f"/stores/{oakline}/readiness/authorization", headers=owner,
                          json={"domain": "Shop.Example.com", "authorized_by": "A. Owner", "confirmed": True})
    assert granted.json()["domain"] == "shop.example.com"

    report = client.post(f"/stores/{oakline}/readiness/scan", headers=owner).json()
    assert report["checks"] == {"store_api": "ok", "ucp": "http_404", "product": "ok"}
    assert (report["passed"], report["total"]) == (2, 3)
    assert all(url.startswith("https://shop.example.com/") for url in calls)
    assert client.post(f"/stores/{oakline}/readiness/scan", headers=owner).status_code == 429

    html = client.get(f"/stores/{oakline}/readiness/{report['id']}", headers=owner)
    assert html.status_code == 200 and "shop.example.com" in html.text
    assert html.headers["content-security-policy"].startswith("default-src 'none'")
    other = sign_in(client, "owner@b.example")
    assert client.get(f"/stores/{world['lale']}/readiness/{report['id']}", headers=other).status_code == 404


def test_migrations_run_once_and_history_is_append_only(conninfo, platform):
    with psycopg.connect(conninfo, autocommit=True) as conn:
        assert migrate(conn) == []
    platform.record("test.event")
    with platform.pool.connection() as conn, pytest.raises(psycopg.errors.RaiseException):
        conn.execute("DELETE FROM audit_events")


def test_one_backend_tenant_cannot_serve_two_stores(platform, world):
    with pytest.raises(psycopg.errors.UniqueViolation):
        platform.create_store(world["other"], "Copy", "PLN", knowledge_tenant="oakline")
    with pytest.raises(psycopg.errors.UniqueViolation):
        platform.create_store(world["other"], "Copy", "PLN", commerceflow_instance="default")


def test_demo_seed_runs_once(platform):
    first = seed_demo(platform)
    assert first["seeded"] and len(first["people"]) == 3
    assert all(len(person["password"]) >= 20 for person in first["people"])
    assert seed_demo(platform) == {"seeded": False}


def test_prospect_pairs_are_owner_only_and_currency_scoped(make_client, world, monkeypatch):
    calls = []

    async def reader(url):
        calls.append(url)
        return "ok", b"""
        <p>Free shipping from 100 EUR</p><a href="https://other.example/returns">Returns</a>
        <div class="product"><a href="/beans">Beans</a><span>70.10 EUR</span></div>
        <div class="product"><a href="/filter">Filter</a><span>29.90 EUR</span></div>
        <div class="product"><a href="/scoop">Scoop</a><span>30.00 USD</span></div>"""

    monkeypatch.setattr("agentready_cloud.client.read_public", reader)
    client = make_client()
    path = f"/stores/{world['oakline']}/prospect"
    body = {"url": "https://shop.example.com/item?ref=ad"}
    operator = sign_in(client, "operator@a.example")
    assert client.post(path, headers=operator, json=body).status_code == 403
    owner = sign_in(client, "owner@a.example")
    assert client.post(path, headers=owner, json={"url": "127.0.0.1"}).status_code == 422
    assert not calls
    response = client.post(path, headers=owner, json=body)
    assert response.status_code == 200
    assert calls == ["https://shop.example.com/"]
    assert response.json()["bundles"] == [
        {"base": "Beans", "extra": "Filter", "currency": "EUR", "total": "100.00",
         "addon": "29.90", "excess": "0.00"}
    ]


def test_insights_are_owner_only_and_reject_duplicate_orders(make_client, world):
    client = make_client()
    path = f"/stores/{world['oakline']}/insights"
    header = "order,buyer,sku,units,stock,subtotal,cost,shipping,quoted,charged"
    row = "O1,B1,SKU1,2,1,100,95,10,110,100"
    body = {"data": f"{header}\n{row}", "discount": 10}
    operator = sign_in(client, "operator@a.example")
    assert client.post(path, headers=operator, json=body).status_code == 403
    owner = sign_in(client, "owner@a.example")
    assert client.post(path, headers=owner, json={**body, "data": body["data"] + "\n" + row}).status_code == 422
    report = client.post(path, headers=owner, json=body).json()
    assert report["orders"] == report["negative"] == report["mismatches"] == 1
    assert report["scenario"].split()[0] == "-15.00"


def test_automation_owner_access_and_pause(make_client, world, monkeypatch, tmp_path):
    from agentready_gateway import automation

    monkeypatch.setattr(automation, "ROOT", tmp_path)
    monkeypatch.setattr(automation, "QA", tmp_path)
    client = make_client()
    path = f"/stores/{world['oakline']}"
    owner = sign_in(client, "owner@a.example")
    operator = sign_in(client, "operator@a.example")
    data = {"url": "https://shop.example/products"}
    assert client.put(path + "/watch", headers=operator, json=data).status_code == 403
    assert client.get(path + "/automation", headers=operator).status_code == 403
    assert client.put(path + "/watch", headers=owner, json={"url": "localhost"}).status_code == 422
    first = client.put(path + "/watch", headers=owner, json=data).json()
    assert first["source"] == "https://shop.example/"
    assert client.put(path + "/watch", headers=owner, json=data).json() == first
    assert client.delete(path + "/watch", headers=owner).json()["active"] is False
    assert client.get(path + "/automation", headers=owner).json()["watch"]["active"] is False
