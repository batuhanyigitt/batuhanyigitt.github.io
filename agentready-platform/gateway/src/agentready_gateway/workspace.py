"""Stores, test shops, profit and AI: the pages an owner works in every day."""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Path, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import Field, SecretStr

from . import advice, adviser, ai, campaign, connector, example, growth, plans, profit, testshop
from .accounting_pages import ledger_of
from .common import MAX_ID, Problem, StoreId, User, db, store_of
from .contribution import Code, Snapshot
from .readiness import valid_domain
from .tools import Books
from .upstream import UpstreamError

router = APIRouter()
OWNER = ("owner",)
STAFF = ("owner", "operator")
EVERYONE = ("owner", "operator", "support_agent")
MAX_STORES = 25  # per organization
# A new test shop starts with these costs, so its first profit report already looks like a real one.
TEST_COSTS = {"carrier": 1300, "packaging": 150, "payment_bps": 150}
Days = Annotated[int, Query(ge=1, le=connector.KEEP_DAYS)]


class StoreFields(Snapshot):
    name: str = Field(min_length=1, max_length=200, pattern=r"\S")
    domain: str = Field(default="", max_length=253)


class NewStore(StoreFields):
    kind: Literal["woocommerce", "test"]
    sample: Literal["coffee", "cosmetics", "home"] | None = None
    language: Literal["en", "pl"] = "pl"


class ExampleInput(Snapshot):
    language: Literal["en", "pl"] = "en"


class ProviderInput(Snapshot):
    """An empty key means the saved one, for the same provider."""
    provider: Literal["openai", "anthropic", "gemini", "chatllm", "openrouter", "mistral", "deepseek", "groq", "xai",
                      "other"]
    key: SecretStr = Field(default=SecretStr(""), max_length=500)
    base_url: str = Field(default="", max_length=500)


class KeyInput(ProviderInput):
    model: str = Field(default="", max_length=200, pattern=r"^[\x21-\x7e]*$")


class RulesInput(Snapshot):
    body: str = Field(max_length=20_000)


class ReplyInput(Snapshot):
    message: str = Field(min_length=5, max_length=5000, pattern=r"\S")
    language: Literal["en", "pl"] = "en"


class ExplainProfit(Snapshot):
    days: int = Field(default=30, ge=1, le=connector.KEEP_DAYS)
    language: Literal["en", "pl"] = "en"


class ExplainCampaign(Snapshot):
    plan: campaign.Plan
    language: Literal["en", "pl"] = "en"


class Turn(Snapshot):
    question: str = Field(min_length=1, max_length=3000)
    answer: str = Field(min_length=1, max_length=2000)


class FindInput(Snapshot):
    wish: str = Field(default="", max_length=300)
    language: Literal["en", "pl"] = "en"


class AskInput(Snapshot):
    question: str = Field(min_length=3, max_length=3000, pattern=r"\S")
    earlier: list[Turn] = Field(default_factory=list, max_length=4)


class BooksInput(Snapshot):
    language: Literal["en", "pl", "de", "tr"] = "en"


class WriteInput(Snapshot):
    kind: Literal["description", "search", "social", "newsletter"]
    product: str = Field(min_length=2, max_length=200, pattern=r"\S")
    details: str = Field(default="", max_length=2000)
    language: Literal["en", "pl", "de", "tr"] = "pl"
    tone: Literal["friendly", "expert", "short and direct"] = "friendly"


# --- stores ---------------------------------------------------------------------------------------------------------

def _address(value: str) -> str | None:
    value = value.strip().lower().removeprefix("https://").removeprefix("http://").split("/")[0]
    if not value:
        return None
    domain = valid_domain(value)
    if domain is None:
        raise Problem(422, "invalid_domain", "Write only the shop's address, for example sklep.pl.")
    return domain


def _free_name(name: str, others: list[dict[str, Any]]) -> str:
    name = " ".join(name.split())
    if any(store["name"].lower() == name.lower() for store in others):
        raise Problem(409, "name_taken", "You already have a store with this name.")
    return name


def _organization(request: Request, user: dict[str, Any], org_id: int) -> dict[str, Any]:
    org = next((org for org in db(request).memberships(user["id"]) if org["id"] == org_id), None)
    if org is None:
        raise Problem(404, "not_found", "Not found.")
    if org["role"] != "owner":
        raise Problem(403, "forbidden", "Only an owner can add a store.")
    return org


