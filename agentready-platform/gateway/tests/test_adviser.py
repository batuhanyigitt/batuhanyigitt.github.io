"""The adviser: steps that are counted without AI, and a model that asks the calculator instead of guessing."""

from __future__ import annotations

import json
from typing import Any

import pytest
from commerceflow.llm.fake import FakeProvider
from conftest import sign_in

from agentready_gateway import advice, adviser

NOTHING = {"kind": "nothing", "name": "", "category": "other", "amount_without_vat": 0, "vat_percent": 0,
           "bill_date": "", "pay_by": ""}


def asks(kind: str, **more: Any) -> dict[str, Any]:
    return {"calculate": [{"kind": kind, "product": "", "amount": 0, "percent": 0, "months": 0, "first_day": "",
                           "last_day": "", **more}], "answer": "", "save": NOTHING}


def says(answer: str, **save: Any) -> dict[str, Any]:
    return {"calculate": [], "answer": answer, "save": {**NOTHING, **save}}


class Script:
    """Plays prepared answers and keeps what the model was shown."""

    def __init__(self, *turns: Any) -> None:
        self.turns, self.seen = list(turns), []

    def __call__(self, _system: str, user: str, _name: str) -> dict[str, Any]:
        self.seen.append(json.loads(user))
        turn = self.turns.pop(0)
        return turn(self.seen[-1]) if callable(turn) else turn


@pytest.fixture
def talk(make_client, world):
    """A shop with an adviser that plays the given turns."""
    def start(*turns: Any) -> tuple[Any, str, Script]:
        script = Script(*turns)
        client = make_client(provider=FakeProvider(responder=script))
        client.headers.update(sign_in(client, "owner@a.example"))
        store = client.post(f"/organizations/{world['agency']}/example", json={"language": "en"}).json()["store_id"]
        return client, f"/stores/{store}", script
    return start


def test_a_suggested_price_looks_like_a_price():
    assert [adviser.round_up(price) for price in (5431, 5490, 5491, 50)] == [5490, 5490, 5590, 90]


@pytest.mark.db
def test_the_steps_are_worth_what_they_say(talk):
    client, shop, _ = talk()
    page = client.get(shop + "/adviser").json()
    steps = page["steps"]
    kinds = [step["kind"] for step in steps]
    assert "raise_price" in kinds and "collect" in kinds and len(steps) <= adviser.MAX_STEPS
    assert [step["urgent"] for step in steps] == sorted((step["urgent"] for step in steps), reverse=True)
    assert page["a_month"] == sum(step["amount"] for step in steps if step["per"] == "month")
    plan = {row["label"]: row for row in client.get(shop + "/plan").json()["products"]}
    raise_ = next(step for step in steps if step["kind"] == "raise_price")
    row = plan[raise_["names"][0]]
    assert raise_["price"] == row["price"] < raise_["new"] <= row["price"] * 1.15 + 100 or raise_["loses"]
    # The payment company takes 1.5% of the price with VAT.
    each = (raise_["new"] - row["price"]) * (100 / 123 - 0.015)
    assert raise_["amount"] == pytest.approx(row["sold"] * each, abs=2)


@pytest.mark.db
def test_the_model_asks_and_the_shop_calculates(talk):
    def answer(seen: dict[str, Any]) -> dict[str, Any]:
        result = seen["calculated"][0]["result"]
        return says(f"The profit changes by {result['change']}, to {result['profit_new']}.")

    client, shop, script = talk(asks("price", product="ceramic dripper", percent=10), answer)
    reply = client.post(shop + "/ai/ask", json={"question": "What if the dripper costs 10% more?"}).json()
    shown = reply["calculated"][0]
    assert shown["kind"] == "price" and shown["result"]["product"] == "Ceramic dripper"
    assert shown["result"]["price_new"] == 8690 and reply["save"] is None
    assert f"{shown['result']['change'] / 100:.2f} PLN" in reply["answer"]
    first = script.seen[0]
    assert "calculated" not in first and first["shop"]["books"]["months"][-1]["so_far"]
    assert first["shop"]["books"]["money_in_the_bank"]["now"] == "18500.00 PLN"
    assert not any(word in json.dumps(first) for word in ("order_id", "T-1001"))


