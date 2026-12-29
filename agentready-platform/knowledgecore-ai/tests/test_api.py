"""HTTP contract, authenticated scope and isolated PostgreSQL integration."""

import json
import secrets
import time
from unittest.mock import Mock

import jwt
import psycopg
import pytest
from fastapi.testclient import TestClient

from knowledgecore import api
from knowledgecore.answers import UNKNOWN, Answer, AnswerError, Claim

QUESTION = {"question": "Can I use BLIK?", "language": "en"}
BLIK = "Payment\n\nYou can use BLIK, a card or a bank transfer to pay."
SAMPLE = Answer("answered", "en", "Yes.", (Claim("Yes.", ("oakline-faq#p1-c1",)),))


def auth(secret: str, role: str = "customer", tenant: str = "oakline") -> dict[str, str]:
    now = int(time.time())
    claims = dict(
        sub="test", iss="knowledgecore", aud="knowledgecore-api", tenant=tenant, role=role, iat=now, exp=now + 120
    )
    return {"Authorization": "Bearer " + jwt.encode(claims, secret, algorithm="HS256")}


@pytest.fixture
def secret(monkeypatch: pytest.MonkeyPatch) -> str:
    value = secrets.token_hex(32)
    monkeypatch.setenv("KC_JWT_SECRET", value)
    return value


@pytest.fixture
def client():
    with TestClient(api.app) as http:
        yield http


def test_auth_and_scope_cannot_be_overridden(client, secret, monkeypatch):
    action = Mock()
    monkeypatch.setattr(api, "answer", action)
    assert client.post("/ask", json=QUESTION).status_code == 401
    assert client.post("/ask", headers=auth(secrets.token_hex(32)), json=QUESTION).status_code == 401
    for extra in (
        {"tenant": "lale"},
        {"role": "staff"},
        {"question": " "},
        {"language": "xx"},
        {"question": "a" * 2001},
    ):
        response = client.post("/ask", headers=auth(secret), json=QUESTION | extra)
        assert response.status_code == 422 and response.json()["code"] == "invalid_request"
    action.assert_not_called()


def test_staff_only_ingest(client, secret, monkeypatch):
    ingest = Mock(return_value={"unchanged": 16})
    monkeypatch.setattr(api, "ingest", ingest)
    for role in ("customer", "support_agent"):
        assert client.post("/ingest", headers=auth(secret, role), json={}).status_code == 403
    assert client.post("/ingest", headers=auth(secret, "staff"), json={"path": "/tmp"}).status_code == 422
    assert client.post("/ingest", headers=auth(secret, "staff"), json={}).json() == {"unchanged": 16}
    ingest.assert_called_once_with(api.Principal("oakline", api.Role.STAFF))


def test_json_and_sse(client, secret, monkeypatch):
    monkeypatch.setattr(api, "answer", Mock(return_value=SAMPLE))
    headers = auth(secret)
    response = client.post("/ask", headers=headers, json=QUESTION)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    sse = client.post("/ask", headers=headers | {"Accept": "text/event-stream"}, json=QUESTION)
    assert sse.headers["content-type"].startswith("text/event-stream")
    parts = sse.text.strip().split("\n\n")
    assert [part.splitlines()[0] for part in parts] == ["event: status", "event: claim", "event: done"]
    assert json.loads(parts[-1].split("data: ")[1]) == response.json()


def test_errors_are_redacted_before_and_after_stream_start(client, secret, monkeypatch):
    monkeypatch.setattr(api, "answer", Mock(side_effect=AnswerError("private detail")))
    response = client.post("/ask", headers=auth(secret), json=QUESTION)
    assert response.status_code == 503 and response.json()["retryable"]
    sse = client.post("/ask", headers=auth(secret), json=QUESTION | {"stream": True})
    assert "event: error" in sse.text and "event: done" not in sse.text
    assert "private detail" not in response.text + sse.text


