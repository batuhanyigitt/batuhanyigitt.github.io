"""`make new-store` and `make new-password`, answered from a pipe."""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime

import pytest

from agentready_gateway import cli
from agentready_gateway.config import Settings
from agentready_gateway.passwords import verify_password

pytestmark = pytest.mark.db


@pytest.fixture
def answer(platform, conninfo, monkeypatch, capsys):
    monkeypatch.setattr(Settings, "from_env", classmethod(lambda cls: Settings(database_url=conninfo)))

    def run(command: str, *lines: str) -> tuple[int, str]:
        monkeypatch.setattr("sys.stdin", io.StringIO("".join(line + "\n" for line in lines)))
        code = cli.main([command])
        captured = capsys.readouterr()
        return code, captured.out + captured.err

    return run


def rows(platform, query, *values):
    with platform.pool.connection() as conn:
        return conn.execute(query, values).fetchall()


def test_a_real_shop_with_a_new_owner(platform, answer):
    code, text = answer("new-store", "Kawa Dobra", "https://Sklep-Kawa.pl/", "Anna@Kawa.pl", "Anna Nowak",
                        "bardzo-dobra-kawa", "bardzo-dobra-kawa")
    assert code == 0 and "Sign in as anna@kawa.pl" in text and "bardzo-dobra-kawa" not in text
    [store] = rows(platform, "SELECT * FROM stores WHERE name = 'Kawa Dobra'")
    assert (store["currency"], store["domain"]) == ("PLN", "sklep-kawa.pl")
    assert store["knowledge_tenant"] is None and store["commerceflow_instance"] is None
    user = platform.user_by_email("anna@kawa.pl")
    assert verify_password("bardzo-dobra-kawa", user["password_hash"])
    [membership] = rows(platform, "SELECT role, organization_id FROM memberships WHERE user_id = %s", user["id"])
    assert membership == {"role": "owner", "organization_id": store["organization_id"]}


def test_a_known_owner_keeps_the_password_and_sees_only_own_shops(platform, answer):
    answer("new-store", "Pierwszy", "", "jan@sklep.pl", "Jan", "")
    before = platform.user_by_email("jan@sklep.pl")
    code, text = answer("new-store", "Drugi", "", "jan@sklep.pl")
    assert code == 0 and "already has an account" in text and "Password:" not in text
    assert platform.user_by_email("jan@sklep.pl") == before
    assert sorted(store["name"] for org in platform.memberships(before["id"]) for store in org["stores"]) == [
        "Drugi", "Pierwszy"]


def test_a_made_password_is_shown_once_and_works(platform, answer):
    _, text = answer("new-store", "Herbata", "", "ewa@herbata.pl", "Ewa", "")
    password = text.split("Password: ")[1].split("\n")[0]
    assert verify_password(password, platform.user_by_email("ewa@herbata.pl")["password_hash"])


@pytest.mark.parametrize("lines", [
    (), ("Nowy",), ("",), ("Nowy", "not a domain"), ("Nowy", "", "no-email"), ("Nowy", "", "a@b.pl", "A", "short"),
    ("Nowy", "", "a@b.pl", "A", "long-enough-secret", "another-long-secret"),
])
def test_an_unfinished_answer_creates_nothing(platform, answer, lines):
    counts = ("SELECT (SELECT count(*) FROM organizations) AS organizations, (SELECT count(*) FROM stores) AS stores,"
              " (SELECT count(*) FROM users) AS users")
    before = rows(platform, counts)
    code, text = answer("new-store", *lines)
    assert code == 1 and "Nothing was created" in text
    assert rows(platform, counts) == before


def test_the_same_name_is_refused(platform, answer):
    answer("new-store", "Raz", "", "raz@sklep.pl", "R", "")
    code, text = answer("new-store", "RAZ", "", "raz@sklep.pl")
    assert code == 1 and "Choose another name" in text


def test_a_new_password_ends_open_sessions(platform, answer):
    answer("new-store", "Sesja", "", "sesja@sklep.pl", "S", "")
    user = platform.user_by_email("sesja@sklep.pl")
    token, _ = platform.create_session(user["id"], 1)
    assert platform.session_user(token)
    assert answer("set-password", "nobody@sklep.pl", "")[0] == 1
    assert answer("set-password", "sesja@sklep.pl", "nowe-dlugie-haslo", "nowe-dlugie-haslo")[0] == 0
    assert platform.session_user(token) is None
    assert verify_password("nowe-dlugie-haslo", platform.user_by_email("sesja@sklep.pl")["password_hash"])


