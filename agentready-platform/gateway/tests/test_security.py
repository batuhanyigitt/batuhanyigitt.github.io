"""What an attacker tries first. Each test is a finding of the security test of 24 December 2026."""
from __future__ import annotations

import pytest
from conftest import PASSWORD, choose_password, sign_in

from agentready_gateway import passwords
from agentready_gateway.common import Throttle

pytestmark = pytest.mark.db


def attempt(client, email, password="wrong password 1", place="203.0.113.1"):
    return client.post("/auth/login", json={"email": email, "password": password},
                       headers={"X-Client-Address": place}).status_code


def test_one_password_on_many_accounts_is_stopped(make_client, world):
    client = make_client()
    codes = [attempt(client, f"person{number}@x.example") for number in range(35)]
    assert codes == [401] * 30 + [429] * 5
    assert attempt(client, "owner@a.example", PASSWORD, "203.0.113.2") == 200


def test_a_stranger_does_not_lock_the_owner_out(make_client, world):
    client = make_client()
    assert [attempt(client, "owner@a.example") for _ in range(6)] == [401] * 5 + [429]
    assert attempt(client, "owner@a.example", PASSWORD, "198.51.100.7") == 200
    codes = [attempt(client, "owner@a.example", place=f"192.0.2.{number}") for number in range(52)]
    assert codes[-1] == 429  # but many places together are stopped too


def test_a_flood_of_sign_ins_is_turned_away(make_client, world, monkeypatch):
    monkeypatch.setattr(passwords, "WAIT_S", 0.01)
    client = make_client()
    for _ in range(4):
        passwords._SLOTS.acquire()
    try:
        assert attempt(client, "owner@a.example", PASSWORD) == 503
    finally:
        for _ in range(4):
            passwords._SLOTS.release()
    assert attempt(client, "owner@a.example", PASSWORD) == 200


def test_a_company_cannot_prepare_an_account_for_another_one(make_client, world):
    """B opens an account for A's future colleague and knows its password. A then adds the same address."""
    client = make_client()
    stranger, boss = sign_in(client, "owner@b.example"), sign_in(client, "owner@a.example")
    person = {"name": "Ola", "email": "ola@a.example", "role": "operator"}
    known = client.post(f"/organizations/{world['other']}/people", headers=stranger, json=person).json()["token"]
    team = f"/organizations/{world['agency']}/people"
    assert client.post(team, headers=boss, json=person).json()["code"] == "other_company"
    session = choose_password(client, known, "ola has a good password")
    names = [org["name"] for org in client.get("/me", headers=session).json()["organizations"]]
    assert names == ["Agency B"]


def test_strange_and_huge_requests_are_refused(make_client, world):
    client = make_client()
    assert client.post("/auth/login", json={"email": "a\x00@x.pl", "password": "x"}).status_code == 422
    boss, rules = sign_in(client, "owner@a.example"), f"/stores/{world['oakline']}/rules"
    assert client.put(rules, headers=boss, json={"body": "a\x00"}).status_code == 422
    assert client.put(rules, headers=boss, json={"body": "a" * 6_100_000}).status_code == 413
    chunks = (b"a" * 1_000_000 for _ in range(8))  # no Content-Length
    assert client.put(rules, headers=boss, content=chunks).status_code == 413
    typed = {**boss, "Content-Type": "application/json"}
    assert client.put(rules, headers=typed, content=iter([b'{"body":', b'"ok"}'])).status_code == 200
    assert client.get("/openapi.json").status_code == client.get("/docs").status_code == 404


def test_keys_of_strangers_do_not_fill_the_memory(monkeypatch):
    monkeypatch.setattr(Throttle, "MAX_KEYS", 100)
    limit = Throttle(limit=2)
    for number in range(1000):
        limit.fail(str(number))
        limit.blocked(f"other {number}")
    assert len(limit.failures) <= 101
