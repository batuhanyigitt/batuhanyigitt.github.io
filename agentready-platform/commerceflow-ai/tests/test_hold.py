"""A flagged, paid order goes on hold in WooCommerce at once, and comes back when a person approves it."""
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from commerceflow.api.app import woo_hold_state, woo_note_state
from commerceflow.http import HttpResponse
from commerceflow.integrations.woo_notes import WooReviewNotes
from commerceflow.jobs.retry import RetryPolicy
from commerceflow.jobs.worker import Worker, run_until_idle
from commerceflow.llm.base import LLMTransientError
from commerceflow.llm.fake import FakeProvider
from commerceflow.pipeline import build_dead_handlers, build_handlers, ingest_order_payload, stop_order
from commerceflow.review.decisions import cancel_rejected_orders, decide
from commerceflow.store.memory import InMemoryStore
from commerceflow.testing import RecordedRequest, ScriptedTransport, json_response


class Shop:
    """The two endpoints of the mu-plugin over one order."""

    def __init__(self, status="processing"):
        self.status, self.held_by, self.calls = status, None, []

    def __call__(self, req: RecordedRequest) -> HttpResponse:
        self.calls.append((req.url.rsplit("/", 1)[1], req.json))
        if req.url.endswith("/hold"):
            if self.status == "processing" and self.held_by != req.json["review_id"]:
                self.status, self.held_by = "on-hold", req.json["review_id"]
            return json_response({"order_status": self.status})
        if req.json.get("release_order") and self.held_by:
            self.status = "processing"
        if req.json.get("cancel_order") and self.status in ("pending", "processing", "on-hold"):
            self.status = "cancelled"
        return json_response({"note_id": 1, "created": True, "order_status": self.status,
                              "cancel_acknowledged": bool(req.json.get("cancel_order"))}, status=201)


def work(store, shop, **options):
    notes = WooReviewNotes("https://shop.example", "u", "p", ScriptedTransport(handler=shop))
    return run_until_idle(Worker(store, build_handlers(store, notes=notes, **options)))


def test_hold_and_release(order_payloads):
    store, shop, payload = InMemoryStore(), Shop(), order_payloads[1019]
    ingest_order_payload(store, "order.created", payload)
    assert [o.kind for o in work(store, shop)] == ["process_order", "woo_hold"]
    assert shop.status == "on-hold" and shop.calls == [("hold", {"review_id": 1})]

    # WooCommerce reports the new status back. That opens no second review and asks for no second hold.
    ingest_order_payload(store, "order.updated", {**payload, "status": "on-hold",
                                                  "date_modified_gmt": "2026-12-03T10:00:00"})
    assert [o.kind for o in work(store, shop)] == ["process_order"] and len(store.reviews) == 1

    decide(store, 1, "approve", "anna", "The note explains it.", write_to_woo=True)
    work(store, shop)
    assert shop.status == "processing"
    ingest_order_payload(store, "order.updated", {**payload, "date_modified_gmt": "2026-12-03T11:00:00"})
    work(store, shop)
    assert len(store.reviews) == 1 and store.get_order(1019).extra["route"] == "fulfil"  # a yes stays a yes
    assert [name for name, _ in shop.calls] == ["hold", "review-notes"]

    # New facts are a new question.
    ingest_order_payload(store, "order.updated", {**payload, "date_modified_gmt": "2026-12-03T12:00:00",
                                                  "shipping": {**payload["shipping"], "country": "FR"}})
    work(store, shop)
    assert len(store.reviews) == 2 and shop.status == "on-hold"


def test_a_rejected_order_is_cancelled_in_the_shop(order_payloads):
    store, shop, payload = InMemoryStore(), Shop(), order_payloads[1019]
    ingest_order_payload(store, "order.created", payload)
    work(store, shop)
    decide(store, 1, "reject", "anna", "Not a real address.", write_to_woo=True)
    work(store, shop)
    assert shop.status == "cancelled" and "release_order" not in shop.calls[-1][1]
    assert store.get_order(1019).status == "cancelled"  # at once, without waiting for the webhook

    # The news from before the decision and the cancellation itself ask nobody again.
    for minute, status in ((1, "on-hold"), (2, "cancelled")):
        ingest_order_payload(store, "order.updated", {**payload, "status": status,
                                                      "date_modified_gmt": f"2026-12-03T10:0{minute}:00"})
        work(store, shop)
    assert [r.status for r in store.reviews.values()] == ["rejected"]
    assert store.get_order(1019).extra["route"] == "closed"


@pytest.mark.parametrize(("status", "meta", "answer"), [
    ("cancelled", [], "rejected"),
    ("refunded", [], "rejected"),
    ("completed", [], "approved"),
    ("processing", [{"key": "commerceflow_shop_decision", "value": "1:approved"}], "approved"),
    ("processing", [{"key": "commerceflow_shop_decision", "value": "7:approved"}], "pending"),  # another review
    ("processing", "not a list", "pending"),
])
def test_what_the_staff_do_in_woocommerce_counts_here_too(order_payloads, status, meta, answer):
    store, shop, payload = InMemoryStore(), Shop(), order_payloads[1019]
    ingest_order_payload(store, "order.created", payload)
    work(store, shop)
    ingest_order_payload(store, "order.updated", {**payload, "status": status, "meta_data": meta,
                                                  "date_modified_gmt": "2026-12-03T10:00:00"})
    work(store, shop)
    review = store.get_review(1)
    assert (review.status, len(store.reviews)) == (answer, 1)
    if answer != "pending":
        assert review.decided_by == "WooCommerce" and woo_note_state(review, store) == {"state": "from_shop"}
        assert [name for name, _ in shop.calls] == ["hold"]  # the shop already knows


