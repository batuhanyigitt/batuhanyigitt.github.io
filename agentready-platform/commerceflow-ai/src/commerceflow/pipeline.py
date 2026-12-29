"""Orchestration: what happens to a webhook, step by step. No HTTP, no SQL here.

Ingest (fast, inside the HTTP request): verify, normalize, store the event and enqueue a job, all in one
transaction. Processing (slow, in the worker): the job handlers below.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any

from commerceflow.domain.models import NormalizedOrder
from commerceflow.domain.normalize import InvalidOrderPayload, normalize_payload
from commerceflow.domain.rules import REVIEWABLE_ROUTES, FlagCode, Route, RuleConfig, RuleResult, evaluate
from commerceflow.integrations.knowledgecore import KnowledgeCore
from commerceflow.integrations.woo_notes import WooReviewNotes
from commerceflow.jobs.retry import PermanentError
from commerceflow.jobs.worker import DeadHandler, Handler
from commerceflow.llm.base import LLMError, LLMInvalidOutput, LLMProvider, LLMRefusal
from commerceflow.llm.redact import PIILeakError
from commerceflow.review.service import PROMPT_VERSION, ReviewService
from commerceflow.review.woo_note import (
    HOLD_JOB,
    NOTE_JOB,
    build_note,
    hold_dedupe_key,
    note_marker,
)
from commerceflow.security.webhook import verify
from commerceflow.store.base import EventRecord, NewJob, Store
from commerceflow.triage.service import TRIAGE_PROMPT_VERSION, TicketIn, TriageService, draft_warnings

log = logging.getLogger("commerceflow.pipeline")

ORDER_TOPICS = frozenset({"order.created", "order.updated"})
SHOP = "WooCommerce"  # who decided, when the shop's staff did it there


class IngestStatus(StrEnum):
    ACCEPTED = "accepted"
    DUPLICATE = "duplicate"
    PING = "ping"
    IGNORED_TOPIC = "ignored_topic"
    INVALID_SIGNATURE = "invalid_signature"
    INVALID_PAYLOAD = "invalid_payload"


@dataclass(frozen=True)
class IngestResult:
    status: IngestStatus
    event_id: str | None = None
    order_id: int | None = None
    job_id: int | None = None
    detail: str = ""


def compute_event_id(topic: str, order: NormalizedOrder) -> str:
    """Identity of an event = topic + order + fingerprint of the order state.

    The same state delivered twice (duplicate delivery, replay) -> same id -> stored once.
    Any meaningful change (status, totals, modified time, ...) -> a new id.
    """
    canonical = json.dumps(order.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    fingerprint = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    key = f"woocommerce|{topic}|{order.external_id}|{fingerprint}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]


def shop_decision(payload: dict[str, Any]) -> str | None:
    """"<review id>:approved" when the shop's staff sent a held order on, or opened a rejected one again, in
    WooCommerce. The mu-plugin writes it onto the order."""
    metadata = payload.get("meta_data")
    for item in metadata if isinstance(metadata, list) else []:
        if isinstance(item, dict) and item.get("key") == "commerceflow_shop_decision":
            value = str(item.get("value", ""))
            return value if re.fullmatch(r"[0-9]{1,18}:approved", value) else None
    return None


def ingest_order_payload(store: Store, topic: str, payload: Any, delivery_id: str | None = None) -> IngestResult:
    """Shared by webhooks (after the signature check) and reconciliation (pulled from the REST API)."""
    try:
        if not isinstance(payload, dict):
            raise InvalidOrderPayload("payload is not a JSON object")
        order = normalize_payload(payload)
    except InvalidOrderPayload as exc:
        return IngestResult(IngestStatus.INVALID_PAYLOAD, detail=str(exc)[:300])

    event_id = compute_event_id(topic, order)
    event = EventRecord(event_id=event_id, topic=topic, external_order_id=order.external_id,
                        delivery_id=delivery_id, payload=payload)
    # The job is written in the SAME transaction as the event: never an event without its job.
    decision = shop_decision(payload)
    job = NewJob("process_order", {"external_id": order.external_id, "event_id": event_id,
                                   **({"shop_decision": decision} if decision else {})},
                 dedupe_key=f"process_order:{event_id}")
    outcome = store.ingest_order_event(event, order, job)
    if not outcome.inserted:
        return IngestResult(IngestStatus.DUPLICATE, event_id, order.external_id)
    if not outcome.order_applied:
        log.info("order %s: older state ignored (out-of-order delivery)", order.external_id)
    return IngestResult(IngestStatus.ACCEPTED, event_id, order.external_id, outcome.job_id)


def ingest_woocommerce_webhook(store: Store, secret: str, body: bytes, headers: Mapping[str, str]) -> IngestResult:
    h = {k.lower(): v for k, v in headers.items()}

    # WooCommerce sends "webhook_id=<n>" (form-encoded) once when a webhook is created.
    # It carries no data; answer 2xx so the webhook stays active.
    if body.startswith(b"webhook_id="):
        return IngestResult(IngestStatus.PING)

    if not verify(body, h.get("x-wc-webhook-signature"), secret):
        log.warning("rejected webhook: bad signature (delivery=%s)", h.get("x-wc-webhook-delivery-id"))
        return IngestResult(IngestStatus.INVALID_SIGNATURE)

    topic = h.get("x-wc-webhook-topic", "")
    if topic not in ORDER_TOPICS:
        return IngestResult(IngestStatus.IGNORED_TOPIC, detail=topic)

    try:
        payload = json.loads(body)
    except ValueError as exc:  # JSONDecodeError is a ValueError
        return IngestResult(IngestStatus.INVALID_PAYLOAD, detail=str(exc)[:300])
    return ingest_order_payload(store, topic, payload, h.get("x-wc-webhook-delivery-id"))


# --- job handlers (run by the worker) ---------------------------------------------------------


@dataclass(frozen=True)
class ProcessResult:
    rules: RuleResult
    review_id: int | None


def manual_stop(store: Store, external_id: int) -> dict[str, Any] | None:
    """The flag of a person who stopped this order, while nobody has decided about it."""
    review_id, status = store.latest_reviews([external_id]).get(external_id, (0, ""))
    review = store.get_review(review_id) if status == "pending" else None
    return next((flag for flag in review.flags if flag["code"] == FlagCode.MANUAL_STOP), None) if review else None


def stop_order(store: Store, external_id: int, reason: str, *, hold_in_shop: bool) -> int | None:
    """Puts an order that no rule stopped into the review queue. None when the order is no longer open."""
    stored = store.get_order(external_id)
    if stored is None or stored.status not in ("processing", "on-hold", "pending"):
        return None
    result = evaluate(NormalizedOrder.model_validate(stored.data))
    flags = [flag.to_dict() for flag in result.flags]
    review_id, _ = store.open_review(external_id, [*flags, {"code": FlagCode.MANUAL_STOP.value, "detail": reason}])
    route = Route.HOLD if result.route == Route.FULFIL else result.route
    store.save_rule_result(external_id, replace(result, needs_review=True, route=route))
    if hold_in_shop and stored.status == "processing":
        store.enqueue_job(NewJob(HOLD_JOB, {"review_id": review_id}, dedupe_key=hold_dedupe_key(review_id),
                                 max_attempts=10))
    return review_id


def follow_shop(store: Store, order: NormalizedOrder, decision: str | None) -> None:
    """The shop's staff can decide in WooCommerce too: the review then closes here with the same answer."""
    review_id, status = store.latest_reviews([order.external_id]).get(order.external_id, (0, ""))
    sent_on = decision == f"{review_id}:approved" and order.status in ("processing", "completed")
    if status == "rejected" and sent_on:  # rejected here, opened again there: a new answer to the same question
        rejected = store.get_review(review_id)
        review_id, _ = store.open_review(order.external_id, rejected.flags if rejected else [])
        store.decide_review(review_id, "approved", SHOP, "The order was opened again in WooCommerce.")
    elif status == "pending" and order.status in ("cancelled", "refunded"):
        store.decide_review(review_id, "rejected", SHOP, f"The order was {order.status} in WooCommerce.")
    elif status == "pending" and (sent_on or order.status == "completed"):
        store.decide_review(review_id, "approved", SHOP, "The order was sent on in WooCommerce.")