@router.post("/organizations/{org_id}/stores", status_code=201)
def add_store(org_id: Annotated[int, Path(gt=0, le=MAX_ID)], body: NewStore, request: Request, user: User) -> dict:
    org = _organization(request, user, org_id)
    plans.require_active(org)
    if len(org["stores"]) >= MAX_STORES:
        raise Problem(409, "too_many_stores", "One organization can have 25 stores. Delete a test shop first.")
    limit = plans.shop_limit(org)
    if body.kind != "test" and limit and sum(store["kind"] != "test" for store in org["stores"]) >= limit:
        raise Problem(409, "plan_shops", "Your plan has no room for another shop. Choose a bigger plan.")
    name = _free_name(body.name, org["stores"])
    platform = db(request)
    store_id = platform.create_store(org_id, name, "PLN", domain=_address(body.domain), kind=body.kind)
    if body.kind == "test":
        platform.save_costs(store_id, user["id"], order_costs=TEST_COSTS, products={}, labels={}, correct_past=False)
        if body.sample:
            _save_products(request, store_id, testshop.sample_products(body.sample, body.language))
    platform.record("store.created", user_id=user["id"], organization_id=org_id, store_id=store_id,
                    details={"name": name, "kind": body.kind})
    return {"store_id": store_id}


@router.post("/organizations/{org_id}/example")
def example_shop(org_id: Annotated[int, Path(gt=0, le=MAX_ID)], body: ExampleInput, request: Request,
                 user: User) -> dict:
    """One click to a shop with sales. A second click opens the same shop."""
    org = _organization(request, user, org_id)
    found = example.existing(org["stores"])
    if found is not None:
        return {"store_id": found}
    plans.require_active(org)
    if len(org["stores"]) >= MAX_STORES:
        raise Problem(409, "too_many_stores", "One organization can have 25 stores. Delete a test shop first.")
    store_id = example.build(db(request), org_id, user["id"], body.language)
    db(request).record("store.created", user_id=user["id"], organization_id=org_id, store_id=store_id,
                       details={"name": example.NAMES[body.language], "kind": "test"})
    return {"store_id": store_id}


@router.patch("/stores/{store_id}")
def change_store(store_id: StoreId, body: StoreFields, request: Request, user: User) -> dict:
    store = store_of(request, user, store_id, OWNER)
    org = _organization(request, user, store["organization_id"])
    name = _free_name(body.name, [other for other in org["stores"] if other["id"] != store_id])
    db(request).update_store(store_id, name, _address(body.domain))
    db(request).record("store.changed", user_id=user["id"], organization_id=store["organization_id"], store_id=store_id,
                       details={"name": name})
    return {"store_id": store_id}


@router.delete("/stores/{store_id}")
def delete_store(store_id: StoreId, request: Request, user: User) -> dict:
    store = _test_store(request, user, store_id)
    db(request).delete_test_store(store_id)
    db(request).record("store.deleted", user_id=user["id"], organization_id=store["organization_id"],
                       details={"name": store["name"], "store": store_id})
    return {"status": "deleted"}


# --- test shops -----------------------------------------------------------------------------------------------------

def _test_store(request: Request, user: dict[str, Any], store_id: int) -> dict[str, Any]:
    store = store_of(request, user, store_id, OWNER)
    if store["kind"] != "test":
        raise Problem(409, "not_a_test_shop", "This works only in a test shop. Real shops keep their real data.")
    return store


def _save_products(request: Request, store_id: int, products: list[testshop.TestProduct]) -> list[str]:
    """A product with a code replaces that product. A product without one gets a code made from its name."""
    platform = db(request)
    taken = {row["sku"] for row in platform.test_products(store_id)}
    rows = []
    for product in products:
        sku = product.sku or testshop.code_for(product.name, taken)
        taken.add(sku)
        rows.append({**product.model_dump(), "sku": sku})
    if len(taken) > testshop.MAX_PRODUCTS:
        raise Problem(409, "too_many_products", "A test shop can have 200 products.")
    platform.save_test_products(store_id, rows)
    return [row["sku"] for row in rows]


def _sellable(request: Request, store_id: int) -> tuple[dict[str, dict[str, Any]], int, int]:
    products = {row["sku"]: row for row in db(request).test_products(store_id)}
    if not products:
        raise Problem(409, "no_products", "Add a product first.")
    number, saved = db(request).next_test_order(store_id)
    return products, number, saved


