"""HTTP layer. Keep it thin: read the request, call the pipeline, map the result to a status code."""

from __future__ import annotations

import hmac
import json
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path as FilePath
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Path, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from commerceflow import __version__
from commerceflow.config import Settings, load_dotenv
from commerceflow.domain.rules import FlagCode
from commerceflow.integrations.woo_notes import NO_ORDER
from commerceflow.pipeline import SHOP, IngestStatus, ingest_woocommerce_webhook, stop_order
from commerceflow.review.decisions import DecisionError, ReviewConflict, decide
from commerceflow.review.woo_note import HOLD_JOB, NOTE_JOB, hold_dedupe_key, note_dedupe_key
from commerceflow.store.base import ReviewRecord, Store, StoredOrder, TicketRecord
from commerceflow.triage.service import TicketIn

log = logging.getLogger("commerceflow.api")

# WooCommerce counts 2xx (and 301/302) as delivered. Anything else is a failure: that event is never
# resent, and after more than 5 consecutive failures the webhook is disabled. Keep 4xx for requests we must
# refuse; events lost to an outage are recovered by reconciling over the REST API.
STATUS_CODES = {
    IngestStatus.ACCEPTED: 202,
    IngestStatus.DUPLICATE: 200,
    IngestStatus.PING: 200,
    IngestStatus.IGNORED_TOPIC: 202,
    IngestStatus.INVALID_SIGNATURE: 401,
    IngestStatus.INVALID_PAYLOAD: 400,
}


def require_dashboard(request: Request) -> None:
    settings: Settings = request.app.state.settings
    if not settings.dashboard_api_key:
        raise HTTPException(status_code=503, detail="Dashboard API unavailable")
    supplied = request.headers.get("authorization", "")
    expected = f"Bearer {settings.dashboard_api_key}"
    if not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Invalid dashboard credentials",
                            headers={"WWW-Authenticate": "Bearer"})


def review_summary(review: ReviewRecord) -> dict[str, object]:
    return {
        "review_id": review.id,
        "order_id": review.order_external_id,
        "status": review.status,
        "ai_status": review.ai_status,
        "created_at": review.created_at,
        "decided_at": review.decided_at,
        "flag_codes": [flag["code"] for flag in review.flags if "code" in flag],
        "suggested_action": (review.ai_result or {}).get("suggested_action"),
        "risk_level": (review.ai_result or {}).get("risk_level"),
    }


def _not_written(error: str) -> dict[str, object]:
    """`missing`: the shop has no such order any more, so there is nothing to retry."""
    return {"state": "missing" if NO_ORDER in error else "failed", "error": error[:300]}


def woo_note_state(review: ReviewRecord, store: object) -> dict[str, object]:
    """Where the decision's private WooCommerce order note is: written, pending, failed, missing,
    from_shop, or off."""
    if review.woo_note_id is not None:
        return {"state": "written", "note_id": review.woo_note_id, "written_at": review.woo_note_at}
    if review.status == "pending":
        return {"state": "not_decided"}
    if review.decided_by == SHOP:
        return {"state": "from_shop"}  # decided in WooCommerce, so there is nothing to send back
    lookup = getattr(store, "get_job_by_dedupe_key", None)
    job = lookup(note_dedupe_key(review.id)) if callable(lookup) else None
    if job is None:  # decided while WOO_NOTES_* was not set
        return {"state": "off"}
    if job.status == "dead":
        return _not_written(job.last_error or "")
    return {"state": "pending", "attempts": job.attempts, "last_error": (job.last_error or "")[:300] or None}


def woo_hold_state(review: ReviewRecord, store: object) -> dict[str, object]:
    """Whether the flagged order waits in WooCommerce too: held, pending, failed, missing, or off."""
    lookup = getattr(store, "get_job_by_dedupe_key", None)
    job = lookup(hold_dedupe_key(review.id)) if callable(lookup) else None
    if job is None:
        return {"state": "off"}
    if job.status == "dead":
        return _not_written(job.last_error or "")
    return {"state": "held" if job.status == "done" else "pending"}


# <timestamp>-<suite>-<mode>.json, e.g. 20261209T164357Z-orders-live.json or ...-tools-live-subset-partial.json
EVAL_REPORT = re.compile(r"^(\d{8}T\d{6,12}Z)-(orders|triage|tools)-([a-z0-9-]{1,40})\.json$")
MAX_ID = 2**63 - 1


