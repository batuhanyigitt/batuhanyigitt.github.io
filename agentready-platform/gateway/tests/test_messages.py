"""One order to look at and stop, and answers to customers."""

import json
import smtplib

import pytest
from conftest import sign_in

from agentready_gateway import mail, messages
from agentready_gateway.mail import Mailer

pytestmark = pytest.mark.db
MAILER = Mailer(host="mail", port=25, sender="hello@app.example", public_url="https://app.example")
STOP = {"reason": "The street does not exist."}


class Smtp:
    """A mail server that keeps what it gets."""

    got: list = []
    fails = False

    def __init__(self, *_args, **_kwargs):
        if Smtp.fails:
            raise smtplib.SMTPServerDisconnected()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def starttls(self, context):
        pass

    def send_message(self, message):
        Smtp.got.append(message)


@pytest.fixture
def smtp(monkeypatch):
    Smtp.got, Smtp.fails = [], False
    monkeypatch.setattr(mail.smtplib, "SMTP", Smtp)
    return Smtp


def test_an_order_can_be_looked_at_and_stopped(make_client, world, modules):
    client, oakline = make_client(), world["oakline"]
    support, operator = sign_in(client, "support@a.example"), sign_in(client, "operator@a.example")
    assert client.get(f"/stores/{oakline}/orders/1026", headers=support).status_code == 403
    assert client.get(f"/stores/{oakline}/orders/1026", headers=operator).json()["order_id"] == 1026
    assert client.get(f"/stores/{oakline}/orders/5", headers=operator).status_code == 404
    assert client.post(f"/stores/{oakline}/orders/1026/stop", headers=support, json=STOP).status_code == 403
    stop = f"/stores/{oakline}/orders/1026/stop"
    assert client.post(stop, headers=operator, json={"reason": " no "}).status_code == 422
    assert client.post(stop, headers=operator, json=STOP).json()["review_id"] == 9
    closed = client.post(f"/stores/{oakline}/orders/1001/stop", headers=operator, json=STOP)
    assert closed.status_code == 409 and closed.json()["code"] == "order_closed"
    actions = client.get(f"/stores/{oakline}/activity", headers=operator).json()["items"]
    assert [row["action"] for row in actions] == ["order.stopped"]


def test_an_open_page_follows_the_shop(make_client, world, modules):
    client, oakline = make_client(), world["oakline"]
    support, operator = sign_in(client, "support@a.example"), sign_in(client, "operator@a.example")
    assert client.get(f"/stores/{oakline}/pulse", headers=operator).json() == {
        "stamp": "1", "newest_order": 1026, "reviews": 1, "messages": 1}
    assert client.get(f"/stores/{oakline}/pulse", headers=support).json() == {
        "stamp": "1", "newest_order": None, "reviews": 0, "messages": 1}
    assert client.post(f"/stores/{oakline}/orders/sync", headers=operator).json() == {"queued": 1}
    assert client.post(f"/stores/{oakline}/orders/sync", headers=support).status_code == 403


def test_another_shops_messages_and_orders_stay_closed(make_client, world, modules):
    client = make_client()
    headers = sign_in(client, "owner@b.example")
    for path in ("orders/1026", "tickets/1", "tickets/waiting", "pulse"):
        assert client.get(f"/stores/{world['oakline']}/{path}", headers=headers).status_code == 404
    for path, body in (("orders/1026/stop", STOP), ("tickets/1/reply", {"text": "Hello."}), ("tickets/examples", {}), ("orders/sync", {})):
        assert client.post(f"/stores/{world['oakline']}/{path}", headers=headers, json=body).status_code == 404
    assert modules.cf_requests == []


def test_an_answer_goes_out_by_email_and_only_once(make_client, world, modules, smtp):
    client = make_client(mailer=MAILER)
    support, url = sign_in(client, "support@a.example"), f"/stores/{world['oakline']}/tickets/1"
    assert client.get(url, headers=support).json()["email_on"] is True

    Smtp.fails = True
    failed = client.post(f"{url}/reply", headers=support, json={"text": "It left today."})
    assert failed.status_code == 502 and modules.message["answered_at"] is None  # nothing is saved as answered

    Smtp.fails = False
    assert client.post(f"{url}/reply", headers=support, json={"text": "It left today."}).json()["reply_sent"] is True
    sent = smtp.got[0]
    assert (sent["To"], sent["Reply-To"]) == ("emma@mail.pl", "support@a.example")
    assert sent["Subject"] == "Re: Where is my parcel?"
    assert "Oakline" in sent["From"] and sent.get_content() == "It left today.\n"
    reply = modules.cf_requests[-1]
    assert reply.headers["x-reviewer"] == "support@a.example" and json.loads(reply.content)["sent"] is True

    assert client.post(f"{url}/reply", headers=support, json={"text": "Again."}).status_code == 409
    assert len(smtp.got) == 1


@pytest.mark.parametrize("to", ["", "emma@example.com", "emma@shop.example", "a@b.pl, c@d.pl", "x"])
def test_an_answer_without_a_mailbox_is_saved_and_says_so(make_client, world, modules, smtp, to):
    modules.message["customer_email"] = to
    client = make_client(mailer=MAILER)
    support = sign_in(client, "support@a.example")
    saved = client.post(f"/stores/{world['oakline']}/tickets/1/reply", headers=support, json={"text": "It left today."})
    assert saved.json()["reply_sent"] is False and smtp.got == []


def test_example_messages_are_for_the_demo_account(make_client, world, modules):
    client = make_client()
    headers = sign_in(client, "owner@a.example")
    refused = client.post(f"/stores/{world['oakline']}/tickets/examples", headers=headers)
    assert refused.status_code == 403 and messages.for_demo("owner@demo.example")