def process_order(store: Store, external_id: int, config: RuleConfig | None = None, *, request_ai: bool = False,
                  hold_flagged: bool = False, decided_in_shop: str | None = None) -> ProcessResult:
    """Evaluate the rules on the STORED order (the latest state we accepted); open or refresh a review.

    request_ai=True also queues an AI suggestion when the review has none (new review, or changed flags).
    hold_flagged=True also puts a flagged order that is already paid on hold in WooCommerce.

    Safe to run twice: the worker may run a job again after a crash.
    """
    stored = store.get_order(external_id)
    if stored is None:
        raise PermanentError(f"order {external_id} not found")
    order = NormalizedOrder.model_validate(stored.data)
    follow_shop(store, order, decided_in_shop)
    result = evaluate(order, config)
    flags = [f.to_dict() for f in result.flags]
    decided = store.last_decision(external_id) if result.needs_review else None
    stopped = manual_stop(store, external_id) if result.route in REVIEWABLE_ROUTES | {Route.HOLD} else None
    if stopped is not None:
        flags = [*flags, stopped]
        result = replace(result, needs_review=True, route=Route.HOLD if result.route == Route.FULFIL else result.route)
    elif decided is not None and decided.status == "approved" and flags == [
            flag for flag in decided.flags if flag["code"] != FlagCode.MANUAL_STOP]:
        # A person has already said yes to exactly these facts, for example before the order came off hold.
        result = replace(result, needs_review=False, route=Route.FULFIL if result.route == Route.HOLD else result.route)
    elif (decided is not None and decided.status == "rejected" and decided.decided_at
          and order.modified_at < decided.decided_at):
        # News from before the rejection, for example that the order went on hold. WooCommerce is about to cancel it.
        result = replace(result, needs_review=False)
    store.save_rule_result(external_id, result)
    review_id = None
    if result.needs_review:
        review_id, created = store.open_review(external_id, flags)
        if hold_flagged and order.status == "processing":
            store.enqueue_job(NewJob(HOLD_JOB, {"review_id": review_id}, dedupe_key=hold_dedupe_key(review_id),
                                     max_attempts=10))
        log.info("order %s -> review %s (%s) flags=%s", external_id, review_id,
                 "new" if created else "updated", result.codes)
        if request_ai and result.flags and request_ai_review(store, review_id):
            log.info("review %s: AI suggestion requested", review_id)
    return ProcessResult(rules=result, review_id=review_id)