def order_summary(order: StoredOrder, review: tuple[int, str] | None = None) -> dict[str, object]:
    """List view of an order: products and routing facts. No customer block, no customer note."""
    flags = order.extra.get("flags") or []
    lines = order.data.get("lines") or []
    return {
        "order_id": order.external_id,
        "status": order.status,
        "currency": order.currency,
        "total": order.total,
        "billing_country": order.data.get("billing_country"),
        "shipping_country": order.data.get("shipping_country"),
        "route": order.extra.get("route"),
        "needs_review": bool(order.extra.get("needs_review")),
        "flags": [flag["code"] for flag in flags if isinstance(flag, dict) and "code" in flag],
        "modified_at": order.modified_at,
        "created_at": order.data.get("created_at"),
        "items": [{"name": line["name"], "quantity": line["quantity"]} for line in lines[:4]],
        "more_items": max(0, len(lines) - 4),
        "review": {"id": review[0], "status": review[1]} if review else None,
    }


# What the rules look at, in the order a person would.
CHECKS = (FlagCode.NAME_CHECK, FlagCode.ADDRESS_CHECK, FlagCode.COUNTRY_MISMATCH, FlagCode.HIGH_VALUE,
          FlagCode.BULK_QUANTITY, FlagCode.TOTAL_MISMATCH)


def order_people(order: StoredOrder) -> dict[str, object]:
    """Who ordered and where the parcel goes: for the person who checks the order."""
    customer = order.data.get("customer") or {}
    return {
        "customer": {key: customer.get(key) or "" for key in ("name", "email", "phone", "billing_address",
                                                               "shipping_address")},
        "delivery": order.data.get("delivery"),
        "customer_note": str(order.data.get("customer_note") or "")[:2000],
    }


def order_detail(order: StoredOrder, review: ReviewRecord | None, store: object) -> dict[str, object]:
    flags = {flag["code"]: flag.get("detail", "") for flag in order.extra.get("flags") or []}
    parcel = order.data.get("delivery") is not None
    checked = [code for code in CHECKS if parcel or code not in (FlagCode.NAME_CHECK, FlagCode.ADDRESS_CHECK)]
    money = ("lines_total", "shipping_total", "fees_total", "tax_total", "discount_total")
    return {
        **order_summary(order, (review.id, review.status) if review else None),
        **order_people(order),
        "number": order.data.get("number"),
        "payment_method": order.data.get("payment_method"),
        **{key: order.data.get(key) for key in money},
        "lines": [{key: line.get(key) for key in ("name", "sku", "quantity", "unit_price", "line_total")}
                  for line in order.data.get("lines") or []],
        "checks": [{"code": code.value, "ok": code.value not in flags, "detail": flags.get(code.value, "")}
                   for code in checked],
        "decision": {"status": review.status, "by": review.decided_by, "reason": review.decision_reason,
                     "at": review.decided_at, "flags": review.flags,
                     "woo_hold": woo_hold_state(review, store),
                     "woo_note": woo_note_state(review, store)} if review else None,
    }


def ticket_summary(ticket: TicketRecord) -> dict[str, object]:
    """The triage, the draft and whether a person has answered. The customer's own text is on the message's page."""
    triage = ticket.triage or {}
    return {
        "ticket_id": ticket.id,
        "order_id": ticket.order_external_id,
        "subject": ticket.subject,
        "status": ticket.status,
        "language": triage.get("language"),
        "category": triage.get("category"),
        "priority": triage.get("priority"),
        "summary": triage.get("summary"),
        "suspicious_content": triage.get("suspicious_content"),
        "draft_reply": triage.get("draft_reply"),
        **({"policy_source": triage["policy_source"]} if triage.get("policy_source") else {}),
        "warnings": triage.get("warnings") or [],
        "error": ticket.triage_error,
        "customer_name": ticket.customer_name,
        "created_at": ticket.created_at,
        "answered_at": ticket.replied_at,
        "answered_by": ticket.replied_by,
        "reply_sent": ticket.reply_sent,
    }


def ticket_detail(ticket: TicketRecord, order: StoredOrder | None) -> dict[str, object]:
    """The whole message. Its sender comes from the message, or from the order that it names."""
    customer = (order.data.get("customer") or {}) if order else {}
    return {
        **ticket_summary(ticket),
        "body": ticket.body,
        "reply": ticket.reply,
        "customer_name": ticket.customer_name or customer.get("name") or "",
        "customer_email": ticket.customer_email or customer.get("email") or "",
        "order": order_summary(order) if order else None,
    }


