import asyncio
from concurrent.futures import ThreadPoolExecutor

from agentready_gateway import automation
from agentready_gateway.app import Throttle


def test_concurrent_requests_cannot_exceed_budget():
    budget = Throttle(limit=10, window=60)
    with ThreadPoolExecutor(max_workers=12) as pool:
        assert sum(pool.map(budget.acquire, ["owner"] * 100)) == 10
    assert budget.acquire("another owner")


def test_watch_retries_timeout_then_returns_to_daily_schedule(tmp_path, monkeypatch):
    path = tmp_path / "1.json"
    monkeypatch.setattr(automation.time, "time", lambda: 1000)
    baseline = {"checked": "yesterday"}
    automation.save(path, {"active": True, "source": "https://shop.example/", "next": 0, "latest": baseline})

    async def timeout(_):
        return "timeout", b""

    async def success(_):
        return "ok", b'<a href="/contact">Contact us</a>'

    asyncio.run(automation.refresh(path, timeout))
    failed = automation.load(path)
    assert failed["latest"] == baseline
    assert failed["next"] == 1900
    monkeypatch.setattr(automation.time, "time", lambda: 1900)
    asyncio.run(automation.refresh(path, success))
    recovered = automation.load(path)
    assert recovered["previous"] == baseline
    assert recovered["next"] == 1900 + 86400
    assert recovered["failures"] == 0


def test_pause_during_request_wins(tmp_path):
    path = tmp_path / "1.json"
    automation.save(path, {"active": True, "source": "https://shop.example/", "next": 0})

    async def pause(_):
        automation.save(path, {"active": False})
        return "ok", b'<a href="/help">Contact</a>'

    asyncio.run(automation.refresh(path, pause))
    assert automation.load(path) == {"active": False}


def test_resume_preserves_history_only_for_same_domain():
    old = {"active": False, "latest": {"checked": "yesterday"}, "source": "https://shop.example/"}
    resumed = automation.schedule(old, old["source"])
    assert resumed["latest"] == old["latest"] and resumed["active"]
    assert "latest" not in automation.schedule(old, "https://other.example/")


def test_watch_limits_network_retries_and_respects_access_denial(tmp_path, monkeypatch):
    path = tmp_path / "1.json"
    automation.save(path, automation.schedule({}, "https://shop.example/"))
    clock = 100
    monkeypatch.setattr(automation.time, "time", lambda: clock)

    async def unavailable(_):
        return "http_503", b""

    for wait in (900, 3600, 86400):
        asyncio.run(automation.refresh(path, unavailable))
        clock += wait
        assert automation.load(path)["next"] == clock

    async def denied(_):
        return "http_403", b""

    automation.save(path, automation.schedule({}, "https://shop.example/"))
    asyncio.run(automation.refresh(path, denied))
    assert automation.load(path)["next"] == clock + 86400


def test_t10_pilot_matrix(tmp_path, monkeypatch):
    from secrets import token_hex
    from unittest.mock import Mock

    import pytest
    from fastapi.testclient import TestClient

    from agentready_gateway import automation
    from agentready_gateway.app import create_app
    from agentready_gateway.config import Settings

    env = {"COMMERCEFLOW_PILOT_A_KEY": token_hex(24), "COMMERCEFLOW_PILOT_B_KEY": token_hex(24)}
    settings = Settings.from_env(env)
    with pytest.raises(RuntimeError):
        Settings.from_env({**env, "COMMERCEFLOW_PILOT_B_KEY": env["COMMERCEFLOW_PILOT_A_KEY"]})
    monkeypatch.setattr(automation, "ROOT", tmp_path / "watch")
    monkeypatch.setattr(automation, "QA", tmp_path / "qa")
    automation.save(automation.QA / "latest.json", {"result": "legacy"})
    db = Mock()
    sessions = {"owner": 1, "support": 2, "other": 3, "other-support": 4}
    db.session_user.side_effect = lambda token: {"id": sessions[token]} if token in sessions else None
    db.revoke_session.side_effect = sessions.pop
    members = {(1, 1): "owner", (2, 1): "support_agent", (3, 2): "owner", (4, 2): "support_agent"}
    stores = {1: "pilot-a", 2: "pilot-b"}
    db.store_for_user.side_effect = lambda uid, sid: (
        {"id": sid, "role": members[uid, sid], "organization_id": sid, "commerceflow_instance": stores[sid],
         "knowledge_tenant": stores[sid]} if (uid, sid) in members else None)
    db.report_html.side_effect = lambda sid, rid: stores[sid] if rid == sid else None
    db.events.side_effect = lambda sid, **kw: [{"id": 1, "source": stores[sid]}]
    knowledge = Mock()
    policies = {"pilot-a": "14 days", "pilot-b": "30 days"}
    knowledge.ask.side_effect = lambda subject, tenant, role, question, lang: {
        "status": "ok", "answer": policies[tenant]}
    clients = {}
    for sid, name in stores.items():
        clients[name] = Mock()
        clients[name].request.return_value = [{"id": 42, "amount": sid * 100}]
        automation.save(automation.QA / str(sid) / "latest.json", {"result": name})
        automation.save(automation.ROOT / f"{sid}.json", {"source": name})

    with TestClient(create_app(settings, platform=db, commerceflow=clients, knowledgecore=knowledge)) as client:
        for token, uid in list(sessions.items()):
            client.headers["Authorization"] = f"Bearer {token}"
            for sid, name in stores.items():
                root = f"/stores/{sid}"
                role = members.get((uid, sid))
                denied = 404 if not role else 403 if role == "support_agent" else None
                for path in ("/orders", "/activity", "/automation", f"/readiness/{sid}"):
                    response = client.get(root + path)
                    assert response.status_code == (denied or 200)
                    assert response.headers["cache-control"] == "private, no-store"
                answer = client.post(root + "/knowledge/ask", json={"question": "Returns?"})
                assert answer.status_code == (200 if role else 404)
                if role:
                    assert answer.json()["answer"] == policies[name]
                if not denied:
                    assert client.get(root + "/orders").json() == [{"id": 42, "amount": sid * 100}]
                    assert client.get(root + "/activity").json()["items"][0]["source"] == name
                    assert client.get(root + "/readiness/" + str(sid)).text == name
                    assert client.get(root + "/readiness/" + str(3 - sid)).status_code == 404
                    assert client.get(root + "/automation").json() == {
                        "shopper": {"result": name}, "watch": {"source": name}}
        client.headers["Authorization"] = "Bearer owner"
        members[1, 2] = "owner"
        assert client.get("/stores/2/orders").json()[0]["amount"] == 200
        assert client.get("/stores/1/orders").json()[0]["amount"] == 100
        del members[1, 2]
        assert client.get("/stores/2/readiness/2").status_code == 404
        assert client.post("/auth/logout").status_code == 200
        assert client.get("/stores/1/readiness/1").status_code == 401