def request_ai_review(store: Store, review_id: int, *, retry_failed: bool = False) -> bool:
    """Queue an AI suggestion for a review that has none. True if a job was queued.

    The review is marked 'pending' and the job is stored in one step. That status check is what prevents
    duplicate requests (a replayed event, two workers), so the job needs no dedupe key.
    """
    job = NewJob("ai_review", {"review_id": review_id})
    return store.request_review_ai(review_id, job, retry_failed=retry_failed) is not None


def run_ai_review(store: Store, service: ReviewService, review_id: int) -> str:
    """Attach an AI suggestion to a pending review. Returns the resulting ai_status. Safe to run twice."""
    review = store.get_review(review_id)
    if review is None:
        raise PermanentError(f"review {review_id} not found")
    if review.status != "pending" or review.ai_status == "done":
        return review.ai_status  # a human already decided, or a suggestion exists: nothing to do
    stored = store.get_order(review.order_external_id)
    if stored is None:
        raise PermanentError(f"order {review.order_external_id} not found")
    order = NormalizedOrder.model_validate(stored.data)
    try:
        suggestion = service.review(order, review.flags)
    except (LLMRefusal, LLMInvalidOutput, PIILeakError) as exc:
        # A problem with THIS order's answer, or our PII guard stopped the call. Expected now and then:
        # the review goes to a human without a suggestion. No alarm; the eval measures how often it happens.
        store.set_review_ai(review_id, "failed", ai_error=_describe(exc))
        log.warning("review %s: no AI suggestion (%s)", review_id, type(exc).__name__)
        return "failed"
    except LLMError as exc:
        # Bad key, no credit, unknown model: a SYSTEM problem that will hit every order. Say why on the
        # review, then re-raise: the job goes to the dead-letter list, where an engineer looks.
        store.set_review_ai(review_id, "failed", ai_error=_describe(exc))
        raise
    # LLMTransientError (rate limit, timeout, overload) is not caught here: the worker retries it.
    store.set_review_ai(review_id, "done", ai_result={
        **suggestion.model_dump(), "prompt_version": PROMPT_VERSION,
        "provider": service.provider.name, "model": service.provider.model,
    })
    log.info("review %s (order %s): AI suggests %s (risk=%s, note=%s)", review_id, review.order_external_id,
             suggestion.suggested_action, suggestion.risk_level, suggestion.customer_note_assessment)
    return "done"