def latest_eval_reports(folder: FilePath) -> list[dict[str, object]]:
    """The newest report per suite and mode. Names sort by time; unreadable files are skipped, not fatal."""
    latest: dict[tuple[str, str], dict[str, object]] = {}
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        match = EVAL_REPORT.match(path.name)
        if match is None:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        summary = data.get("summary", data) if isinstance(data, dict) else None
        if not isinstance(summary, dict):
            continue
        metrics = {key: value for key, value in summary.items()
                   if value is None or isinstance(value, (bool, int, float, str))}
        latest[(match[2], match[3])] = {"suite": match[2], "mode": match[3], "file": path.name, "metrics": metrics}
    return [latest[key] for key in sorted(latest)]


class StopIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=5, max_length=1000)


class ReplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=5000)
    sent: bool = False  # whether an e-mail left with this text


class ReviewDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]
    reason: str = Field(max_length=1000)


def create_app(settings: Settings | None = None, store: Store | None = None) -> FastAPI:
    if settings is None:
        load_dotenv()
        settings = Settings.from_env()
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Runs once at startup (before yield) and once at shutdown (after yield).
        # Fail fast here: a missing secret should stop the server, not surface on the first webhook.
        settings.require("woo_webhook_secret")
        if store is not None:  # tests inject an InMemoryStore
            app.state.store = store
            yield
        else:
            settings.require("database_url")
            from commerceflow.store.postgres import PostgresStore  # only the real server needs psycopg

            pg = PostgresStore(settings.database_url)
            app.state.store = pg
            try:
                yield
            finally:
                pg.close()  # return every connection to PostgreSQL on shutdown

    app = FastAPI(title="CommerceFlow AI", version=__version__, lifespan=lifespan)
    app.state.settings = settings

    @app.get("/health")
    def health() -> dict[str, str]:
        """Liveness: the process is up. The Docker HEALTHCHECK uses this."""
        return {"status": "ok", "version": __version__}

    @app.get("/health/ready")
    def ready(request: Request) -> JSONResponse:
        """Readiness: we can actually do work, i.e. the database answers."""
        try:
            request.app.state.store.ping()
        except Exception as exc:  # report, don't crash
            return JSONResponse({"status": "unavailable", "error": type(exc).__name__}, status_code=503)
        return JSONResponse({"status": "ready"})

    @app.post("/webhooks/woocommerce")
    async def woocommerce_webhook(request: Request) -> JSONResponse:
        body = await request.body()  # raw bytes: the signature is computed over exactly these
        # The pipeline is synchronous (psycopg, locks). Run it in a worker thread so it doesn't block the event loop.
        result = await run_in_threadpool(
            ingest_woocommerce_webhook,
            request.app.state.store,
            settings.woo_webhook_secret,
            body,
            dict(request.headers),
        )
        log.info("webhook %s order=%s event=%s %s", result.status, result.order_id, result.event_id, result.detail)
        content: dict[str, object] = {"status": result.status.value}
        if result.event_id:
            content["event_id"] = result.event_id
        return JSONResponse(content, status_code=STATUS_CODES[result.status])

    @app.post("/tickets", status_code=202)
    def create_ticket(ticket: TicketIn, request: Request) -> dict[str, object]:
        if not settings.tickets_api_key or settings.llm_provider == "fake":
            raise HTTPException(status_code=503, detail="Ticket triage unavailable")
        supplied = request.headers.get("authorization", "")
        expected = f"Bearer {settings.tickets_api_key}"
        if not hmac.compare_digest(supplied.encode(), expected.encode()):
            raise HTTPException(status_code=401, detail="Invalid ticket credentials",
                                headers={"WWW-Authenticate": "Bearer"})
        ticket_id = request.app.state.store.add_ticket(
            ticket.subject, ticket.body, ticket.order_id, customer_name=ticket.customer_name,
            customer_email=ticket.customer_email)
        return {"ticket_id": ticket_id, "status": "new"}

    @app.get("/api/reviews")
    def list_dashboard_reviews(
        request: Request,
        status: Literal["pending", "approved", "rejected"] | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        after_id: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
    ) -> dict[str, object]:
        require_dashboard(request)
        review_store: Store = request.app.state.store
        records = review_store.list_reviews(status=status, limit=limit + 1, after_id=after_id)
        page = records[:limit]
        items = []
        for review in page:
            order = review_store.get_order(review.order_external_id)
            items.append({**review_summary(review), **({"currency": order.currency, "total": order.total,
                                                        "paid": order.status in ("processing", "on-hold")}
                                                       if order else {})})
        return {
            "items": items,
            "next_after_id": page[-1].id if len(records) > limit else None,
        }

    @app.get("/api/reviews/{review_id}")
    def get_dashboard_review(
        review_id: Annotated[int, Path(gt=0, le=2**63 - 1)],
        request: Request,
    ) -> dict[str, object]:
        require_dashboard(request)
        review_store: Store = request.app.state.store
        review = review_store.get_review(review_id)
        if review is None:
            raise HTTPException(status_code=404, detail="Review not found")
        order = review_store.get_order(review.order_external_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")

        return {
            **review_summary(review),
            "flags": review.flags,
            "ai_result": review.ai_result,
            "decided_by": review.decided_by,
            "decision_reason": review.decision_reason,
            "woo_note": woo_note_state(review, review_store),
            "woo_hold": woo_hold_state(review, review_store),
            "order": {
                "status": order.status,
                "currency": order.currency,
                "total": order.total,
                "billing_country": order.data.get("billing_country"),
                "shipping_country": order.data.get("shipping_country"),
                **order_people(order),
            },
        }

    @app.post("/api/reviews/{review_id}/decision")
    def create_review_decision(
        review_id: Annotated[int, Path(gt=0, le=2**63 - 1)],
        body: ReviewDecisionIn,
        request: Request,
    ) -> JSONResponse:
        require_dashboard(request)

        decision_store = request.app.state.store
        if not callable(getattr(decision_store, "decide_review", None)):
            raise HTTPException(status_code=503, detail="Review decisions unavailable")

        reviewer = request.headers.get("x-reviewer", "")
        request_id = uuid4().hex
        headers = {"X-Request-ID": request_id}
        try:
            review = decide(decision_store, review_id, body.decision, reviewer, body.reason, request_id,
                            write_to_woo=request.app.state.settings.woo_notes_enabled)
        except DecisionError as exc:
            raise HTTPException(status_code=422, detail=str(exc), headers=headers) from exc
        except ReviewConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc), headers=headers) from exc

        return JSONResponse({"review_id": review.id, "status": review.status}, headers=headers)

    @app.get("/api/audit")
    def list_dashboard_audit(
        request: Request,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        before_id: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
    ) -> dict[str, object]:
        require_dashboard(request)
        list_audit = getattr(request.app.state.store, "list_review_audit", None)
        if not callable(list_audit):
            raise HTTPException(status_code=503, detail="Audit history unavailable")

        rows = list_audit(before_id=before_id, limit=limit + 1)
        items = rows[:limit]
        return {
            "items": items,
            "next_before_id": items[-1]["id"] if len(rows) > limit else None,
        }

    @app.get("/api/orders")
    def list_dashboard_orders(
        request: Request,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        before_id: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None,
    ) -> dict[str, object]:
        require_dashboard(request)
        store: Store = request.app.state.store
        orders = store.list_orders(before_id=before_id, limit=limit + 1)
        page = orders[:limit]
        reviews = store.latest_reviews([order.external_id for order in page])
        return {
            "items": [order_summary(order, reviews.get(order.external_id)) for order in page],
            "next_before_id": page[-1].external_id if len(orders) > limit else None,
        }

    @app.get("/api/orders/{order_id}")
    def get_dashboard_order(order_id: Annotated[int, Path(gt=0, le=MAX_ID)], request: Request) -> dict[str, object]:
        require_dashboard(request)
        store: Store = request.app.state.store
        order = store.get_order(order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")
        newest = store.latest_reviews([order_id]).get(order_id)
        return order_detail(order, store.get_review(newest[0]) if newest else None, store)

    @app.post("/api/orders/{order_id}/stop")
    def stop_dashboard_order(order_id: Annotated[int, Path(gt=0, le=MAX_ID)], body: StopIn,
                             request: Request) -> dict[str, object]:
        """A person saw something that the rules did not: the order waits for a decision, in the shop too."""
        require_dashboard(request)
        config: Settings = request.app.state.settings
        review_id = stop_order(request.app.state.store, order_id, body.reason,
                               hold_in_shop=config.woo_notes_enabled and config.woo_hold_flagged)
        if review_id is None:
            raise HTTPException(status_code=409, detail="Only an order that has not been sent can be stopped")
        return {"review_id": review_id, "status": "pending"}

    @app.post("/api/orders/sync")
    def sync_decisions(request: Request) -> dict[str, int]:
        """Sends the decisions again that did not reach WooCommerce, for example because it was switched off."""
        require_dashboard(request)
        store: Store = request.app.state.store
        return {"queued": sum(store.requeue_dead_jobs(kind) for kind in (NOTE_JOB, HOLD_JOB))}

    @app.get("/api/pulse")
    def pulse(request: Request) -> dict[str, object]:
        require_dashboard(request)
        return dict(request.app.state.store.pulse())

    @app.get("/api/tickets/waiting")
    def count_waiting_tickets(request: Request) -> dict[str, int]:
        require_dashboard(request)
        return {"waiting": request.app.state.store.count_waiting_tickets()}

    @app.get("/api/tickets/{ticket_id}")
    def get_dashboard_ticket(ticket_id: Annotated[int, Path(gt=0, le=MAX_ID)], request: Request) -> dict[str, object]:
        require_dashboard(request)
        store: Store = request.app.state.store
        ticket = store.get_ticket(ticket_id)
        if ticket is None:
            raise HTTPException(status_code=404, detail="Message not found")
        return ticket_detail(ticket, store.get_order(ticket.order_external_id) if ticket.order_external_id else None)

    @app.post("/api/tickets")
    def add_dashboard_ticket(ticket: TicketIn, request: Request) -> dict[str, object]:
        require_dashboard(request)
        ticket_id = request.app.state.store.add_ticket(
            ticket.subject, ticket.body, ticket.order_id, customer_name=ticket.customer_name,
            customer_email=ticket.customer_email)
        return {"ticket_id": ticket_id, "status": "new"}

    @app.post("/api/tickets/{ticket_id}/reply")
    def reply_dashboard_ticket(ticket_id: Annotated[int, Path(gt=0, le=MAX_ID)], body: ReplyIn,
                               request: Request) -> dict[str, object]:
        require_dashboard(request)
        by = request.headers.get("x-reviewer", "").strip()[:120]
        if not by or not body.text.strip():
            raise HTTPException(status_code=422, detail="An answer needs a text and an author")
        ticket = request.app.state.store.reply_ticket(ticket_id, body.text.strip(), by, body.sent)
        if ticket is None:
            raise HTTPException(status_code=409, detail="This message is already answered")
        return ticket_summary(ticket)

    @app.get("/api/tickets")
    def list_dashboard_tickets(
        request: Request,
        status: Literal["new", "triaged", "failed"] | None = None,
        answered: bool | None = None,
        names: bool = False,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        before_id: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None,
    ) -> dict[str, object]:
        require_dashboard(request)
        tickets = request.app.state.store.list_tickets(status=status, answered=answered, before_id=before_id,
                                                         limit=limit + 1)
        page = tickets[:limit]
        items = [ticket_summary(ticket) for ticket in page]
        if names:  # the sender of a message about an order is the customer of that order
            for ticket, item in zip(page, items, strict=True):
                if not ticket.customer_name and ticket.order_external_id:
                    order = request.app.state.store.get_order(ticket.order_external_id)
                    item["customer_name"] = ((order.data.get("customer") or {}).get("name") or "") if order else ""
        return {
            "items": items,
            "next_before_id": page[-1].id if len(tickets) > limit else None,
        }

    @app.get("/api/executions")
    def list_dashboard_executions(
        request: Request,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
    ) -> dict[str, object]:
        require_dashboard(request)
        execution_store: Store = request.app.state.store
        return {
            "jobs": [
                {"job_id": job.id, "kind": job.kind, "status": job.status, "attempts": job.attempts,
                 "max_attempts": job.max_attempts, "last_error": job.last_error, "created_at": job.created_at}
                for job in execution_store.list_jobs(limit=limit)
            ],
            "attempts": [
                {"execution_id": run.id, "job_id": run.job_id, "attempt": run.attempt, "outcome": run.outcome,
                 "duration_ms": run.duration_ms, "error": run.error, "finished_at": run.finished_at}
                for run in execution_store.list_executions(limit=limit)
            ],
            "llm_calls": [
                {"call_id": call.id, "purpose": call.purpose, "provider": call.provider, "model": call.model,
                 "outcome": call.outcome, "latency_ms": call.latency_ms, "input_tokens": call.input_tokens,
                 "output_tokens": call.output_tokens,
                 "cost_estimate": None if call.cost_estimate is None else str(call.cost_estimate),
                 "created_at": call.created_at}
                for call in execution_store.list_llm_calls(limit=limit)
            ],
        }

    @app.get("/api/evals/latest")
    def list_latest_evals(request: Request) -> dict[str, object]:
        require_dashboard(request)
        return {"items": latest_eval_reports(FilePath(settings.eval_results_dir))}

    @app.get("/api/stats")
    def get_dashboard_stats(request: Request) -> dict[str, object]:
        require_dashboard(request)
        get_counts = getattr(request.app.state.store, "review_agreement_counts", None)
        if not callable(get_counts):
            raise HTTPException(status_code=503, detail="Review statistics unavailable")

        decisions, comparable, agreed = get_counts()
        return {
            "decision_count": decisions,
            "comparable_count": comparable,
            "agreed_count": agreed,
            "agreement_rate": agreed / comparable if comparable else None,
        }

    return app


app = create_app()
