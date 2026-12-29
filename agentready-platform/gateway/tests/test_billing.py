"""Plans: what they limit, how Stripe turns them on, and what happens when they end."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs

import httpx
import pytest
from conftest import sign_in

from agentready_gateway import plans
from agentready_gateway.billing import Stripe, signed

SECRET = "whsec_test"
NOW = datetime(2027, 1, 10, tzinfo=UTC)
DAY = timedelta(days=1)


class FakeStripe:
    """Answers like the four Stripe endpoints and remembers what it was asked."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, str]]] = []
        self.subscription = {"id": "sub_1", "customer": "cus_1", "status": "active", "metadata": {},
                             "items": {"data": [{"price": {"id": "price_g"}, "current_period_start": int(time.time()),
                                                 "current_period_end": int(time.time()) + 30 * 86400}]}}
        self.down = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        fields = {key: value[0] for key, value in parse_qs(request.content.decode()).items()}
        path = request.url.path.removeprefix("/v1/")
        self.calls.append((request.method, path, fields))
        if self.down:
            return httpx.Response(500, json={"error": {"code": "x", "message": "secret detail"}})
        if path.startswith("prices/"):
            amount = {"price_s": 1900, "price_g": 3900}[path.removeprefix("prices/")]
            return httpx.Response(200, json={"unit_amount": amount, "currency": "eur",
                                             "recurring": {"interval": "month"}, "tax_behavior": "exclusive"})
        if path == "subscriptions/sub_1":
            return httpx.Response(200, json=self.subscription)
        return httpx.Response(200, json={"url": f"https://stripe.example/{path}"})


@pytest.fixture
def fake():
    return FakeStripe()


@pytest.fixture
def stripe(fake):
    return Stripe("sk_test", SECRET, {"starter": "price_s", "growth": "price_g"}, transport=httpx.MockTransport(fake))


def tell(client, kind, item, secret=SECRET, age=0):
    payload = json.dumps({"type": kind, "data": {"object": item}}).encode()
    stamp = str(int(time.time()) - age)
    mark = hmac.new(secret.encode(), stamp.encode() + b"." + payload, hashlib.sha256).hexdigest()
    return client.post("/webhooks/stripe", content=payload,
                       headers={"Stripe-Signature": f"t={stamp},v1={'0' * 64},v1={mark},v0=x"})


def test_a_plan_ends_on_time_and_a_failed_card_gets_a_week():
    trial = {"plan": "trial", "plan_until": NOW}
    assert plans.state(trial, NOW - DAY) == "trial" and plans.state(trial, NOW) == "ended"
    by_hand = {"plan": "starter", "plan_until": NOW}
    assert plans.state(by_hand, NOW - DAY) == "active" and plans.state(by_hand, NOW) == "ended"
    renewing = {**by_hand, "stripe_status": "active"}
    assert plans.state(renewing, NOW + DAY) == "active"  # the message about the next month can be late
    late = {**by_hand, "stripe_status": "past_due"}
    assert plans.state(late, NOW + 6 * DAY) == "late" and plans.state(late, NOW + 7 * DAY) == "ended"
    assert plans.state({**by_hand, "stripe_status": "canceled"}, NOW + DAY) == "ended"
    assert plans.state({"plan": None, "plan_until": None}) == "none"


