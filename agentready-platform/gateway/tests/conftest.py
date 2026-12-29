"""A fresh schema per test on a database whose name ends in _test, and fake module APIs."""

from __future__ import annotations

import json
import os
import secrets
from collections.abc import Callable, Iterator
from typing import Any
from urllib.parse import urlsplit

import httpx
import jwt
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo

from agentready_gateway.ai import Assistant, KeyBox
from agentready_gateway.app import create_app
from agentready_gateway.config import CommerceFlowInstance, Settings
from agentready_gateway.db import Platform, migrate
from agentready_gateway.mail import Mailer
from agentready_gateway.upstream import CommerceFlow, KnowledgeCore

PASSWORD = "correct horse battery staple"
KC_SECRET = secrets.token_hex(32)


@pytest.fixture
def conninfo() -> Iterator[str]:
    url = os.environ.get("GATEWAY_TEST_DATABASE_URL", "")
    if not url:
        pytest.skip("set GATEWAY_TEST_DATABASE_URL to run database tests")
    if not urlsplit(url).path.rstrip("/").endswith("_test"):
        pytest.fail("GATEWAY_TEST_DATABASE_URL must name a database ending in _test")
    schema = "t_" + secrets.token_hex(6)
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(f'CREATE SCHEMA "{schema}"')
    try:
        info = make_conninfo(url, options=f"-c search_path={schema}")
        with psycopg.connect(info, autocommit=True) as conn:
            migrate(conn)
        yield info
    finally:
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute(f'DROP SCHEMA "{schema}" CASCADE')


@pytest.fixture
def platform(conninfo: str) -> Iterator[Platform]:
    db = Platform(conninfo, max_size=4)
    try:
        yield db
    finally:
        db.close()


class FakeModules:
    """Records every request to CommerceFlow and KnowledgeCore and answers like them."""

    def __init__(self) -> None:
        self.cf_requests: list[httpx.Request] = []
        self.kc_requests: list[httpx.Request] = []
        self.cf_down = False
        self.message: dict[str, Any] = {"ticket_id": 1, "subject": "Where is\nmy parcel?", "body": "Hello?",
                                        "customer_name": "Emma", "customer_email": "emma@mail.pl",
                                        "answered_at": None, "reply_sent": False}
        self.passages = {"oakline-returns-policy#p1-c1": "How long\n\nWithin 30 days."}

    def commerceflow(self, request: httpx.Request) -> httpx.Response:
        self.cf_requests.append(request)
        if self.cf_down:
            raise httpx.ConnectError("down")
        assert request.headers["authorization"] == "Bearer cf-key"
        path = request.url.path
        if path == "/api/reviews":
            return httpx.Response(200, json={"items": [{"review_id": 7, "order_id": 1026, "status": "pending",
                                                        "ai_status": "done", "created_at": None,
                                                        "decided_at": None}], "next_after_id": None})
        if path == "/api/reviews/7/decision":
            return httpx.Response(200, json={"review_id": 7, "status": "approved"})
        if path == "/api/reviews/8/decision":
            return httpx.Response(409, json={"detail": "review 8 is not pending (internal detail)"})
        if path == "/api/stats":
            return httpx.Response(200, json={"decision_count": 1, "comparable_count": 1, "agreed_count": 1,
                                             "agreement_rate": 1.0})
        if path == "/api/tickets" and request.method == "POST":
            return httpx.Response(200, json={"ticket_id": 2, "status": "new"})
        if path == "/api/tickets":
            return httpx.Response(200, json={"items": [{"ticket_id": 1, "status": "triaged",
                                                        "policy_source": "oakline-returns-policy#p1-c3"}],
                                             "next_before_id": None})
        if path == "/api/pulse":
            return httpx.Response(200, json={"stamp": "1", "newest_order": 1026, "reviews": 1, "messages": 1})
        if path == "/api/orders/sync":
            return httpx.Response(200, json={"queued": 1})
        if path == "/api/tickets/waiting":
            return httpx.Response(200, json={"waiting": 1})
        if path == "/api/tickets/1":
            return httpx.Response(200, json=self.message)
        if path == "/api/tickets/1/reply":
            if self.message["answered_at"]:
                return httpx.Response(409, json={"detail": "answered"})
            self.message.update(answered_at="2026-12-25T10:00:00Z", reply_sent=json.loads(request.content)["sent"])
            return httpx.Response(200, json=self.message)
        if path == "/api/orders/1026":
            return httpx.Response(200, json={"order_id": 1026, "checks": []})
        if path == "/api/orders/1026/stop":
            return httpx.Response(200, json={"review_id": 9, "status": "pending"})
        if path == "/api/orders/1001/stop":
            return httpx.Response(409, json={"detail": "closed"})
        if path == "/api/orders":
            return httpx.Response(200, json={"items": [], "next_before_id": None})
        return httpx.Response(404, json={"detail": "not found"})

    def knowledgecore(self, request: httpx.Request) -> httpx.Response:
        self.kc_requests.append(request)
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        body = json.loads(request.content)
        if request.url.path == "/passages":
            return httpx.Response(200, json={"passages": self.passages, "complete": True})
        assert body["include_sources"] is True
        return httpx.Response(200, json={
            "status": "answered", "language": body["language"], "answer": "Within 30 days.",
            "claims": [{"text": "Within 30 days.", "chunk_ids": ["oakline-returns-policy#p1-c1"]}],
            "sources": {"oakline-returns-policy#p1-c1": "How long\n\nWithin 30 days."},
        })

    def kc_claims(self, index: int = -1) -> dict[str, Any]:
        token = self.kc_requests[index].headers["authorization"].removeprefix("Bearer ")
        return jwt.decode(token, KC_SECRET, algorithms=["HS256"], audience="knowledgecore-api")


