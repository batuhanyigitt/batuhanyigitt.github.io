"""The page inside WordPress: totals for the plugin, and a button that opens the panel."""

from __future__ import annotations

import psycopg
import pytest
from conftest import PASSWORD, sign_in

pytestmark = pytest.mark.db


@pytest.fixture
def owner(make_client, world):
    client = make_client()
    client.headers.update(sign_in(client, "owner@a.example"))
    return client


@pytest.fixture
def plugin(owner, world, make_client):
    """The plugin of one shop: it has the key of the store and no session."""
    key = owner.post(f"/stores/{world['oakline']}/connector/key").json()["key"]
    client = make_client()
    client.headers.update({"X-AgentReady-Catalog": key})
    return client


def link(plugin, store: int, wp_user: int = 1, name: str = "anna") -> str:
    made = plugin.post(f"/stores/{store}/insights/v1/open", json={"wp_user": wp_user, "wp_name": name})
    assert made.status_code == 201
    address, _, token = made.json()["url"].partition("#")
    assert address == "https://app.example/open"
    return token


def test_the_summary_has_totals_and_nothing_else(plugin, owner, world):
    store = world["oakline"]
    order = {"order_id": "1", "occurred_at": "2099-01-01T10:00:00Z", "status": "completed", "shipping": 0,
             "charged": 1230,
             "lines": [{"line_id": "1", "sku": "TEA", "label": "Tea of Anna", "qty": 1, "net_sales": 1000}]}
    sent = plugin.put(f"/stores/{store}/insights/v1/orders", json={"currency": "PLN", "orders": [order]})
    assert sent.status_code == 200
    answer = plugin.get(f"/stores/{store}/insights/v1/summary")
    assert set(answer.json()) == {"month", "orders", "sales", "profit", "goal", "waiting", "steps", "more_a_month",
                                  "next_payment"}
    assert answer.json()["waiting"] == {"reviews": 1, "messages": 1} and "Tea" not in answer.text
    assert owner.get(f"/stores/{store}/insights/v1/summary").status_code == 403  # a person has the panel
    assert plugin.get(f"/stores/{world['lale']}/insights/v1/summary").status_code == 401


def test_the_first_time_needs_a_password_and_the_next_time_does_not(plugin, owner, world, make_client):
    store, visitor = world["oakline"], make_client()
    token = link(plugin, store)
    asked = visitor.post("/auth/open", json={"token": token}).json()
    assert asked == {"known": False, "store_id": store, "store": "Oakline Home", "wp_name": "anna"}
    assert visitor.post(f"/stores/{store}/openers", json={"token": token}).status_code == 401
    assert owner.post(f"/stores/{store}/openers", json={"token": token}).status_code == 201
    assert visitor.post("/auth/open", json={"token": token}).json()["code"] == "link_gone"  # it worked once

    again = link(plugin, store)
    opened = visitor.post("/auth/open", json={"token": again}).json()
    assert opened["known"] and opened["store_id"] == store
    me = visitor.get("/me", headers={"Authorization": f"Bearer {opened['token']}"}).json()
    assert me["user"]["email"] == "owner@a.example"
    assert visitor.post("/auth/open", json={"token": again}).status_code == 410
    # Another WordPress user is another person.
    assert visitor.post("/auth/open", json={"token": link(plugin, store, 2, "piotr")}).json()["known"] is False


def test_a_link_is_old_after_a_minute_and_only_the_newest_works(plugin, world, make_client, conninfo):
    store, visitor = world["oakline"], make_client()
    first, second = link(plugin, store), link(plugin, store)
    assert visitor.post("/auth/open", json={"token": first}).status_code == 410
    with psycopg.connect(conninfo, autocommit=True) as conn:
        conn.execute("UPDATE panel_links SET expires_at = now() - interval '1 second'")
    assert visitor.post("/auth/open", json={"token": second}).status_code == 410


def test_who_may_open_can_be_seen_and_taken_back(plugin, owner, world, make_client):
    store, visitor = world["oakline"], make_client()

    def remember(client, wp_user: int) -> None:
        assert client.post(f"/stores/{store}/openers", json={"token": link(plugin, store, wp_user)}).status_code == 201

    def known(wp_user: int) -> bool:
        return visitor.post("/auth/open", json={"token": link(plugin, store, wp_user)}).json()["known"]

    remember(owner, 1)
    operator = make_client()
    operator.headers.update(sign_in(operator, "operator@a.example"))
    remember(operator, 2)
    listed = owner.get(f"/stores/{store}/openers").json()["items"]
    assert [(row["wp_user"], row["email"]) for row in listed] == [(1, "owner@a.example"), (2, "operator@a.example")]
    assert operator.get(f"/stores/{store}/openers").status_code == 403
    assert owner.delete(f"/stores/{store}/openers/2").status_code == 200 and not known(2) and known(1)
    # A new password closes this way in too, and so does a new key.
    remember(operator, 2)
    assert known(2)
    done = operator.post("/account/password", json={"current": PASSWORD, "new": "another long passphrase 7"})
    assert done.status_code == 200 and not known(2)
    plugin.headers["X-AgentReady-Catalog"] = owner.post(f"/stores/{store}/connector/key").json()["key"]
    assert not known(1) and owner.get(f"/stores/{store}/openers").json()["items"] == []


def test_a_link_of_one_shop_opens_no_other(plugin, owner, world, make_client):
    token = link(plugin, world["oakline"])
    assert owner.post(f"/stores/{world['bergwerk']}/openers", json={"token": token}).status_code == 410
    stranger = make_client()
    stranger.headers.update(sign_in(stranger, "owner@b.example"))
    assert stranger.post(f"/stores/{world['oakline']}/openers", json={"token": token}).status_code == 404
    assert owner.post(f"/stores/{world['oakline']}/insights/v1/open", json={"wp_user": 1}).status_code == 403


def test_guessing_links_is_stopped(world, make_client):
    visitor = make_client()
    codes = [visitor.post("/auth/open", json={"token": f"{number:030d}"}).status_code for number in range(32)]
    assert codes[0] == 410 and codes[-1] == 429
