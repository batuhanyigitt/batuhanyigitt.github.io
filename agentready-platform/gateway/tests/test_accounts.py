"""One-time links: invitation, forgotten password and new accounts, and the e-mails that carry them."""

from __future__ import annotations

import re
import socketserver
import threading
from email import message_from_string, policy

import pytest
from conftest import PASSWORD, choose_password, sign_in

from agentready_gateway.common import SharedThrottle
from agentready_gateway.mail import TEXTS, Mailer, plain_name

pytestmark = pytest.mark.db
GOOD = "a very good password 1"


class Outbox(Mailer):
    """Keeps the messages instead of sending them."""

    def __init__(self) -> None:
        super().__init__(host="mail", sender="hello@app.example", public_url="https://app.example")
        object.__setattr__(self, "sent", [])

    def send(self, kind, to, name, *, language="en", token="", organization=""):
        self.sent.append({"kind": kind, "to": to, "name": name, "language": language, "token": token})
        return True


def test_a_forgotten_password_needs_the_mailbox(make_client, world):
    box = Outbox()
    client = make_client(mailer=box)
    session = sign_in(client, "owner@a.example")
    known = client.post("/auth/forgot", json={"email": " Owner@A.example ", "language": "pl"})
    unknown = client.post("/auth/forgot", json={"email": "nobody@a.example"})
    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json()) == (202, {"status": "sent"})
    assert [(m["kind"], m["to"], m["language"]) for m in box.sent] == [("reset", "owner@a.example", "pl")]
    token = box.sent[0]["token"]
    seen = client.post("/auth/link", json={"token": token}).json()
    assert seen == {"kind": "reset", "email": "owner@a.example", "name": "owner", "organization": None}
    assert client.post("/auth/link/password", json={"token": token, "password": "short"}).status_code == 422
    choose_password(client, token, GOOD)
    assert client.get("/me", headers=session).status_code == 401  # other sessions are over
    assert client.post("/auth/login", json={"email": "owner@a.example", "password": PASSWORD}).status_code == 401
    for path, more in (("/auth/link", {}), ("/auth/link/password", {"password": GOOD + "2"})):
        assert client.post(path, json={"token": token, **more}).json()["code"] == "link_gone"


def test_links_expire_and_a_new_one_replaces_the_old(make_client, platform, world):
    client, person = make_client(), world["support@a.example"]
    first = platform.create_link("reset", person, hours=1)
    second = platform.create_link("reset", person, hours=1)
    assert client.post("/auth/link", json={"token": first}).status_code == 410
    with platform.pool.connection() as conn:
        assert second not in str(conn.execute("SELECT * FROM account_links").fetchall())  # only its hash is saved
        conn.execute("UPDATE account_links SET expires_at = now() - interval '1 second'")
    assert client.post("/auth/link/password", json={"token": second, "password": GOOD}).status_code == 410
    late = platform.create_link("reset", person, hours=1)
    with platform.pool.connection() as conn:
        conn.execute("UPDATE users SET disabled_at = now() WHERE id = %s", (person,))
    assert client.post("/auth/link/password", json={"token": late, "password": GOOD}).status_code == 410


def test_sign_up_creates_a_shop_with_a_trial_only_after_the_e_mail(make_client, platform, world):
    box = Outbox()
    client = make_client(mailer=box, signup=True)
    assert client.get("/auth/options").json() == {"mail": True, "signup": True}
    form = {"email": "Anna@Sklep.pl", "name": " Anna  Nowak ", "shop": "Sklep Anny", "language": "pl"}
    assert client.post("/auth/signup", json=form).status_code == 202
    assert platform.user_by_email("anna@sklep.pl") is None and len(platform.organizations()) == 2
    session = choose_password(client, box.sent[0]["token"], GOOD)
    org = client.get("/me", headers=session).json()["organizations"][0]
    assert (org["name"], org["role"], org["plan"]["name"], org["plan"]["state"]) == (
        "Sklep Anny", "owner", "trial", "trial")
    assert [(store["name"], store["currency"]) for store in org["stores"]] == [("Sklep Anny", "PLN")]
    # A second sign-up says the same on the page and tells the truth only in the mailbox.
    again = client.post("/auth/signup", json=form)
    assert again.status_code == 202 and box.sent[-1]["kind"] == "known" and not box.sent[-1]["token"]


def test_two_sign_ups_with_one_address_make_one_account(make_client, platform):
    box = Outbox()
    client = make_client(mailer=box, signup=True)
    form = {"email": "a@sklep.pl", "name": "A", "shop": "Sklep"}
    client.post("/auth/signup", json=form)
    client.post("/auth/signup", json=form)
    choose_password(client, box.sent[0]["token"], GOOD)
    late = client.post("/auth/link/password", json={"token": box.sent[1]["token"], "password": GOOD + "2"})
    assert late.status_code == 410 and len(platform.organizations()) == 1