@pytest.fixture
def modules() -> FakeModules:
    return FakeModules()


@pytest.fixture
def make_client(platform: Platform, modules: FakeModules) -> Iterator[Callable[..., TestClient]]:
    clients: list[TestClient] = []

    def make(scanner: Any = None, provider: Any = None, monthly_calls: int = 100, connect: Any = None,
             mailer: Any = None, signup: bool = False, stripe: Any = None) -> TestClient:
        settings = Settings(database_url="unused", knowledgecore_url="http://kc", knowledgecore_jwt_secret=KC_SECRET,
                            commerceflow={"default": CommerceFlowInstance("http://cf", "cf-key")},
                            mailer=mailer or Mailer(public_url="https://app.example"), signup=signup,
                            sales_email="hello@app.example")
        cf = CommerceFlow(settings.commerceflow["default"], transport=httpx.MockTransport(modules.commerceflow))
        kc = KnowledgeCore("http://kc", KC_SECRET, transport=httpx.MockTransport(modules.knowledgecore))
        app = create_app(settings, platform, commerceflow={"default": cf}, knowledgecore=kc, scanner=scanner,
                         assistant=Assistant(platform, provider, monthly_calls=monthly_calls,
                                             box=KeyBox("x" * 32), connect=connect), stripe=stripe)
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.__exit__(None, None, None)


@pytest.fixture
def world(platform: Platform) -> dict[str, int]:
    """Two organizations. Oakline (agency A) has orders and knowledge; Bergwerk (A) knowledge only;
    Lale belongs to another organization entirely."""
    agency = platform.create_organization("Agency A")
    other = platform.create_organization("Agency B")
    ids = {
        "agency": agency,
        "other": other,
        "oakline": platform.create_store(agency, "Oakline Home", "PLN", knowledge_tenant="oakline",
                                         commerceflow_instance="default"),
        "bergwerk": platform.create_store(agency, "Bergwerk Outdoor", "EUR", knowledge_tenant="bergwerk"),
        "lale": platform.create_store(other, "Lale Bebek", "TRY", knowledge_tenant="lale"),
    }
    for email, org, role in (("owner@a.example", agency, "owner"), ("operator@a.example", agency, "operator"),
                             ("support@a.example", agency, "support_agent"), ("owner@b.example", other, "owner")):
        user_id = platform.create_user(email, email.split("@")[0], PASSWORD)
        platform.add_membership(user_id, org, role)
        ids[email] = user_id
    return ids


def sign_in(client: TestClient, email: str) -> dict[str, str]:
    response = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def choose_password(client: TestClient, token: str, password: str) -> dict[str, str]:
    """Uses a one-time link like the person it was made for, then signs in."""
    done = client.post("/auth/link/password", json={"token": token, "password": password})
    assert done.status_code == 200, done.text
    response = client.post("/auth/login", json={"email": done.json()["email"], "password": password})
    return {"Authorization": f"Bearer {response.json()['token']}"}
