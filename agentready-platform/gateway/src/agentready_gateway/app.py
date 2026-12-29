"""HTTP API for the console. Every module call is checked against the caller's store membership first."""

from __future__ import annotations

import asyncio
import csv
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Path, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response
from psycopg import DataError
from pydantic import BaseModel, ConfigDict, Field

from . import (
    __version__,
    accounting_pages,
    adviser,
    ai,
    automation,
    billing,
    campaign,
    connector,
    contribution,
    insights,
    links,
    messages,
    numbers,
    package,
    people,
    plans,
    readiness,
    scenarios,
    testshop,
    tools,
    wordpress,
)
from . import chat as questions
from .common import (
    MAX_ID,
    BodyLimit,
    Connector,
    Problem,
    SharedThrottle,
    StoreId,
    Throttle,
    User,
    client_place,
    db,
    session_token,
    store_of,
)
from .config import Settings
from .db import Platform
from .passwords import DUMMY_HASH, Busy, verify_password
from .upstream import CommerceFlow, KnowledgeCore, UpstreamError
from .workspace import EVERYONE, assistant_of
from .workspace import STAFF as OPERATIONS
from .workspace import router as workspace

log = logging.getLogger("agentready.gateway")
DECIDERS = ("owner", "operator")
KNOWLEDGE_ROLE = {"owner": "staff", "operator": "staff", "support_agent": "support_agent"}
SCAN_INTERVAL = timedelta(minutes=1)


Token = Annotated[str, Depends(session_token)]


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["approve", "reject"]
    reason: str = Field(min_length=5, max_length=1000)


class StopIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=5, max_length=1000)


class ReplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=2, max_length=5000)


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=2000)
    language: Literal["en", "de", "pl", "tr"] = "en"
    view: Literal["team", "customer"] = "team"


class ProspectIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    url: str = Field(min_length=4, max_length=2048)


class ChatInput(insights.InsightInput):
    question: str = Field(min_length=1, max_length=600, pattern=r"\S")


class AuthorizeIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    domain: str = Field(min_length=4, max_length=253)
    authorized_by: str = Field(min_length=2, max_length=200)
    confirmed: Literal[True]