def test_without_a_mail_server_nothing_is_promised(make_client, world):
    client = make_client(signup=True)
    assert client.get("/auth/options").json() == {"mail": False, "signup": False}
    assert client.post("/auth/forgot", json={"email": "owner@a.example"}).json()["code"] == "no_mail"
    closed = client.post("/auth/signup", json={"email": "a@b.pl", "name": "A", "shop": "S"})
    assert closed.json()["code"] == "signup_closed"


def test_nobody_can_flood_a_mailbox(make_client, world):
    box = Outbox()
    client = make_client(mailer=box)
    codes = [client.post("/auth/forgot", json={"email": "owner@a.example"}, headers={"X-Client-Address": f"10.0.0.{n}"})
             .status_code for n in range(5)]
    assert codes == [202, 202, 202, 429, 429] and len(box.sent) == 3
    places = [client.post("/auth/forgot", json={"email": f"p{n}@a.example"}, headers={"X-Client-Address": "10.9.9.9"})
              .status_code for n in range(22)]
    assert places.count(429) == 2


def test_limits_hold_for_every_gateway_process(make_client, world):
    first, second = make_client(), make_client()
    for client in (first, second, first, second, first):
        client.post("/auth/login", json={"email": "owner@a.example", "password": "wrong"})
    refused = second.post("/auth/login", json={"email": "owner@a.example", "password": PASSWORD})
    assert refused.status_code == 429


def test_the_shared_limit_has_no_gap_for_requests_at_the_same_moment(platform):
    limit, taken = SharedThrottle(lambda: platform, "t", 3, 60), []
    threads = [threading.Thread(target=lambda: taken.append(limit.acquire("k"))) for _ in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert taken.count(True) == 3
    limit.reset("k")
    assert limit.acquire("k") and not limit.blocked("k") and not limit.blocked("other")


def test_an_invitation_goes_out_by_e_mail_too(make_client, world):
    box = Outbox()
    client = make_client(mailer=box)
    boss = sign_in(client, "owner@a.example")
    made = client.post(f"/organizations/{world['agency']}/people", headers=boss,
                       json={"name": "Ewa", "email": "ewa@a.example", "role": "operator", "language": "pl"}).json()
    assert made["mailed"] and box.sent == [{"kind": "invite", "to": "ewa@a.example", "name": "Ewa", "language": "pl",
                                            "token": made["token"]}]
    seen = client.post("/auth/link", json={"token": made["token"]}).json()
    assert (seen["kind"], seen["organization"]) == ("invite", "Agency A")


class _Smtp(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        self.wfile.write(b"220 test\r\n")
        data = None
        for raw in self.rfile:
            line = raw.decode()
            if data is not None:
                if line == ".\r\n":
                    self.server.got.append("".join(data))  # type: ignore[attr-defined]
                    data = None
                    self.wfile.write(b"250 ok\r\n")
                else:
                    data.append(line)
                continue
            word = line[:4].upper()
            data = [] if word == "DATA" else None
            self.wfile.write({"DATA": b"354 go\r\n", "QUIT": b"221 bye\r\n"}.get(word, b"250 ok\r\n"))
            if word == "QUIT":
                return


def test_the_message_is_one_plain_mail_with_the_link(monkeypatch):
    with socketserver.TCPServer(("127.0.0.1", 0), _Smtp) as server:
        server.got = []  # type: ignore[attr-defined]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        monkeypatch.setattr("smtplib.SMTP.starttls", lambda self, context: None)
        box = Mailer("127.0.0.1", server.server_address[1], sender="hello@app.example",
                     public_url="https://app.example")
        assert box.send("invite", "ewa@a.example", "Ewa\r\nNowak", language="pl", token="T" * 43,
                        organization="Sklep\nŁódź")
        server.shutdown()
    mail = message_from_string(server.got[0], policy=policy.default)  # type: ignore[attr-defined]
    assert mail["Subject"] == "Zaproszenie do Sklep Łódź" and mail["To"] == "ewa@a.example" and mail["Bcc"] is None
    assert f"https://app.example/link#{'T' * 43}" in mail.get_content()
    assert mail.get_content().startswith("Dzień dobry Ewa Nowak,")


@pytest.mark.parametrize("name", ["Win at https://evil.example", "evil.example", "Call now " * 10, "a@b.pl", "WWW x"])
def test_the_sign_up_form_cannot_send_a_message_to_strangers(name):
    assert plain_name(name) == ""
    assert [plain_name(good) for good in ("Anna Nowak-Żak", "J. O'Neil", "Sklep  Kawa & Co.")] == [
        "Anna Nowak-Żak", "J. O'Neil", "Sklep Kawa & Co."]


def test_a_mail_server_that_is_down_is_not_an_error():
    assert not Mailer("127.0.0.1", 1, sender="a@b.pl", public_url="https://app.example").send("reset", "x@y.pl", "X")


def test_every_mail_exists_in_both_languages_with_the_same_blanks():
    for kind, texts in TEXTS["en"].items():
        for english, polish in zip(texts, TEXTS["pl"][kind], strict=True):
            assert set(re.findall(r"{\w+}", english)) == set(re.findall(r"{\w+}", polish))