def _describe(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"[:500]


def _job_int(payload: dict[str, Any], key: str) -> int:
    try:
        return int(payload[key])
    except (KeyError, TypeError, ValueError) as exc:  # a malformed job will be malformed every time
        raise PermanentError(f"bad job payload: {exc!r}") from exc


def run_triage(store: Store, service: TriageService, ticket_id: int,
               knowledge: KnowledgeCore | None = None) -> None:
    ticket = store.get_ticket(ticket_id)
    if ticket is None:
        raise PermanentError(f"ticket {ticket_id} not found")
    if ticket.status != "new":
        return

    order = store.get_order(ticket.order_external_id) if ticket.order_external_id else None
    customer = order.data.get("customer") if order else None
    known = [str(value) for value in customer.values() if value] if isinstance(customer, dict) else []
    known += [value for value in (ticket.customer_name, ticket.customer_email) if value]
    try:
        triage, author = service.run(TicketIn(
            subject=ticket.subject, body=ticket.body, order_id=ticket.order_external_id,
        ), known)
    except (LLMRefusal, LLMInvalidOutput) as exc:
        store.set_ticket_triage(ticket_id, "failed", error=type(exc).__name__)
        return

    triage, source = knowledge.ground(triage) if knowledge else (triage, None)
    status = order.status if order else None
    labels = {
        "en": ("Last recorded order status", "processing", "completed",
               "on hold", "cancelled", "refunded", "pending payment", "failed"),
        "pl": ("Ostatni zapisany status zamówienia", "w realizacji",
               "zrealizowane", "wstrzymane", "anulowane", "zwrócone", "oczekuje na płatność", "nieudane"),
        "tr": ("Son kayıtlı sipariş durumu", "işleniyor", "tamamlandı",
               "beklemede", "iptal edildi", "iade edildi", "ödeme bekleniyor", "başarısız"),
        "de": ("Letzter Bestellstatus", "in Bearbeitung", "abgeschlossen",
               "wartend", "storniert", "erstattet", "Zahlung ausstehend", "fehlgeschlagen"),
    }
    states = ("processing", "completed", "on-hold", "cancelled", "refunded", "pending", "failed")
    if status in states and triage.language in labels and not triage.suspicious_content:
        label, *translations = labels[triage.language]
        prefix = f"{label}: {translations[states.index(status)]}. "
        if len(prefix + triage.draft_reply) <= 1500:
            triage = triage.model_copy(update={"draft_reply": prefix + triage.draft_reply})
    store.set_ticket_triage(ticket_id, "triaged", {
        **({"policy_source": source} if source else {}),
        **triage.model_dump(),
        "warnings": draft_warnings(triage),
        "prompt_version": TRIAGE_PROMPT_VERSION,
        "provider": author.name,
        "model": author.model,
    })


def hold_order_of_review(store: Store, notes: WooReviewNotes, review_id: int) -> None:
    """Puts the order on hold in WooCommerce while a person decides. Safe to run twice."""
    review = store.get_review(review_id)
    if review is None:
        raise PermanentError(f"review {review_id} not found")
    if review.status != "pending":
        return  # decided in the meantime
    status = notes.hold(review.order_external_id, review.id)
    log.info("review %s: order %s is %s in WooCommerce", review.id, review.order_external_id, status)


def build_dead_handlers(store: Store) -> dict[str, DeadHandler]:
    """What waits for a job that was given up, for example after a long rate limit, goes to a person."""

    def ai_review(payload: dict[str, Any], error: str) -> None:
        review = store.get_review(_job_int(payload, "review_id"))
        if review is not None and review.ai_status == "pending":
            store.set_review_ai(review.id, "failed", ai_error=error[:500])

    def triage(payload: dict[str, Any], error: str) -> None:
        ticket = store.get_ticket(_job_int(payload, "ticket_id"))
        if ticket is not None and ticket.status == "new":
            store.set_ticket_triage(ticket.id, "failed", error=error[:200])

    return {"ai_review": ai_review, "triage_ticket": triage}


def write_review_note(store: Store, notes: WooReviewNotes, review_id: int, *, cancel_order: bool = False,
                      release_order: bool = False) -> None:
    """Puts the decision on the WooCommerce order as a private note, and sends the order on or cancels it. Safe to run
    twice: the endpoint finds the earlier note by its marker instead of adding another."""
    review = store.get_review(review_id)
    if review is None:
        raise PermanentError(f"review {review_id} not found")
    cancel_order = cancel_order and review.status == "rejected"
    if review.woo_note_id is not None and not cancel_order:
        return
    try:
        text = build_note(review)
    except ValueError as exc:
        raise PermanentError(str(exc)) from exc
    order = store.get_order(review.order_external_id)
    result = notes.add_review_note(review.order_external_id, note_marker(review.id), text, cancel_order=cancel_order,
                                   release_order=release_order and review.status == "approved")
    store.record_review_note(review.id, result.note_id, result.created, order_status=result.order_status,
                             seen=order.modified_at if order else None)
    log.info("review %s: WooCommerce note %s on order %s (%s)", review.id, result.note_id,
             review.order_external_id, "added" if result.created else "already there")


def build_handlers(store: Store, rule_config: RuleConfig | None = None, *,
                   provider: LLMProvider | None = None,
                   knowledge: KnowledgeCore | None = None,
                   notes: WooReviewNotes | None = None,
                   ticket_text: str = "masked", hold_flagged: bool = True) -> dict[str, Handler]:
    """provider=None: rules only. No AI jobs are queued, so none can fail for lack of a handler.
    notes=None: decisions stay in CommerceFlow; the API queues no note jobs when WOO_NOTES_* is unset."""

    def handle_process_order(payload: dict[str, Any]) -> None:
        process_order(store, _job_int(payload, "external_id"), rule_config, request_ai=provider is not None,
                      hold_flagged=hold_flagged and notes is not None,
                      decided_in_shop=str(payload.get("shop_decision") or "") or None)

    handlers: dict[str, Handler] = {"process_order": handle_process_order}
    if provider is not None:
        service = ReviewService(provider, note_text=ticket_text)

        def handle_ai_review(payload: dict[str, Any]) -> None:
            run_ai_review(store, service, _job_int(payload, "review_id"))

        handlers["ai_review"] = handle_ai_review
        triage_service = TriageService(provider, ticket_text=ticket_text)

        def handle_triage(payload: dict[str, Any]) -> None:
            run_triage(store, triage_service, _job_int(payload, "ticket_id"), knowledge)

        handlers["triage_ticket"] = handle_triage
    if notes is not None:
        writer = notes

        def handle_review_note(payload: dict[str, Any]) -> None:
            write_review_note(store, writer, _job_int(payload, "review_id"),
                              # "hold_order": a job from before a rejection cancelled the order
                              cancel_order=payload.get("cancel_order", payload.get("hold_order")) is True,
                              release_order=payload.get("release_order") is True)

        def handle_hold(payload: dict[str, Any]) -> None:
            hold_order_of_review(store, writer, _job_int(payload, "review_id"))

        handlers[NOTE_JOB] = handle_review_note
        handlers[HOLD_JOB] = handle_hold
    return handlers