@router.get("/stores/{store_id}/test/products")
def list_products(store_id: StoreId, request: Request, user: User) -> dict:
    _test_store(request, user, store_id)
    return {"products": db(request).test_products(store_id), "orders": db(request).next_test_order(store_id)[1]}


@router.post("/stores/{store_id}/test/products")
def save_products(store_id: StoreId, body: testshop.ProductsInput, request: Request, user: User) -> dict:
    _test_store(request, user, store_id)
    return {"saved": _save_products(request, store_id, body.products)}


@router.delete("/stores/{store_id}/test/products/{sku}")
def delete_product(store_id: StoreId, sku: Code, request: Request, user: User) -> dict:
    _test_store(request, user, store_id)
    if not db(request).delete_test_product(store_id, sku):
        raise Problem(404, "not_found", "Not found.")
    return {"status": "deleted"}


@router.post("/stores/{store_id}/test/products/sample")
def sample_products(store_id: StoreId, body: testshop.SampleInput, request: Request, user: User) -> dict:
    _test_store(request, user, store_id)
    names = {row["name"] for row in db(request).test_products(store_id)}
    products = [product for product in testshop.sample_products(body.kind, body.language) if product.name not in names]
    return {"saved": _save_products(request, store_id, products) if products else []}


@router.post("/stores/{store_id}/test/products/ideas")
def product_ideas(store_id: StoreId, body: testshop.IdeasInput, request: Request, user: User) -> dict:
    _test_store(request, user, store_id)
    ideas = _with_ai(request, user, lambda assistant: ai.product_ideas(
        assistant, store_id, body.description, body.count, body.language))
    return {"saved": _save_products(request, store_id, [testshop.TestProduct(
        name=idea.name, price=max(1, round(idea.price_with_vat * 100)), cost=max(1, round(idea.purchase_cost * 100)),
        stock=idea.stock) for idea in ideas])}


@router.post("/stores/{store_id}/test/orders", status_code=201)
def make_orders(store_id: StoreId, body: testshop.OrdersInput, request: Request, user: User) -> dict:
    store = _test_store(request, user, store_id)
    products, number, saved = _sellable(request, store_id)
    if saved + body.count > testshop.MAX_ORDERS:
        raise Problem(409, "too_many_orders", "A test shop can have 2,000 orders. Delete the old ones first.")
    orders = testshop.make_orders(products, body, number, datetime.now(UTC), random.Random())
    db(request).save_orders(store_id, [order.model_dump(mode="json") for order in orders], [], connector.oldest_kept())
    db(request).record("test.orders_created", user_id=user["id"], organization_id=store["organization_id"],
                       store_id=store_id, details={"orders": len(orders)})
    return {"orders": len(orders)}


@router.post("/stores/{store_id}/test/order", status_code=201)
def place_order(store_id: StoreId, body: testshop.BasketInput, request: Request, user: User) -> dict:
    _test_store(request, user, store_id)
    products, number, saved = _sellable(request, store_id)
    if saved >= testshop.MAX_ORDERS:
        raise Problem(409, "too_many_orders", "A test shop can have 2,000 orders. Delete the old ones first.")
    sold: dict[str, int] = {}
    for line in body.lines:
        if line.sku not in products:
            raise Problem(422, "unknown_product", "A product in the basket no longer exists. Reload the page.")
        sold[line.sku] = sold.get(line.sku, 0) + line.qty
    order, priced = testshop.place_order(products, body, number, datetime.now(UTC))
    payload = order.model_dump(mode="json")
    if db(request).place_test_order(store_id, payload, sold) is not None:
        raise Problem(409, "out_of_stock", "There is not enough stock for this basket.")
    costs = connector.OrderCosts.model_validate(db(request).order_costs(store_id))
    report = connector.report([payload], costs, db(request).cost_history(store_id))
    return {"order_id": order.order_id, "before": priced["before"], "discount": priced["before"] - priced["basket"],
            "delivery": priced["fee"], "charged": priced["charged"],
            # Without a cost there is no profit to show, which is not the same as zero.
            "profit": report["contribution"] if report["orders"] else None}


# --- profit ---------------------------------------------------------------------------------------------------------

def _period(request: Request, store_id: int, days: int) -> tuple[list[dict], connector.OrderCosts, list[dict]]:
    span = days * 2 if days * 2 <= connector.KEEP_DAYS else days
    since = datetime.now(UTC) - timedelta(days=span)
    return (db(request).recent_orders(store_id, since, profit.LONG_ORDERS),
            connector.OrderCosts.model_validate(db(request).order_costs(store_id)), db(request).cost_history(store_id))