@pytest.mark.db
def test_http_ingest_then_restricted_search(client, secret, monkeypatch, pg_conninfo):
    monkeypatch.setenv("KC_DATABASE_URL", pg_conninfo)
    monkeypatch.setenv("KC_READER_DATABASE_URL", pg_conninfo)
    for added in (16, 0):
        response = client.post("/ingest", headers=auth(secret, "staff"), json={})
        assert response.status_code == 200 and response.json()["added"] == added
        assert response.json()["embedding_required"]
    connect = psycopg.connect

    def restricted(*args, **kwargs):
        conn = connect(*args, **kwargs)
        conn.execute("SET SESSION AUTHORIZATION kc_reader")
        return conn

    monkeypatch.setattr(api, "psycopg", Mock(connect=restricted))
    returns = {"question": "How many days do I have to return something I bought?", "language": "en"}
    response = client.post("/ask", headers=auth(secret), json=returns)
    assert response.status_code == 200 and "30" in response.json()["answer"]
    assert client.post("/ask", headers=auth(secret, tenant="lale"), json=returns).json()["status"] == UNKNOWN

    def passages(role: str, **extra: object) -> dict:
        return client.post("/passages", headers=auth(secret, role), json={"question": "BLIK payment"} | extra).json()

    few = passages("customer", max_characters=2000)
    assert "blik" in next(iter(few["passages"].values())).lower() and few["complete"] is False
    public, staff = (passages(role, max_characters=60_000) for role in ("customer", "staff"))
    assert public["complete"] and staff["complete"]
    assert set(public["passages"]) < set(staff["passages"])
    assert not any("goodwill" in key or "fraud" in key for key in public["passages"])
    assert client.post("/passages", json={"question": "x"}).status_code == 401
    assert passages("customer", tenant="lale")["code"] == "invalid_request"


@pytest.fixture
def quoting(monkeypatch):
    from contextlib import nullcontext

    monkeypatch.setenv("KC_READER_DATABASE_URL", "dbname=sample")
    monkeypatch.setattr(api, "psycopg", Mock(connect=Mock(return_value=nullcontext(Mock()))))
    monkeypatch.setattr(api, "require_reader_login", Mock())
    monkeypatch.setattr(api, "lexical_search", Mock(return_value=["oakline-faq#p1-c1", "oakline-faq#p1-c2"]))
    texts = {"oakline-faq#p1-c1": BLIK, "oakline-faq#p1-c2": "Opening hours\n\nWe open at nine in the morning."}
    monkeypatch.setattr(api, "passages", Mock(return_value=texts))


def test_sources_are_opt_in_and_cited_only(client, secret, quoting):
    headers = auth(secret)
    assert "sources" not in client.post("/ask", headers=headers, json=QUESTION).json()
    response = client.post("/ask", headers=headers, json=QUESTION | {"stream": True, "include_sources": True})
    done = json.loads(response.text.split("event: done\ndata: ")[1])
    assert done["status"] == "answered" and done["sources"] == {"oakline-faq#p1-c1": BLIK}


def test_trace_errors_and_privacy(client, secret, monkeypatch, quoting):
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from knowledgecore import telemetry

    exporter = InMemorySpanExporter()
    provider = telemetry.TracerProvider()
    provider.add_span_processor(telemetry.SimpleSpanProcessor(exporter))
    monkeypatch.setattr(telemetry, "tracer", provider.get_tracer("test"))
    headers = auth(secret)
    first = client.post("/ask", headers=headers, json=QUESTION)
    second = client.post("/ask", headers=headers, json=QUESTION | {"stream": True})
    monkeypatch.setattr(api, "passages", Mock(side_effect=AnswerError("private failure")))
    failure = client.post("/ask", headers=headers, json=QUESTION | {"stream": True})
    assert "event: error" in failure.text
    raw = "".join(telemetry.record(span) for span in exporter.get_finished_spans())
    for private in (QUESTION["question"], headers["Authorization"], "bank transfer", "private failure", secret):
        assert private not in raw
    rows = [json.loads(line) for line in raw.splitlines()]
    roots = [r for r in rows if r["name"] == "ask"]
    assert [r["request_id"] for r in roots] == [r.headers["x-request-id"] for r in (first, second, failure)]
    assert roots[-1]["failed"] and roots[-1]["http_status"] == 200
    assert [r["parent"] for r in rows if r["name"] == "retrieve"] == [root["span_id"] for root in roots]


def test_latency_nearest_rank_excludes_errors():
    from knowledgecore.telemetry import summary

    rows = [dict(name="ask", cache="hit", failed=i > 20, ms=i, api_usd=0.0) for i in range(1, 22)]
    assert list(summary(rows)) == [dict(cache="hit", n=20, p50_ms=10, p95_ms=19, api_usd_per_response=0)]


def test_public_demo_scope(client, secret, monkeypatch):
    action = Mock(return_value=SAMPLE)
    monkeypatch.setattr(api, "answer", action)
    monkeypatch.delenv("KC_LOCAL_DEMO", raising=False)
    for headers in (auth(secret, "staff"), auth(secret, "support_agent"), auth(secret, tenant="lale")):
        assert client.post("/demo/ask", headers=headers, json=QUESTION).status_code == 403
    action.assert_not_called()
    assert client.post("/demo/ask", headers=auth(secret), json=QUESTION).status_code == 200
    monkeypatch.setenv("KC_LOCAL_DEMO", "1")
    assert client.post("/demo/ask", headers=auth(secret), json=QUESTION).status_code == 403
    action.assert_called_once()