def test_a_rejected_order_that_the_staff_open_again_is_approved_here(order_payloads):
    store, shop, payload = InMemoryStore(), Shop(), order_payloads[1019]
    ingest_order_payload(store, "order.created", payload)
    work(store, shop)
    decide(store, 1, "reject", "anna", "Not a real address.", write_to_woo=True)
    work(store, shop)
    ingest_order_payload(store, "order.updated", {
        **payload, "date_modified_gmt": "2099-12-03T10:00:00",
        "meta_data": [{"key": "commerceflow_shop_decision", "value": "1:approved"}]})
    work(store, shop)
    assert [r.status for r in store.reviews.values()] == ["rejected", "approved"]
    assert store.get_order(1019).extra["route"] == "fulfil"


def test_orders_that_were_rejected_earlier_are_cancelled_once(order_payloads):
    store, shop = InMemoryStore(), Shop()
    for order_id in (1019, 1026):
        ingest_order_payload(store, "order.created", order_payloads[order_id])
    work(store, shop)
    decide(store, 1, "reject", "anna", "Not a real address.")
    store.record_review_note(1, 1, True)  # the note is there, but the order stayed open
    assert cancel_rejected_orders(store) == [1019] and cancel_rejected_orders(store) == []
    work(store, shop)
    assert shop.status == "cancelled"


@pytest.mark.parametrize(("options", "status"), [({"hold_flagged": False}, "processing"), ({}, "pending")])
def test_no_hold_when_it_is_off_or_the_order_is_not_paid(order_payloads, options, status):
    store, shop = InMemoryStore(), Shop(status)
    ingest_order_payload(store, "order.created", {**order_payloads[1019], "status": status})
    work(store, shop, **options)
    assert shop.calls == [] and len(store.reviews) == 1


def test_a_review_is_not_left_waiting_when_the_model_never_answers(order_payloads):
    store = InMemoryStore()
    ingest_order_payload(store, "order.created", order_payloads[1019])
    provider = FakeProvider(lambda *_: LLMTransientError("HTTP 429", retry_after=0))
    worker = Worker(store, build_handlers(store, provider=provider), policy=RetryPolicy(max_attempts=5, base_delay=0),
                    on_dead=build_dead_handlers(store))
    outcomes = run_until_idle(worker)
    assert outcomes[-1].outcome == "dead" and store.get_review(1).ai_status == "failed"
    assert "429" in store.get_review(1).ai_error


@pytest.mark.parametrize(("error", "state"), [
    ("permanent: WooCommerce API 404: no such order (commerceflow_order_not_found)", "missing"),
    ("permanent: WooCommerce API 401: the notes user does not exist (invalid_username)", "failed"),
])
def test_an_order_that_is_not_in_the_shop_is_not_a_fault(order_payloads, error, state):
    class Dead:
        def get_job_by_dedupe_key(self, _):
            return SimpleNamespace(status="dead", last_error=error, attempts=1)

    store = InMemoryStore()
    ingest_order_payload(store, "order.created", order_payloads[1019])
    work(store, Shop())
    assert woo_hold_state(store.get_review(1), Dead())["state"] == state
    decide(store, 1, "approve", "anna", "The note explains it.")
    assert woo_note_state(store.get_review(1), Dead())["state"] == state


@pytest.mark.skipif(not shutil.which("php"), reason="PHP is not installed")
@pytest.mark.parametrize("name", ["review_notes_test.php", "connector_test.php"])
def test_the_wordpress_side(name):
    script = Path(__file__).parent / "woo" / name
    result = subprocess.run(["php", str(script)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_person_stops_an_order_that_no_rule_stopped(order_payloads):
    store, shop, payload = InMemoryStore(), Shop(), order_payloads[1001]
    ingest_order_payload(store, "order.created", payload)
    work(store, shop)
    assert store.get_order(1001).extra["route"] == "fulfil" and store.list_reviews() == []

    assert stop_order(store, 1001, "The customer called: wrong size.", hold_in_shop=True) == 1
    assert store.get_order(1001).extra["route"] == "hold"
    work(store, shop, provider=FakeProvider([]))  # nothing to ask a model
    assert shop.status == "on-hold"

    # The shop reports the order twice more, once without having held it: it stays stopped.
    for at, status in (("10", "processing"), ("11", "on-hold")):
        ingest_order_payload(store, "order.updated", {**payload, "status": status,
                                                      "date_modified_gmt": f"2026-12-23T{at}:00:00"})
        work(store, shop)
        assert store.get_order(1001).extra["needs_review"] and store.get_order(1001).extra["route"] != "fulfil"
    assert [flag["code"] for flag in store.get_review(1).flags] == ["MANUAL_STOP"] and len(store.reviews) == 1

    decide(store, 1, "approve", "anna", "Size changed.", write_to_woo=True)
    work(store, shop)
    ingest_order_payload(store, "order.updated", {**payload, "date_modified_gmt": "2026-12-23T12:00:00"})
    work(store, shop)
    assert shop.status == "processing" and store.get_order(1001).extra["route"] == "fulfil" and len(store.reviews) == 1


def test_an_order_that_has_left_cannot_be_stopped(order_payloads):
    store = InMemoryStore()
    ingest_order_payload(store, "order.created", {**order_payloads[1001], "status": "completed"})
    assert stop_order(store, 1001, "Too late.", hold_in_shop=True) is None
    assert stop_order(store, 9999, "No such order.", hold_in_shop=True) is None
    assert store.list_reviews() == []