def create_app(settings: Settings | None = None, platform: Platform | None = None, *,
               commerceflow: dict[str, CommerceFlow] | None = None,
               knowledgecore: KnowledgeCore | None = None,
               scanner: Any = None, assistant: ai.Assistant | None = None,
               stripe: billing.Stripe | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        owned = []
        if platform is None:
            app.state.platform = Platform(settings.require_database())
            owned.append(app.state.platform)
        else:
            app.state.platform = platform
        if commerceflow is None:
            app.state.commerceflow = {name: CommerceFlow(instance, timeout=settings.upstream_timeout_s)
                                      for name, instance in settings.commerceflow.items()}
            owned.extend(app.state.commerceflow.values())
        else:
            app.state.commerceflow = commerceflow
        if knowledgecore is None and settings.knowledgecore_url and settings.knowledgecore_jwt_secret:
            app.state.knowledgecore = KnowledgeCore(settings.knowledgecore_url, settings.knowledgecore_jwt_secret,
                                                    timeout=settings.knowledge_timeout_s)
            owned.append(app.state.knowledgecore)
        else:
            app.state.knowledgecore = knowledgecore
        app.state.stripe = stripe or billing.Stripe.from_env(os.environ)
        if stripe is None and app.state.stripe:
            owned.append(app.state.stripe)
        app.state.assistant = assistant or ai.Assistant.from_env(app.state.platform, os.environ)
        task = asyncio.create_task(automation.scheduler()) if platform is None else None
        try:
            yield
        finally:
            if task:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            for item in owned:
                item.close()

    # No public description of the API: the console and the store plugin are its only callers.
    app = FastAPI(title="AgentReady gateway", version=__version__, lifespan=lifespan, openapi_url=None)
    app.add_middleware(BodyLimit)
    app.state.ai_limit = Throttle(limit=20, window=60)
    app.state.mailer, app.state.signup, app.state.sales_email = settings.mailer, settings.signup, settings.sales_email

    def shared(name: str, limit: int, window: float = 900.0) -> SharedThrottle:
        return SharedThrottle(lambda: app.state.platform, name, limit, window)

    app.state.password_limit = shared("password", 5)
    app.state.open_by_place = shared("open", 30)
    app.state.mail_by_address, app.state.mail_by_place = shared("mail", 3, 3600), shared("mail_place", 20, 3600)
    app.state.session_hours = settings.session_hours
    for router in (workspace, tools.router, accounting_pages.router, adviser.router, wordpress.router, numbers.router,
                   people.router, links.router, billing.router):
        app.include_router(router)
    # One person from one place, one place for all accounts, and one account from all places. The last one is higher, so
    # that a stranger cannot easily lock the owner out by guessing.
    by_pair, by_place, by_account = shared("pair", 5), shared("place", 30), shared("account", 50)
    prospects = Throttle(limit=10, window=60)

    @app.middleware("http")
    async def private_responses(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.exception_handler(Problem)
    async def problem(request: Request, exc: Problem) -> JSONResponse:
        return JSONResponse({"code": exc.code, "message": exc.message}, status_code=exc.status,
                            headers={"WWW-Authenticate": "Bearer"} if exc.status == 401 else None)

    @app.exception_handler(UpstreamError)
    async def upstream(request: Request, exc: UpstreamError) -> JSONResponse:
        return JSONResponse({"code": exc.code, "message": exc.message}, status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse({"code": "invalid_request", "message": "Check the request fields."}, status_code=422)

    @app.exception_handler(DataError)
    async def unusable(request: Request, exc: DataError) -> JSONResponse:
        """Text or a number that PostgreSQL cannot store, for example a zero byte."""
        return JSONResponse({"code": "invalid_request", "message": "Check the request fields."}, status_code=422)

    @app.exception_handler(Busy)
    async def busy(request: Request, exc: Busy) -> JSONResponse:
        return await problem(request, Problem(503, "busy", "The platform is busy. Try again in a moment."))

    # --- the modules behind one store -----------------------------------------------------------------------

    def orders_api(request: Request, store: dict[str, Any]) -> CommerceFlow:
        instance = store["commerceflow_instance"]
        client = request.app.state.commerceflow.get(instance) if instance else None
        if client is None:
            raise Problem(409, "not_connected", "Order operations are not connected for this store yet.")
        return client

    def knowledge_api(request: Request, store: dict[str, Any]) -> KnowledgeCore:
        client = request.app.state.knowledgecore
        if client is None or not store["knowledge_tenant"]:
            raise Problem(409, "not_connected", "The knowledge base is not connected for this store yet.")
        return client

    def describe(request: Request, store: dict[str, Any]) -> dict[str, Any]:
        authorized = store["readiness_authorized_at"]
        return {
            "id": store["id"], "organization_id": store["organization_id"], "name": store["name"],
            "currency": store["currency"], "domain": store["domain"], "role": store.get("role"), "kind": store["kind"],
            "capabilities": {
                "orders": bool(store["commerceflow_instance"]
                               and store["commerceflow_instance"] in request.app.state.commerceflow),
                "knowledge": bool(store["knowledge_tenant"] and request.app.state.knowledgecore is not None),
                "readiness": True, "ai": assistant_of(request).on(store["id"]),
            },
            "readiness_authorization": None if authorized is None else {
                "by": store["readiness_authorized_by"], "at": authorized},
        }

    # --- health and sign-in ---------------------------------------------------------------------------------

    @app.get("/health")
    def health(request: Request) -> JSONResponse:
        try:
            db(request).ping()
        except Exception as exc:  # report, never crash
            return JSONResponse({"status": "unavailable", "error": type(exc).__name__}, status_code=503)
        return JSONResponse({"status": "ok", "version": __version__})

    @app.post("/auth/login")
    def login(body: LoginIn, request: Request) -> dict[str, Any]:
        key = body.email.lower()
        place = client_place(request)
        limits = ((by_pair, f"{key} {place}"), (by_place, place), (by_account, key))
        if any(limit.blocked(name) for limit, name in limits):
            raise Problem(429, "too_many_attempts", "Too many failed sign-ins. Try again in 15 minutes.")
        user = db(request).user_by_email(key)
        valid = verify_password(body.password, user["password_hash"] if user else DUMMY_HASH)
        if user is None or not valid or user["disabled_at"] is not None:
            for limit, name in limits:
                limit.fail(name)
            db(request).record("auth.login_failed", user_id=user["id"] if user else None)
            raise Problem(401, "invalid_credentials", "The e-mail address or password is not correct.")
        by_pair.reset(f"{key} {place}")
        by_account.reset(key)
        token, expires = db(request).create_session(user["id"], settings.session_hours)
        db(request).record("auth.login", user_id=user["id"])
        return {"token": token, "expires_at": expires}

    @app.post("/auth/logout")
    def logout(request: Request, token: Token) -> dict[str, str]:
        db(request).revoke_session(token)
        return {"status": "signed_out"}

    @app.get("/me")
    def me(request: Request, user: User) -> dict[str, Any]:
        orgs = db(request).memberships(user["id"])
        return {
            "user": user,
            "organizations": [
                {"id": org["id"], "name": org["name"], "role": org["role"],
                 "plan": {"name": org["plan"], "state": plans.state(org), "until": org["plan_until"],
                          "shops": plans.shop_limit(org)},
                 "stores": [describe(request, {**store, "role": org["role"]}) for store in org["stores"]]}
                for org in orgs
            ],
        }

    # --- overview -------------------------------------------------------------------------------------------

    @app.get("/stores/{store_id}/v1/scenarios")
    def scenario_fields(store_id: StoreId, request: Request, user: User) -> dict:
        store = store_of(request, user, store_id, ("owner",))
        return {"transfer_fields": scenarios.TRANSFER_FIELDS, "requires_explicit_start": True,
                "store_permitted": store["currency"] == "PLN" and scenarios.permitted(store_id)}

    @app.post("/stores/{store_id}/v1/scenarios")
    async def scenario_preview(store_id: StoreId, body: scenarios.Preview, request: Request, user: User) -> dict:
        store = store_of(request, user, store_id, ("owner",))
        if store["currency"] != body.currency:
            raise Problem(422, "unsupported_currency", "Scenario previews require a PLN store.")
        try:
            return await scenarios.preview(store_id, body)
        except scenarios.Conflict:
            raise Problem(409, "run_conflict", "Use a new run ID for a different basket.") from None

    @app.post("/stores/{store_id}/insights/v1/campaign-stress")
    def campaign_stress(store_id: StoreId, body: insights.StressInput, request: Request, user: User,
                        offset: Annotated[int, Query(ge=0, le=500)] = 0,
                        limit: Annotated[int, Query(ge=1, le=25)] = 10) -> dict:
        store = store_of(request, user, store_id, ("owner",))
        if store["currency"] != "PLN":
            raise Problem(422, "unsupported_currency", "Campaign tests require a PLN store.")
        return insights.stress_test(body, offset, limit)

    @app.put("/stores/{store_id}/insights/v1/catalog/daily")
    def catalog_day(store_id: StoreId, body: insights.CatalogDay, request: Request,
                    user: Connector) -> dict:
        store = store_of(request, user, store_id, ("owner",))
        if "x-agentready-catalog" in request.headers and body.source != "snapshot":
            raise Problem(422, "invalid_source", "Connectors can only submit observed prices.")
        if store["currency"] != body.currency:
            raise Problem(422, "unsupported_currency", "Daily prices require a PLN store.")
        try:
            accepted = automation.record_catalog(store_id, body)
        except (OSError, ValueError) as exc:
            log.warning("Catalog write unavailable: %s", type(exc).__name__)
            raise Problem(503, "catalog_unavailable", "Retry the same snapshot later.") from None
        if not accepted:
            raise Problem(409, "catalog_conflict", "This date already has a different snapshot.")
        return {"day": body.day, "items": len(body.items)}

    @app.post("/stores/{store_id}/insights/v1/catalog/check")
    def catalog_check(store_id: StoreId, body: connector.CatalogCheck, request: Request, user: User) -> dict:
        store = store_of(request, user, store_id, ("owner",))
        if store["kind"] == "test":
            return connector.check_catalog(body, testshop.catalog(db(request).test_products(store_id)))
        try:
            # A store east of UTC may already have sent tomorrow's date: read that day, today and 30 more.
            days = automation.catalog_days(store_id, datetime.now(UTC).date() + timedelta(days=1), 32)
        except (OSError, ValueError) as exc:
            log.warning("Catalog read unavailable: %s", type(exc).__name__)
            raise Problem(503, "catalog_unavailable", "Check the catalog and retry.") from None
        return connector.check_catalog(body, days)

    @app.get("/connector/plugin")
    def connector_plugin(user: User) -> Response:
        made = package.plugin()
        if made is None:
            raise Problem(404, "no_plugin", "The plugin is missing on this server. Tell the person who runs it.")
        version, body = made
        return Response(body, media_type="application/zip", headers={
            "Content-Disposition": f'attachment; filename="agentready-connector-{version}.zip"'})

    @app.get("/stores/{store_id}/connector")
    def connector_state(store_id: StoreId, request: Request, user: User) -> dict:
        store_of(request, user, store_id, ("owner",))
        return db(request).connector_status(store_id)

    @app.post("/stores/{store_id}/connector/key", status_code=201)
    def connector_key(store_id: StoreId, request: Request, user: User) -> dict:
        store = store_of(request, user, store_id, ("owner",))
        if store["currency"] != "PLN":
            raise Problem(422, "unsupported_currency", "The connector requires a PLN store.")
        if store["kind"] == "test":
            raise Problem(409, "test_shop", "A test shop has no WooCommerce connection. Add a WooCommerce store.")
        key = db(request).create_connector_key(store_id, user["id"])
        db(request).record("connector.key_created", user_id=user["id"], store_id=store_id,
                           organization_id=store["organization_id"])
        url = os.getenv("AR_PUBLIC_API_URL", "").rstrip("/")
        return {"store_id": store_id, "key": key, "url": url,
                "code": connector.code(url, store_id, key) if url.startswith("https://") else None}

    @app.delete("/stores/{store_id}/connector/key")
    def connector_key_revoke(store_id: StoreId, request: Request, user: User) -> dict:
        store = store_of(request, user, store_id, ("owner",))
        db(request).revoke_connector_key(store_id)
        db(request).record("connector.key_revoked", user_id=user["id"], store_id=store_id,
                           organization_id=store["organization_id"])
        return {"status": "revoked"}

    @app.put("/stores/{store_id}/insights/v1/orders")
    def store_orders(store_id: StoreId, body: connector.OrderBatch, request: Request, user: Connector) -> dict:
        store = store_of(request, user, store_id, ("owner",))
        if store["currency"] != body.currency:
            raise Problem(422, "unsupported_currency", "Order sync requires a PLN store.")
        db(request).save_orders(store_id, [order.model_dump(mode="json") for order in body.orders], body.removed,
                                connector.oldest_kept())
        return {"orders": len(body.orders), "removed": len(body.removed)}

    @app.delete("/stores/{store_id}/insights/v1/orders")
    def forget_orders(store_id: StoreId, request: Request, user: Connector) -> dict:
        store = store_of(request, user, store_id, ("owner",))
        deleted = db(request).delete_orders(store_id)
        db(request).record("connector.orders_deleted", user_id=user["id"], store_id=store_id,
                           organization_id=store["organization_id"], details={"orders": deleted})
        return {"deleted": deleted}

    @app.post("/stores/{store_id}/insights/v1/orders/report")
    def orders_report(store_id: StoreId, body: connector.ReportInput, request: Request, user: User) -> dict:
        store = store_of(request, user, store_id, ("owner",))
        if store["currency"] != "PLN":
            raise Problem(422, "unsupported_currency", "Profit reports require a PLN store.")
        since = datetime.now(UTC) - timedelta(days=body.days)
        payloads = db(request).recent_orders(store_id, since, connector.REPORT_ORDERS + 1)
        costs = connector.OrderCosts.model_validate(db(request).order_costs(store_id))
        report = connector.report(payloads[:connector.REPORT_ORDERS], costs, db(request).cost_history(store_id))
        return {**report, "days": body.days, "more_orders": len(payloads) > connector.REPORT_ORDERS}

    @app.get("/stores/{store_id}/costs")
    def saved_costs(store_id: StoreId, request: Request, user: User) -> dict:
        store_of(request, user, store_id, ("owner",))
        latest = {row["sku"]: row for row in db(request).cost_history(store_id)}  # oldest first: the last one wins
        return {"order_costs": db(request).order_costs(store_id), "products": list(latest.values())}

    @app.put("/stores/{store_id}/costs")
    def save_costs(store_id: StoreId, body: connector.CostsInput, request: Request, user: User) -> dict:
        store = store_of(request, user, store_id, ("owner",))
        if store["currency"] != "PLN":
            raise Problem(422, "unsupported_currency", "Costs require a PLN store.")
        changed = db(request).save_costs(
            store_id, user["id"], order_costs=body.order_costs.model_dump() if body.order_costs else None,
            products=body.products, labels=body.labels, correct_past=body.correct_past)
        if changed:
            db(request).record("costs.saved", user_id=user["id"], store_id=store_id,
                               organization_id=store["organization_id"],
                               details={"products": changed, "correct_past": body.correct_past})
        return {"changed": changed}

    @app.post("/stores/{store_id}/insights/v1/campaign/safe-discount")
    def safe_discount(store_id: StoreId, body: campaign.SafeDiscountInput, request: Request, user: User) -> dict:
        store = store_of(request, user, store_id, ("owner",))
        if store["currency"] != "PLN":
            raise Problem(422, "unsupported_currency", "Discount limits require a PLN store.")
        return campaign.safe_discounts(body)

    @app.post("/stores/{store_id}/insights/v1/campaign/compare")
    def compare_campaign(store_id: StoreId, body: campaign.Plan, request: Request, user: User) -> dict:
        store = store_of(request, user, store_id, ("owner",))
        if store["currency"] != "PLN":
            raise Problem(422, "unsupported_currency", "Campaign comparison requires a PLN store.")
        try:
            return campaign.compare(body)
        except ValueError:
            raise Problem(422, "invalid_plan", "Check the orders and coupon amounts.") from None

    @app.post("/stores/{store_id}/insights/v1/coupons")
    def coupons(store_id: StoreId, body: insights.CouponInput, request: Request, user: User) -> dict:
        store = store_of(request, user, store_id, ("owner",))
        if store["currency"] != "PLN":
            raise Problem(422, "unsupported_currency", "Coupon previews require a PLN store.")
        if body.use_catalog:
            try:
                days = automation.catalog_days(store_id, body.as_of)
            except (OSError, ValueError) as exc:
                log.warning("Catalog read unavailable: %s", type(exc).__name__)
                raise Problem(503, "catalog_unavailable", "Check the catalog and retry.") from None
            return insights.catalog_preview(body, days)
        return insights.preview_coupons(body)

    @app.post("/stores/{store_id}/insights/v1/optimizer")
    def optimizer(store_id: StoreId, body: insights.OptimizerInput, request: Request, user: User,
                  offset: Annotated[int, Query(ge=0, le=500)] = 0,
                  limit: Annotated[int, Query(ge=1, le=25)] = 10) -> dict:
        store = store_of(request, user, store_id, ("owner",))
        if store["currency"] != "PLN":
            raise Problem(422, "unsupported_currency", "Discount optimization requires a PLN store.")
        return insights.optimize(body, offset, limit)

    @app.post("/stores/{store_id}/insights/v1/replay")
    def replay(store_id: StoreId, body: insights.ReplayInput, request: Request, user: User,
               offset: Annotated[int, Query(ge=0, le=5000)] = 0,
               limit: Annotated[int, Query(ge=1, le=100)] = 25) -> dict:
        store = store_of(request, user, store_id, ("owner",))
        if store["currency"] != "PLN":
            raise Problem(422, "unsupported_currency", "Replay requires a PLN store.")
        try:
            return insights.replay(body, store_id, offset, limit)
        except (csv.Error, ValueError, OverflowError):
            raise Problem(422, "invalid_replay", "Check the period, time zone, cost history and v2 CSV.") from None

    @app.post("/stores/{store_id}/insights/v1/contribution/csv")
    def csv_contribution(store_id: StoreId, body: insights.BatchInput, request: Request, user: User,
                         offset: Annotated[int, Query(ge=0, le=5000)] = 0,
                         limit: Annotated[int, Query(ge=1, le=100)] = 25) -> dict:
        store = store_of(request, user, store_id, ("owner",))
        try:
            return insights.batch_report(body.data, store["currency"], offset, limit, body.returns,
                                         body.cost_history)
        except csv.Error:
            raise Problem(422, "invalid_csv", "Check the CSV quoting and delimiters.") from None
        except ValueError as exc:
            raise Problem(422, "invalid_csv", str(exc)) from None

    @app.post("/stores/{store_id}/insights/v1/contribution")
    def order_contribution(store_id: StoreId, body: contribution.Order, request: Request, user: User) -> dict:
        store = store_of(request, user, store_id, ("owner",))
        try:
            return contribution.calculate(body, store["currency"])
        except ValueError as exc:
            raise Problem(422, "invalid_order", str(exc)) from None

    @app.post("/stores/{store_id}/insights")
    def store_insights(store_id: StoreId, body: insights.InsightInput, request: Request, user: User) -> dict:
        store = store_of(request, user, store_id, ("owner",))
        try:
            return insights.analyze(body, store["currency"])
        except csv.Error:
            raise Problem(422, "invalid_csv", "Check the CSV quoting and delimiters.") from None
        except ValueError as exc:
            raise Problem(422, "invalid_sample", str(exc)) from None

    chat_limit = Throttle(limit=10, window=60)

    @app.post("/stores/{store_id}/insights/chat")
    def chat(store_id: StoreId, body: ChatInput, request: Request, user: User) -> dict:
        report = store_insights(store_id, body, request, user)
        if not chat_limit.acquire(str(user["id"])):
            raise Problem(429, "chat_limit", "Wait a minute before asking again.")
        prompt = questions.understand(body.question)
        language = questions.language_of(body.question)
        if prompt and prompt not in questions.LOCAL_ONLY and assistant_of(request).on(store_id):
            try:
                metrics = {name: report[name] for name in questions.METRICS}
                return {"answer": ai.report_answer(assistant_of(request), store_id, prompt, metrics, language)}
            except ai.Unavailable as exc:
                log.warning("Chat uses the calculated answer: %s", exc.code)
        return {"answer": questions.answer(prompt, report, language), "source": "template"}

    @app.get("/stores/{store_id}/automation")
    def automation_status(store_id: StoreId, request: Request, user: User) -> dict:
        store_of(request, user, store_id, ("owner",))
        return {"watch": automation.load(automation.ROOT / f"{store_id}.json"),
                "shopper": automation.load(automation.QA / str(store_id) / "latest.json")}

    @app.put("/stores/{store_id}/watch")
    async def set_watch(store_id: StoreId, body: ProspectIn, request: Request, user: User) -> dict:
        await run_in_threadpool(store_of, request, user, store_id, ("owner",))
        path = automation.ROOT / f"{store_id}.json"
        source = readiness.homepage(body.url)
        if not source:
            raise Problem(422, "invalid_url", "Use a public HTTPS domain.")
        current = automation.load(path)
        if current.get("active") and current["source"] == source:
            return current
        key = str(user["id"])
        if not prospects.acquire(key):
            raise Problem(429, "review_limit", "Wait a minute before changing the watch.")
        watch = automation.schedule(current, source)
        automation.save(path, watch)
        return watch

    @app.delete("/stores/{store_id}/watch")
    async def pause_watch(store_id: StoreId, request: Request, user: User) -> dict:
        await run_in_threadpool(store_of, request, user, store_id, ("owner",))
        path = automation.ROOT / f"{store_id}.json"
        watch = automation.load(path)
        watch["active"] = False
        automation.save(path, watch)
        return watch

    @app.get("/stores/{store_id}/overview")
    def overview(store_id: StoreId, request: Request, user: User) -> dict[str, Any]:
        store = store_of(request, user, store_id, EVERYONE)
        result: dict[str, Any] = {"store": describe(request, store), "orders": None, "tickets": None,
                                  "knowledge": None, "readiness": None}
        caps = result["store"]["capabilities"]
        if caps["orders"]:
            api = orders_api(request, store)
            try:
                if store["role"] in OPERATIONS:
                    pending = api.request("GET", "/api/reviews", params={"status": "pending", "limit": 100})
                    stats = api.request("GET", "/api/stats")
                    result["orders"] = {"pending_reviews": len(pending["items"]),
                                        "more_pending": pending["next_after_id"] is not None, **stats}
                tickets = api.request("GET", "/api/tickets", params={"limit": 100})["items"]
                result["tickets"] = {
                    **api.request("GET", "/api/tickets/waiting"),
                    "total": len(tickets),
                    "triaged": sum(t["status"] == "triaged" for t in tickets),
                    "new": sum(t["status"] == "new" for t in tickets),
                    "failed": sum(t["status"] == "failed" for t in tickets),
                    "with_policy_source": sum(bool(t.get("policy_source")) for t in tickets),
                }
            except UpstreamError:
                result["orders_error"] = "CommerceFlow is not reachable right now."
        if caps["knowledge"]:
            status = request.app.state.knowledgecore.health()
            result["knowledge"] = {"tenant": store["knowledge_tenant"], "reachable": status is not None}
        if store["role"] in OPERATIONS:
            latest = db(request).reports(store_id, limit=1)
            if latest:
                report = latest[0]
                result["readiness"] = {"id": report["id"], "host": report["host"], "sample": report["sample"],
                                       "created_at": report["created_at"], "checks": report["checks"],
                                       **readiness.summary(report["checks"])}
        return result

    # --- orders and reviews (CommerceFlow) ------------------------------------------------------------------

    @app.get("/stores/{store_id}/orders")
    def orders(store_id: StoreId, request: Request, user: User,
               before_id: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None,
               limit: Annotated[int, Query(ge=1, le=100)] = 25) -> Any:
        store = store_of(request, user, store_id, OPERATIONS)
        return orders_api(request, store).request("GET", "/api/orders",
                                                  params={"before_id": before_id, "limit": limit})

    @app.get("/stores/{store_id}/orders/{order_id}")
    def order(store_id: StoreId, order_id: Annotated[int, Path(gt=0, le=MAX_ID)], request: Request,
              user: User) -> Any:
        store = store_of(request, user, store_id, OPERATIONS)
        return orders_api(request, store).request("GET", f"/api/orders/{order_id}")

    @app.post("/stores/{store_id}/orders/{order_id}/stop")
    def stop_order(store_id: StoreId, order_id: Annotated[int, Path(gt=0, le=MAX_ID)], body: StopIn,
                   request: Request, user: User) -> Any:
        store = store_of(request, user, store_id, DECIDERS)
        try:
            result = orders_api(request, store).request("POST", f"/api/orders/{order_id}/stop",
                                                        json={"reason": body.reason})
        except UpstreamError as exc:
            if exc.status == 409:
                raise Problem(409, "order_closed", "Only an order that has not been sent can be stopped.") from exc
            raise
        db(request).record("order.stopped", user_id=user["id"], organization_id=store["organization_id"],
                           store_id=store_id, details={"order_id": order_id})
        return result

    @app.post("/stores/{store_id}/orders/sync")
    def sync_decisions(store_id: StoreId, request: Request, user: User) -> Any:
        """Tries the decisions again that did not reach WooCommerce."""
        store = store_of(request, user, store_id, DECIDERS)
        return orders_api(request, store).request("POST", "/api/orders/sync")

    @app.get("/stores/{store_id}/pulse")
    def pulse(store_id: StoreId, request: Request, user: User) -> Any:
        """What an open page asks every few seconds, so that it follows the shop. Support sees only the messages."""
        store = store_of(request, user, store_id, EVERYONE)
        found = orders_api(request, store).request("GET", "/api/pulse")
        return found if store["role"] in OPERATIONS else {**found, "reviews": 0, "newest_order": None}

    @app.get("/stores/{store_id}/reviews")
    def reviews(store_id: StoreId, request: Request, user: User,
                status: Literal["pending", "approved", "rejected"] | None = None,
                after_id: Annotated[int, Query(ge=0, le=MAX_ID)] = 0,
                limit: Annotated[int, Query(ge=1, le=100)] = 25) -> Any:
        store = store_of(request, user, store_id, OPERATIONS)
        return orders_api(request, store).request("GET", "/api/reviews",
                                                  params={"status": status, "after_id": after_id, "limit": limit})

    @app.get("/stores/{store_id}/reviews/{review_id}")
    def review(store_id: StoreId, review_id: Annotated[int, Path(gt=0, le=MAX_ID)], request: Request,
               user: User) -> Any:
        store = store_of(request, user, store_id, OPERATIONS)
        return orders_api(request, store).request("GET", f"/api/reviews/{review_id}")

    @app.post("/stores/{store_id}/reviews/{review_id}/decision")
    def decide(store_id: StoreId, review_id: Annotated[int, Path(gt=0, le=MAX_ID)], body: DecisionIn,
               request: Request, user: User) -> Any:
        store = store_of(request, user, store_id, DECIDERS)
        result = orders_api(request, store).request(
            "POST", f"/api/reviews/{review_id}/decision",
            json={"decision": body.decision, "reason": body.reason}, headers={"X-Reviewer": user["email"]},
        )
        db(request).record("review.decided", user_id=user["id"], organization_id=store["organization_id"],
                           store_id=store_id, details={"review_id": review_id, "decision": body.decision})
        return result

    @app.get("/stores/{store_id}/stats")
    def stats(store_id: StoreId, request: Request, user: User) -> Any:
        store = store_of(request, user, store_id, OPERATIONS)
        return orders_api(request, store).request("GET", "/api/stats")

    @app.get("/stores/{store_id}/tickets")
    def tickets(store_id: StoreId, request: Request, user: User,
                status: Literal["new", "triaged", "failed"] | None = None, answered: bool | None = None,
                before_id: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None,
                limit: Annotated[int, Query(ge=1, le=100)] = 25) -> Any:
        store = store_of(request, user, store_id, EVERYONE)
        return orders_api(request, store).request("GET", "/api/tickets", params={
            "status": status, "answered": answered, "before_id": before_id, "limit": limit, "names": True})

    @app.get("/stores/{store_id}/tickets/waiting")
    def waiting_tickets(store_id: StoreId, request: Request, user: User) -> Any:
        store = store_of(request, user, store_id, EVERYONE)
        return orders_api(request, store).request("GET", "/api/tickets/waiting")

    @app.post("/stores/{store_id}/tickets/examples")
    def example_tickets(store_id: StoreId, request: Request, user: User) -> dict[str, int]:
        store = store_of(request, user, store_id, EVERYONE)
        if not messages.for_demo(user["email"]):
            raise Problem(403, "demo_only", "Example messages are only for the demo account.")
        return {"added": messages.add_examples(orders_api(request, store))}

    @app.get("/stores/{store_id}/tickets/{ticket_id}")
    def ticket(store_id: StoreId, ticket_id: Annotated[int, Path(gt=0, le=MAX_ID)], request: Request,
               user: User) -> Any:
        store = store_of(request, user, store_id, EVERYONE)
        found = orders_api(request, store).request("GET", f"/api/tickets/{ticket_id}")
        return {**found, "email_on": request.app.state.mailer.on, "examples": messages.for_demo(user["email"])}

    @app.post("/stores/{store_id}/tickets/{ticket_id}/reply")
    def reply_ticket(store_id: StoreId, ticket_id: Annotated[int, Path(gt=0, le=MAX_ID)], body: ReplyIn,
                     request: Request, user: User) -> Any:
        store = store_of(request, user, store_id, EVERYONE)
        result = messages.answer(orders_api(request, store), request.app.state.mailer, ticket_id, body.text,
                                 shop=store["name"], by=user["email"])
        db(request).record("message.answered", user_id=user["id"], organization_id=store["organization_id"],
                           store_id=store_id, details={"ticket_id": ticket_id, "sent": result["reply_sent"]})
        return result

    @app.get("/stores/{store_id}/audit")
    def audit(store_id: StoreId, request: Request, user: User,
              before_id: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None,
              limit: Annotated[int, Query(ge=1, le=100)] = 25) -> Any:
        store = store_of(request, user, store_id, OPERATIONS)
        return orders_api(request, store).request("GET", "/api/audit",
                                                  params={"before_id": before_id, "limit": limit})

    @app.get("/stores/{store_id}/executions")
    def executions(store_id: StoreId, request: Request, user: User,
                   limit: Annotated[int, Query(ge=1, le=100)] = 25) -> Any:
        store = store_of(request, user, store_id, OPERATIONS)
        return orders_api(request, store).request("GET", "/api/executions", params={"limit": limit})

    @app.get("/stores/{store_id}/evals")
    def evals(store_id: StoreId, request: Request, user: User) -> Any:
        store = store_of(request, user, store_id, OPERATIONS)
        return orders_api(request, store).request("GET", "/api/evals/latest")

    # --- knowledge (KnowledgeCore) --------------------------------------------------------------------------

    @app.post("/stores/{store_id}/knowledge/ask")
    def ask(store_id: StoreId, body: AskIn, request: Request, user: User) -> dict[str, Any]:
        store = store_of(request, user, store_id, EVERYONE)
        api = knowledge_api(request, store)
        role = "customer" if body.view == "customer" else KNOWLEDGE_ROLE[store["role"]]
        subject, tenant = f"platform-user:{user['id']}", store["knowledge_tenant"]
        written = None
        # Internal documents never leave this server: a model sees support documents at most.
        shared = "support_agent" if role == "staff" else role
        if assistant_of(request).on(store_id):
            try:
                written = ai.answer_question(assistant_of(request), store_id, body.question, body.language,
                                             lambda question: api.passages(subject, tenant, shared, question))
            except ai.Unavailable as exc:
                log.warning("Knowledge answer uses quotes: %s", exc.code)
        if not written or not written["claims"]:
            written = None
        data = written or api.ask(subject, tenant, role, body.question, body.language)
        # Only the shape is recorded: a question can contain a customer's personal data.
        db(request).record("knowledge.asked", user_id=user["id"], organization_id=store["organization_id"],
                           store_id=store_id, details={"view": body.view, "clearance": role,
                                                       "status": data["status"], "characters": len(body.question)})
        return {
            "status": data["status"], "answer": data.get("answer", ""), "claims": data.get("claims", []),
            "sources": data.get("sources", {}), "clearance": shared if written else role, "written": bool(written),
        }

    # --- readiness (AgentReady) -----------------------------------------------------------------------------

    @app.post("/stores/{store_id}/prospect")
    def prospect(store_id: StoreId, body: ProspectIn, request: Request, user: User) -> dict[str, object]:
        from agentready_cloud.client import read_public

        store_of(request, user, store_id, ("owner",))
        source = readiness.homepage(body.url)
        if not source:
            raise Problem(422, "invalid_url", "Enter a public HTTPS store URL without credentials or a port.")
        key = str(user["id"])
        if not prospects.acquire(key):
            raise Problem(429, "review_limit", "Wait a minute before reviewing another homepage.")
        status, content = asyncio.run(read_public(source))
        if status == "timeout":
            raise Problem(504, "timeout", "The homepage took too long. Try again later.")
        if status != "ok":
            raise Problem(502, "unavailable",
                          "Cannot read this homepage. Check the final HTTPS domain. Redirects are disabled.")
        brief = asyncio.run(readiness.prospect(source, content, read_public))
        if not brief:
            raise Problem(422, "no_evidence", "No readable homepage links. Check the site manually.")
        return brief

    @app.get("/stores/{store_id}/readiness")
    def readiness_reports(store_id: StoreId, request: Request, user: User) -> dict[str, Any]:
        store = store_of(request, user, store_id, OPERATIONS)
        items = [{**report, **readiness.summary(report["checks"])} for report in db(request).reports(store_id)]
        return {"store": describe(request, store), "reports": items}

    @app.get("/stores/{store_id}/readiness/{report_id}", response_class=HTMLResponse)
    def readiness_report(store_id: StoreId, report_id: Annotated[int, Path(gt=0, le=MAX_ID)],
                         request: Request, user: User) -> HTMLResponse:
        store_of(request, user, store_id, OPERATIONS)
        html = db(request).report_html(store_id, report_id)
        if html is None:
            raise Problem(404, "not_found", "Report not found.")
        # The report is static HTML: no scripts, no outside requests, even if someone opens it directly.
        return HTMLResponse(html, headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
                                           "X-Content-Type-Options": "nosniff"})

    @app.post("/stores/{store_id}/readiness/authorization")
    def authorize(store_id: StoreId, body: AuthorizeIn, request: Request, user: User) -> dict[str, Any]:
        store = store_of(request, user, store_id, ("owner",))
        host = readiness.valid_domain(body.domain)
        if host is None:
            raise Problem(422, "invalid_domain", "Enter the storefront host only, for example shop.example.com.")
        db(request).authorize_readiness(store_id, host, body.authorized_by)
        db(request).record("readiness.authorized", user_id=user["id"], organization_id=store["organization_id"],
                           store_id=store_id, details={"domain": host, "authorized_by": body.authorized_by})
        return {"domain": host, "authorized_by": body.authorized_by}

    @app.delete("/stores/{store_id}/readiness/authorization")
    def revoke(store_id: StoreId, request: Request, user: User) -> dict[str, str]:
        store = store_of(request, user, store_id, ("owner",))
        db(request).revoke_readiness(store_id)
        db(request).record("readiness.revoked", user_id=user["id"], organization_id=store["organization_id"],
                           store_id=store_id)
        return {"status": "revoked"}

    @app.post("/stores/{store_id}/readiness/scan")
    async def scan_store(store_id: StoreId, request: Request, user: User) -> dict[str, Any]:
        store = store_of(request, user, store_id, OPERATIONS)
        if not store["domain"] or store["readiness_authorized_at"] is None:
            raise Problem(409, "not_authorized", "An owner must record written permission for this storefront first.")
        last = db(request).last_scan_at(store_id)
        if last is not None and datetime.now(UTC) - last < SCAN_INTERVAL:
            raise Problem(429, "too_soon", "Wait a minute between checks of the same storefront.")
        checks, html = await run_in_threadpool(readiness.run_scan, store["domain"], scanner)
        report_id = db(request).add_report(store_id, store["domain"], checks, html, user_id=user["id"], sample=False)
        db(request).record("readiness.scanned", user_id=user["id"], organization_id=store["organization_id"],
                           store_id=store_id, details={"report_id": report_id, "domain": store["domain"], **checks})
        return {"id": report_id, "host": store["domain"], "checks": checks, **readiness.summary(checks)}

    # --- activity -------------------------------------------------------------------------------------------

    @app.get("/stores/{store_id}/activity")
    def activity(store_id: StoreId, request: Request, user: User,
                 before_id: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None,
                 limit: Annotated[int, Query(ge=1, le=100)] = 25) -> dict[str, Any]:
        store_of(request, user, store_id, OPERATIONS)
        rows = db(request).events(store_id, before_id=before_id, limit=limit + 1)
        page = rows[:limit]
        return {"items": page, "next_before_id": page[-1]["id"] if len(rows) > limit else None}

    return app


def app() -> FastAPI:
    """Factory for `uvicorn --factory agentready_gateway.app:app`."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    return create_app()