def _other_costs(request: Request, store_id: int, days: int) -> dict[str, Any]:
    today = advice.today()
    return advice.other_costs(db(request).expenses(store_id), today - timedelta(days=days - 1), today)


def _pln_store(request: Request, user: dict[str, Any], store_id: int) -> dict[str, Any]:
    store = store_of(request, user, store_id, OWNER)
    if store["currency"] != "PLN":
        raise Problem(422, "unsupported_currency", "Profit reports require a PLN store.")
    return store


@router.get("/stores/{store_id}/profit")
def profit_summary(store_id: StoreId, request: Request, user: User, days: Days = 30) -> dict:
    _pln_store(request, user, store_id)
    report = profit.summary(*_period(request, store_id, days), days)
    return {**report, "other_costs": _other_costs(request, store_id, days)}


@router.get("/stores/{store_id}/profit.csv")
def profit_orders(store_id: StoreId, request: Request, user: User, days: Days = 30) -> PlainTextResponse:
    _pln_store(request, user, store_id)
    return PlainTextResponse(profit.orders_csv(*_period(request, store_id, days), days), media_type="text/csv")


# --- AI -------------------------------------------------------------------------------------------------------------

def assistant_of(request: Request) -> ai.Assistant:
    assistant: ai.Assistant = request.app.state.assistant
    return assistant


def _with_ai(request: Request, user: dict[str, Any], work: Any) -> Any:
    assistant = assistant_of(request)
    if not request.app.state.ai_limit.acquire(str(user["id"])):
        raise Problem(429, "ai_rate", "Wait a minute before asking again.")
    try:
        return work(assistant)
    except ai.Unavailable as exc:
        raise Problem(exc.status, exc.code, exc.message) from None


@router.get("/stores/{store_id}/ai")
def ai_status(store_id: StoreId, request: Request, user: User) -> dict:
    store_of(request, user, store_id, OWNER)
    return {**assistant_of(request).status(store_id), "usage": db(request).ai_usage(store_id)}


@router.put("/stores/{store_id}/ai")
def save_ai_key(store_id: StoreId, body: KeyInput, request: Request, user: User) -> dict:
    store = store_of(request, user, store_id, OWNER)
    _with_ai(request, user, lambda assistant: assistant.save_key(
        store, body.provider, body.key.get_secret_value().strip(), body.base_url.strip(), body.model))
    db(request).record("ai.key_saved", user_id=user["id"], organization_id=store["organization_id"], store_id=store_id)
    return {"status": "saved"}


@router.post("/stores/{store_id}/ai/models")
def ai_models(store_id: StoreId, body: ProviderInput, request: Request, user: User) -> dict:
    """The models that this key may use. Empty when the provider does not say."""
    store = store_of(request, user, store_id, OWNER)
    return {"models": _with_ai(request, user, lambda assistant: assistant.list_models(
        store, body.provider, body.key.get_secret_value().strip(), body.base_url.strip()))}


@router.delete("/stores/{store_id}/ai")
def delete_ai_key(store_id: StoreId, request: Request, user: User) -> dict:
    store = store_of(request, user, store_id, OWNER)
    db(request).delete_ai_key(store["organization_id"])
    db(request).record("ai.key_removed", user_id=user["id"], organization_id=store["organization_id"],
                       store_id=store_id)
    return {"status": "removed"}


@router.post("/stores/{store_id}/ai/test")
def ai_test(store_id: StoreId, request: Request, user: User) -> dict:
    store_of(request, user, store_id, OWNER)
    _with_ai(request, user, lambda assistant: ai.test_call(assistant, store_id))
    return {"status": "ok"}


@router.post("/stores/{store_id}/ai/profit")
def explain_profit(store_id: StoreId, body: ExplainProfit, request: Request, user: User) -> dict:
    _pln_store(request, user, store_id)
    report = profit.summary(*_period(request, store_id, body.days), body.days)
    if not report["orders"]:
        raise Problem(409, "no_orders", "There is no order with a known cost in this period.")
    other = _other_costs(request, store_id, body.days)
    names = profit.Names(other["items"])
    return _with_ai(request, user, lambda assistant: ai.explain(
        assistant, store_id, "explain_profit", profit.facts(report, other, names), body.language, names))