def test_a_signature_is_exact_and_fresh():
    body, stamp = b'{"a":1}', "1700000000"
    mark = hmac.new(b"s", stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    assert signed(body, f"t={stamp},v1={mark}", "s", now=1700000100)
    for header, now in ((f"t={stamp},v1={mark}", 1700000301), (f"t={stamp},v1={mark}", 1699999699),
                        (f"t={stamp},v1={mark[:-1]}0x", 1700000000), (f"v1={mark}", 1700000000), ("", 1700000000),
                        (f"t=x,v1={mark}", 1700000000), (f"t={stamp},v0={mark}", 1700000000)):
        assert not signed(body, header, "s", now=now)
    assert not signed(body + b" ", f"t={stamp},v1={mark}", "s", now=1700000000)
    assert not signed(body, f"t={stamp},v1={mark}", "", now=1700000000)


@pytest.mark.db
def test_paying_with_a_card_from_trial_to_cancellation(make_client, platform, world, stripe, fake):
    client, org = make_client(stripe=stripe), world["agency"]
    platform.set_plan(org, "trial", datetime.now(UTC) + 3 * DAY)
    boss, page = sign_in(client, "owner@a.example"), f"/organizations/{org}/plan"
    shown = client.get(page, headers=boss).json()
    assert shown["state"] == "trial" and shown["cards"] and not shown["subscribed"]
    assert [(c["plan"], (c["price"] or {}).get("amount")) for c in shown["choices"]] == [
        ("starter", 1900), ("growth", 3900), ("agency", None)]
    small = client.post(page + "/checkout", headers=boss, json={"plan": "starter"})
    assert small.json()["code"] == "plan_too_small"  # two shops already
    assert client.post(page + "/portal", headers=boss).json()["code"] == "no_subscription"
    url = client.post(page + "/checkout", headers=boss, json={"plan": "growth"}).json()["url"]
    assert url == "https://stripe.example/checkout/sessions"
    fields = fake.calls[-1][2]
    assert fields["line_items[0][price]"] == "price_g" and fields["customer_email"] == "owner@a.example"
    assert fields["success_url"].startswith("https://app.example/plan") and fields["client_reference_id"] == str(org)

    done = {"client_reference_id": str(org), "subscription": "sub_1"}
    assert tell(client, "checkout.session.completed", done).json() == {"status": "applied"}
    assert client.get(page, headers=boss).json()["state"] == "active"
    assert client.post(page + "/checkout", headers=boss, json={"plan": "growth"}).json()["code"] == "has_subscription"
    assert client.post(page + "/portal", headers=boss).json()["url"].endswith("billing_portal/sessions")

    fake.subscription["metadata"] = {"organization": str(org)}
    fake.subscription["status"] = "past_due"
    tell(client, "customer.subscription.updated", {"id": "sub_1"})
    assert client.get(page, headers=boss).json()["state"] == "late"
    fake.subscription |= {"status": "canceled", "ended_at": int(time.time()) - 5}
    tell(client, "customer.subscription.deleted", {"id": "sub_1"})
    ended = client.get(page, headers=boss).json()
    assert ended["state"] == "ended" and ended["plan"] == "growth"
    assert client.post(page + "/checkout", headers=boss, json={"plan": "growth"}).status_code == 200
    assert fake.calls[-1][2]["customer"] == "cus_1"


@pytest.mark.db
def test_only_stripe_can_say_that_somebody_paid(make_client, platform, world, stripe, fake):
    client = make_client(stripe=stripe)
    done = {"client_reference_id": str(world["agency"]), "subscription": "sub_1"}
    assert tell(client, "checkout.session.completed", done, secret="other").status_code == 400
    assert tell(client, "checkout.session.completed", done, age=600).status_code == 400
    assert client.post("/webhooks/stripe", content=b"{}").status_code == 400
    assert platform.organization(world["agency"])["plan"] is None and not fake.calls
    assert tell(client, "invoice.paid", {"id": "in_1"}).json() == {"status": "ignored"}
    stranger = tell(client, "checkout.session.completed", {**done, "client_reference_id": "x"})
    assert stranger.json()["status"] == "ignored"
    fake.subscription["items"]["data"][0]["price"]["id"] = "price_of_something_else"
    assert tell(client, "checkout.session.completed", done).json()["status"] == "ignored"
    assert platform.organization(world["agency"])["plan"] is None
    fake.down = True
    failed = tell(client, "checkout.session.completed", done)
    assert failed.status_code == 502 and "secret detail" not in failed.text  # Stripe sends it again


@pytest.mark.db
def test_after_the_end_people_read_and_delete_but_add_nothing(make_client, platform, world):
    client, org, shop = make_client(), world["agency"], f"/stores/{world['oakline']}"
    boss = sign_in(client, "owner@a.example")
    platform.set_plan(org, "trial", datetime.now(UTC) - DAY)
    assert client.get("/me", headers=boss).json()["organizations"][0]["plan"]["state"] == "ended"
    assert client.get(shop + "/overview", headers=boss).status_code == 200
    assert client.delete(shop + "/insights/v1/orders", headers=boss).status_code == 200
    refused = [client.put(shop + "/goal", headers=boss, json={"goal": 1}),
               client.post(f"/organizations/{org}/stores", headers=boss, json={"name": "New", "kind": "test"}),
               client.post(f"/organizations/{org}/example", headers=boss, json={"language": "en"}),
               client.post(f"/organizations/{org}/people", headers=boss,
                           json={"name": "E", "email": "e@a.example", "role": "operator"})]
    assert [response.status_code for response in refused] == [402] * 4
    key = platform.create_connector_key(world["oakline"], world["owner@a.example"])
    sent = client.put(shop + "/insights/v1/orders", headers={"X-AgentReady-Catalog": key},
                      json={"currency": "PLN", "orders": [], "removed": ["1"]})
    assert sent.status_code == 402
    # The other organization has no plan and no limits.
    assert client.get("/me", headers=sign_in(client, "owner@b.example")).json()["organizations"][0]["plan"] == {
        "name": None, "state": "none", "until": None, "shops": None}


@pytest.mark.db
def test_a_plan_has_room_for_so_many_shops_and_people(make_client, platform, world):
    client, org = make_client(), world["other"]
    boss = sign_in(client, "owner@b.example")
    platform.set_plan(org, "trial", datetime.now(UTC) + DAY)  # like a new account: one shop, the next one is paid
    assert client.get("/me", headers=boss).json()["organizations"][0]["plan"]["shops"] == 1
    assert client.post(f"/organizations/{org}/stores", headers=boss, json={"name": "Two", "kind": "woocommerce"}
                       ).json()["code"] == "plan_shops"
    platform.set_plan(org, "starter", datetime.now(UTC) + DAY)
    stores, people = f"/organizations/{org}/stores", f"/organizations/{org}/people"
    assert client.post(stores, headers=boss, json={"name": "Two", "kind": "woocommerce"}).json()["code"] == "plan_shops"
    assert client.post(stores, headers=boss, json={"name": "Try", "kind": "test"}).status_code == 201
    codes = [client.post(people, headers=boss, json={"name": "P", "email": f"p{n}@b.example", "role": "operator"})
             .json().get("code") for n in range(3)]
    assert codes == [None, None, "plan_people"]


@pytest.mark.db
def test_the_plan_is_for_owners_only_and_works_without_cards(make_client, platform, world):
    client, page = make_client(), f"/organizations/{world['agency']}/plan"
    assert client.get(page, headers=sign_in(client, "operator@a.example")).status_code == 403
    assert client.get(page, headers=sign_in(client, "owner@b.example")).status_code == 404
    boss = sign_in(client, "owner@a.example")
    shown = client.get(page, headers=boss).json()
    assert shown["state"] == "none" and not shown["cards"] and shown["contact"] == "hello@app.example"
    assert client.post(page + "/checkout", headers=boss, json={"plan": "growth"}).json()["code"] == "no_cards"


@pytest.mark.db
def test_a_customer_with_a_plan_never_uses_the_key_of_the_platform(make_client, platform, world):
    client = make_client(provider=type("P", (), {"name": "openai", "model": "m"})())
    boss, path = sign_in(client, "owner@a.example"), f"/stores/{world['oakline']}/ai"
    assert client.get(path, headers=boss).json()["on"]
    platform.set_plan(world["agency"], "growth", datetime.now(UTC) + DAY)
    assert not client.get(path, headers=boss).json()["on"]