@pytest.mark.db
def test_a_name_on_a_bill_stays_here(talk):
    def answer(seen: dict[str, Any]) -> dict[str, Any]:
        bill = next(row for row in seen["shop"]["books"]["bills_to_pay"] if row["with_vat"] == "50.00 PLN")
        return says(f"Pay {bill['name']} first: {bill['with_vat']}.")

    client, shop, script = talk(answer, answer)
    day = advice.today().isoformat()
    for name, category in (("Cleaning, Anna Kowalska", "other"), ("Biuro Kowalski", "software")):
        saved = client.post(shop + "/bills", json={"name": name, "category": category, "vat": 0,
                                                   "amount": 5000 if category == "other" else 9900,
                                                   "starts": day, "due": day})
        assert saved.status_code == 201, saved.text
    reply = client.post(shop + "/ai/ask", json={"question": "Is the bill of Biuro Kowalski late?"}).json()
    assert reply["answer"] == "Pay Cleaning, Anna Kowalska first: 50.00 PLN."
    client.post(shop + "/ai/ask", json={"question": "And then?", "earlier": [
        {"question": "Is the bill of Biuro Kowalski late?", "answer": reply["answer"]}]})
    sent = json.dumps(script.seen, ensure_ascii=False)
    assert "Kowalsk" not in sent and "Is the bill of [software" in sent


@pytest.mark.db
def test_every_calculation_answers(talk):
    client, shop, script = talk(
        {**asks("discount", percent=10), "calculate": [
            asks(kind, **more)["calculate"][0] for kind, more in (
                ("discount", {"percent": 10}), ("discount", {"percent": 60, "product": "espresso blend 1 kg"}),
                ("orders_change", {"percent": 20}), ("monthly_cost", {"amount": 3000}))]},
        {**asks("loan"), "calculate": [
            asks(kind, **more)["calculate"][0] for kind, more in (
                ("price", {"percent": 5}), ("loan", {"amount": 20_000, "percent": 10, "months": 24}),
                ("purchase", {"amount": 5000}),
                ("days", {"first_day": "2020-01-01", "last_day": "wrong"}))]},
        asks("price", product="a car"),
        says("Break-even is on the page."))
    results = {item["kind"]: item["result"] for item in client.post(
        shop + "/ai/ask", json={"question": "Tell me everything."}).json()["calculated"]}
    assert set(results) == {"discount", "orders_change", "monthly_cost", "price", "loan", "purchase", "days"}
    assert results["price"]["change"] > 0 and 0 < results["price"]["buyers_you_can_lose_percent"] < 50
    assert results["discount"]["more_orders_needed_percent"] is None  # 60% off is a loss: no number of orders helps
    assert results["loan"]["instalment"] * 24 == results["loan"]["total"]
    assert results["days"]["last_day"] == advice.today().isoformat()
    problem = script.seen[-1]["calculated"][-1]["result"]
    assert "no product" in problem["problem"] and "Ceramic dripper" in problem["products"]


@pytest.mark.db
def test_an_invented_figure_and_an_endless_calculation_are_refused(talk):
    client, shop, script = talk(says("You will earn 98765 PLN."), says("Look at the page Income and costs."))
    assert client.post(shop + "/ai/ask", json={"question": "How much?"}).json()["answer"].startswith("Look at")
    script.turns = [says("You will earn 98765 PLN.")] * 2
    assert client.post(shop + "/ai/ask", json={"question": "How much?"}).json()["code"] == "ai_answer"
    script.turns = [asks("break_even") for _ in range(6)]
    assert client.post(shop + "/ai/ask", json={"question": "How much?"}).json()["code"] == "ai_answer"


@pytest.mark.db
def test_a_pasted_bill_is_only_prepared(talk):
    client, shop, _ = talk(
        says("I filled in the bill. Press Save.", kind="bill", name="Packaging supplier", category="other",
             amount_without_vat=460.0, vat_percent=23, bill_date="2026-12-20", pay_by="2027-01-08"),
        *[says("Done.", kind="bill", name="X", amount_without_vat=999)] * 2)
    before = client.get(shop + "/bills").json()
    text = "Write this down: packaging supplier, 460 net + 23% VAT, invoice 20 December 2026, pay by 8 January 2027"
    reply = client.post(shop + "/ai/ask", json={"question": text}).json()
    assert reply["save"]["name"] == "Packaging supplier" and reply["save"]["amount_without_vat"] == 460
    assert client.get(shop + "/bills").json() == before
    wrong = client.post(shop + "/ai/ask", json={"question": "Write down a bill of 460"})
    assert wrong.json()["code"] == "ai_answer"


@pytest.mark.db
def test_the_letter_about_the_books(talk, world):
    client, shop, script = talk({"summary": "The money in the bank is 18500.00 PLN.", "actions": ["Pay the VAT."]})
    assert client.post(shop + "/ai/books", json={"language": "pl"}).json()["actions"] == ["Pay the VAT."]
    assert script.seen[0]["payments_to_the_tax_office_and_zus"]
    assert client.post(f"/stores/{world['oakline']}/ai/books", json={}).json()["code"] == "no_orders"