@router.post("/stores/{store_id}/ai/campaign")
def explain_campaign(store_id: StoreId, body: ExplainCampaign, request: Request, user: User) -> dict:
    _pln_store(request, user, store_id)
    try:
        result = campaign.compare(body.plan)
    except ValueError:
        raise Problem(422, "invalid_plan", "Check the orders and coupon amounts.") from None
    if not result["count"]:
        raise Problem(409, "no_orders", "No matching orders. Check the date range and product.")
    return _with_ai(request, user, lambda assistant: ai.explain(
        assistant, store_id, "explain_campaign", campaign.facts(body.plan, result), body.language))


@router.post("/stores/{store_id}/ai/ask")
def ask_shop(store_id: StoreId, body: AskInput, request: Request, user: User) -> dict:
    store = _pln_store(request, user, store_id)
    books, ledger = Books(request, store), ledger_of(request, store)
    return _with_ai(request, user, lambda assistant: adviser.ask(
        assistant, books, ledger, body.question, [turn.model_dump() for turn in body.earlier]))


@router.post("/stores/{store_id}/ai/books")
def explain_books(store_id: StoreId, body: BooksInput, request: Request, user: User) -> dict:
    """The letter an accountant would write about the last months."""
    store = _pln_store(request, user, store_id)
    ledger = ledger_of(request, store)
    if not ledger.payloads:
        raise Problem(409, "no_orders", "There is no order with a known cost in this period.")
    books = Books(request, store)
    names = adviser.names_of(books, ledger)
    known = adviser.facts(ledger, adviser.steps(books, ledger), names)
    return _with_ai(request, user, lambda assistant: ai.explain(
        assistant, store_id, "explain_books", known, body.language, names))


@router.post("/stores/{store_id}/ai/find-products")
def find_products(store_id: StoreId, body: FindInput, request: Request, user: User) -> dict:
    books = Books(request, _pln_store(request, user, store_id))
    facts = growth.finder_facts(books.sales_check(), books.plan(), books.report())
    if not facts["all_products"] and not body.wish.strip():
        raise Problem(409, "nothing_to_start_from", "Write what you want to sell, or add products first.")
    return {"ideas": _with_ai(request, user, lambda assistant: ai.find_products(
        assistant, store_id, " ".join(body.wish.split()), facts, body.language))}


@router.post("/stores/{store_id}/ai/write")
def write_text(store_id: StoreId, body: WriteInput, request: Request, user: User) -> dict:
    store_of(request, user, store_id, STAFF)
    return _with_ai(request, user, lambda assistant: ai.write_text(
        assistant, store_id, body.kind, body.product, body.details, body.language, body.tone))


@router.get("/stores/{store_id}/rules")
def read_rules(store_id: StoreId, request: Request, user: User) -> dict:
    store_of(request, user, store_id, EVERYONE)
    return {"body": db(request).rules(store_id)}


@router.put("/stores/{store_id}/rules")
def save_rules(store_id: StoreId, body: RulesInput, request: Request, user: User) -> dict:
    store = store_of(request, user, store_id, STAFF)
    db(request).save_rules(store_id, body.body.strip())
    db(request).record("rules.saved", user_id=user["id"], organization_id=store["organization_id"], store_id=store_id)
    return {"status": "saved"}


@router.post("/stores/{store_id}/ai/reply")
def draft_reply(store_id: StoreId, body: ReplyInput, request: Request, user: User) -> dict:
    store = store_of(request, user, store_id, EVERYONE)
    rules = ai.rules_passages(db(request).rules(store_id))
    knowledge = request.app.state.knowledgecore

    def passages(question: str) -> tuple[dict[str, str], bool]:
        if knowledge is None or not store["knowledge_tenant"]:
            return rules, True
        try:
            found, complete = knowledge.passages(f"platform-user:{user['id']}", store["knowledge_tenant"], "customer",
                                                 question)
        except UpstreamError:
            return rules, True  # a draft from the typed rules alone is still useful
        return {**rules, **found}, complete

    draft = _with_ai(request, user, lambda assistant: ai.draft_reply(
        assistant, store_id, body.message, body.language, passages))
    # Only the shape is recorded: the message can contain a customer's personal data.
    db(request).record("reply.drafted", user_id=user["id"], organization_id=store["organization_id"], store_id=store_id,
                       details={"topic": draft["topic"], "sources": len(draft["sources"])})
    return draft