def test_a_locked_out_owner_gets_a_link(platform, world, answer):
    code, text = answer("reset-link", "owner@a.example")
    token = text.rsplit("/link#", 1)[1].strip()
    assert code == 0 and platform.link(token)["email"] == "owner@a.example"
    assert answer("reset-link", "nobody@a.example")[0] == 1


def test_a_plan_that_was_paid_by_bank_transfer(platform, world, answer):
    number = str(world["other"])
    for wrong, why in ((("99",), "from the list"), ((number, "gold"), "one of the words"),
                       ((number, "growth", "2020-01-01"), "This day is over."),
                       ((number, "growth", "31.12.2090"), "like")):
        code, text = answer("plan", *wrong)
        assert code == 1 and why in text and platform.organization(world["other"])["plan"] is None
    code, text = answer("plan", number, "growth", "2090-12-31")
    assert code == 0 and "Agency B" in text
    org = platform.organization(world["other"])
    assert org["plan"] == "growth" and org["plan_until"].isoformat().startswith("2090-12-31T23:59:59")
    assert answer("plan", number, "none")[0] == 0 and platform.organization(world["other"])["plan"] is None


def test_the_example_shop_gets_a_key_for_the_store_with_order_reviews(platform, world, answer):
    with platform.pool.connection() as conn:
        conn.execute("UPDATE stores SET commerceflow_instance = NULL")
    code, text = answer("shop-key")
    assert code == 1 and "make demo" in text
    with platform.pool.connection() as conn:
        store = conn.execute("UPDATE stores SET commerceflow_instance = 'main', currency = 'PLN'"
                             " WHERE id = (SELECT max(id) FROM stores) RETURNING id").fetchone()["id"]
    first, second = (json.loads(answer("shop-key")[1]) for _ in range(2))
    assert first["store"] == second["store"] == store and first["key"] != second["key"]
    keys = rows(platform, "SELECT store_id FROM connector_keys WHERE store_id = %s", store)
    assert len(keys) == 1  # the new key replaces the old one


def test_everything_about_one_customer_can_be_exported(platform, world, answer):
    platform.save_rules(world["oakline"], "30 days")
    code, text = answer("export-customer")
    assert code == 2 and "Agency A" in text and "Agency B" in text
    cli_out = platform.export_organization(world["agency"])
    assert [store["name"] for store in cli_out["stores"]] == ["Oakline Home", "Bergwerk Outdoor"]
    assert cli_out["stores"][0]["store_rules"][0]["body"] == "30 days"
    assert len(cli_out["people"]) == 3 and "password" not in str(cli_out) and "Lale" not in str(cli_out)
    # A new table with data of a store must not be forgotten here.
    known = {row["table_name"] for row in rows(platform, "SELECT table_name FROM information_schema.columns"
                                               " WHERE column_name = 'store_id' AND table_schema = current_schema()")}
    assert known == {*platform.KEPT, "audit_events", "connector_keys", "panel_links"}


def test_a_customer_is_deleted_with_everything_and_nobody_else(platform, world, answer, monkeypatch, tmp_path):
    monkeypatch.setattr("agentready_gateway.automation.ROOT", tmp_path)
    (tmp_path / "catalog" / str(world["oakline"])).mkdir(parents=True)
    platform.save_rules(world["oakline"], "30 days")
    platform.record("rules.saved", user_id=world["owner@a.example"], organization_id=world["agency"],
                    store_id=world["oakline"])
    platform.add_membership(world["support@a.example"], world["other"], "support_agent")
    code, text = answer("delete-customer", str(world["agency"]), "agency a")
    assert code == 1 and "This is not the same name." in text and len(platform.organizations()) == 2
    assert answer("delete-customer", str(world["agency"]), "Agency A")[0] == 0
    assert [org["name"] for org in platform.organizations()] == ["Agency B"]
    assert platform.user_by_email("owner@a.example") is None
    assert platform.user_by_email("support@a.example")  # also works for the other customer
    assert not rows(platform, "SELECT 1 FROM store_rules") and not list((tmp_path / "catalog").iterdir())
    assert rows(platform, "SELECT 1 FROM audit_events WHERE action = 'rules.saved'")
    platform.set_plan(world["other"], "growth", datetime.now(UTC),
                      customer="cus", subscription="sub", status="active")
    assert answer("delete-customer", str(world["other"]))[0] == 1  # still pays by card
