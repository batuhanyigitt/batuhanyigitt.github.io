"""The owner's tools: prices and stock, other costs and the goal, campaign results, problems and what to sell next."""

from __future__ import annotations

import logging
import random
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Path, Query, Request
from pydantic import Field, model_validator

from . import advice, automation, connector, growth, outlook, profit, testshop
from .campaign import PlannedCoupon
from .common import MAX_ID, Problem, StoreId, User, db, store_of
from .contribution import Snapshot
from .insights import CouponDay

router = APIRouter()
log = logging.getLogger(__name__)
ItemId = Annotated[int, Path(gt=0, le=MAX_ID)]
MAX_EXPENSES, MAX_CAMPAIGNS = 200, 100
CAMPAIGN_DAYS = 45  # the days before are needed too, and results look back 90 days


class ExpenseInput(Snapshot):
    name: str = Field(min_length=1, max_length=120, pattern=r"\S")
    category: Literal["ads", "software", "rent", "people", "other"]
    amount: int = Field(ge=1, le=9_999_999_999)
    monthly: bool
    starts: CouponDay
    vat: Literal[0, 5, 8, 23] = 0


class GoalInput(Snapshot):
    goal: int | None = Field(ge=1, le=99_999_999_999)


class CampaignInput(Snapshot):
    name: str = Field(min_length=1, max_length=120, pattern=r"\S")
    kind: Literal["percent", "fixed", "free_shipping", "other"]
    value: int = Field(default=0, ge=0, le=99_999_999)
    ad_spend: int = Field(default=0, ge=0, le=9_999_999_999)
    starts: CouponDay
    ends: CouponDay

    @model_validator(mode="after")
    def sensible(self) -> CampaignInput:
        if not 0 <= (self.ends - self.starts).days < CAMPAIGN_DAYS:
            raise ValueError("A campaign lasts 1 to 45 days")
        if self.kind == "percent" and not 1 <= self.value <= 100 or self.kind == "fixed" and not self.value:
            raise ValueError("Enter the discount")
        return self


class SimulateInput(Snapshot):
    extra_percent: int = Field(default=30, ge=-90, le=300)


def owned(request: Request, user: dict[str, Any], store_id: int) -> dict[str, Any]:
    store = store_of(request, user, store_id, ("owner",))
    if store["currency"] != "PLN":
        raise Problem(422, "unsupported_currency", "Profit reports require a PLN store.")
    return store


class Books:
    """Orders and costs of one store, read once for a request."""

    def __init__(self, request: Request, store: dict[str, Any]) -> None:
        self.db, self.store, self.now = db(request), store, datetime.now(UTC)
        self.today = advice.today(self.now)
        self.payloads = self.db.recent_orders(store["id"], connector.recent_from(), profit.MAX_ORDERS)
        self.costs = connector.OrderCosts.model_validate(self.db.order_costs(store["id"]))
        self.saved = self.db.cost_history(store["id"])
        self.expenses = self.db.expenses(store["id"])
        self.orders = profit.calculate(self.payloads, self.costs, self.saved)["orders"]
        oldest = advice.today(connector.recent_from()) + timedelta(days=1)
        if len(self.payloads) >= profit.MAX_ORDERS:  # older orders exist and were not read
            first = datetime.fromisoformat(self.payloads[-1]["occurred_at"])
            oldest = max(oldest, advice.today(first) + timedelta(days=1))
        self.known_from = oldest
        self._reports: dict[int, dict[str, Any]] = {}
        self._sales: dict[str, Any] | None = None

    def since(self, days: int) -> list[dict[str, Any]]:
        start = self.now - timedelta(days=days)
        return [payload for payload in self.payloads if datetime.fromisoformat(payload["occurred_at"]) >= start]

    def report(self, days: int = 30) -> dict[str, Any]:
        if days not in self._reports:
            self._reports[days] = profit.summary(self.since(days), self.costs, self.saved, days, self.now)
        return self._reports[days]

    def month(self) -> dict[str, Any]:
        return advice.month(self.orders, self.expenses, self.store["profit_goal"], self.today)

    def catalog(self) -> list[Any]:
        if self.store["kind"] == "test":
            return testshop.catalog(self.db.test_products(self.store["id"]), self.now.date())[:1]
        try:
            return automation.catalog_days(self.store["id"], self.now.date() + timedelta(days=1), 32)
        except (OSError, ValueError) as exc:  # prices and stock are extra: the rest still works
            log.warning("Catalog read unavailable: %s", type(exc).__name__)
            return []

    def product_costs(self) -> dict[str, int]:
        if self.store["kind"] == "test":
            return {row["sku"]: row["cost"] for row in self.db.test_products(self.store["id"]) if row["cost"]}
        return {row["sku"]: row["unit_cost"] for row in self.saved}  # sorted by date: the newest cost wins

    def plan(self, margin: int = 20, cover: int = 30, vat: int = 23) -> dict[str, Any]:
        return advice.product_plan(self.since(advice.SELL_DAYS), self.report(), self.catalog(), self.product_costs(),
                                   self.costs, margin=margin, cover=cover, vat=vat, now=self.now)

    def campaigns(self) -> list[dict[str, Any]]:
        rows = self.db.campaigns(self.store["id"])
        for row in rows:
            row["status"] = advice.campaign_status(row, self.today)
            result = advice.campaign_result(self.orders, row, self.today, self.known_from)
            if result is not None and result != row["result"]:
                row["result"] = result
                if row["status"] == "finished":  # its orders leave this window after 90 days, the result stays
                    self.db.save_campaign_result(row["id"], result)
        return rows

    def attention(self) -> list[dict[str, Any]]:
        week = [order["contribution"] for order in self.orders
                if advice.order_day(order) > self.today - timedelta(days=7) and order["contribution"] < 0]
        last = datetime.fromisoformat(self.payloads[0]["occurred_at"]) if self.payloads else None
        return advice.attention(
            self.plan(), self.report(), {"losing": len(week), "loss": -sum(week)}, self.month(), self.campaigns(),
            last, connected=self.store["kind"] == "woocommerce", now=self.now, sales=self.sales_check()["products"])

    def sales_check(self) -> dict[str, Any]:
        if self._sales is None:
            stock = {row["sku"]: row["stock"] for row in self.plan()["products"]}
            self._sales = growth.sales_check(self.payloads, self.orders, stock, self.now)
        return self._sales

    def facts(self, names: profit.Names) -> dict[str, Any]:
        """What the assistant may see to answer a question: totals by day and by product, never an order."""
        def known(value: int | None) -> str:
            return "unknown" if value is None else amount(value)

        report, plan, month, sales = self.report(), self.plan(), self.month(), self.sales_check()
        other = advice.other_costs(self.expenses, self.today - timedelta(days=29), self.today)
        amount = profit.money
        return {
            "today": self.today.isoformat(), "last_30_days": profit.facts(report, other, names),
            "days": [{"day": row["day"].isoformat(), "orders": row["orders"], "net_sales": amount(row["revenue"]),
                      "profit": amount(row["profit"])} for row in report["daily"]],
            "products_last_30_days": [{"product": row["label"] or row["sku"], "sold": row["sold"],
                                       "net_sales": amount(row["revenue"]), "profit": amount(row["profit"])}
                                      for row in report["products"][:60]],
            "prices_and_stock": [{
                "product": row["label"] or row["sku"], "price_with_vat": amount(row["price"]),
                "purchase_cost": known(row["cost"]),
                "lowest_price_with_vat_without_a_loss": known(row["lowest_price"]),
                "price_with_vat_for_a_20_percent_margin": known(row["target_price"]),
                "stock": "not tracked" if row["stock"] is None else row["stock"],
                "days_of_stock_left": row["days_left"],
            } for row in plan["products"][:60]],
            "pieces_sold_compared_with_the_days_before": {
                "days_in_each_period": sales["days"], "products": [{
                    "product": row["label"] or row["sku"], "now": row["sold"], "before": row["before"],
                    "trend": row["state"], "returned": row["returned"]} for row in sales["products"][:40]],
            } if sales["days"] else "not enough history",
            "this_month": {"profit_after_all_costs": amount(month["profit"]), "orders": month["orders"],
                           "days_left": month["days_left"], **({
                               "profit_goal": amount(month["goal"]), "goal_reached_percent": month["percent"],
                               "needed_per_day": amount(month["needed_per_day"] or 0)} if month["goal"] else {})},
            "campaigns": [{
                "name": row["name"], "from": row["starts"].isoformat(), "to": row["ends"].isoformat(),
                "status": row["status"], **({
                    "profit_before": amount(row["result"]["before"]["profit"]),
                    "profit_during": amount(row["result"]["during"]["profit"]),
                    "change_after_ads": amount(row["result"]["change"])} if row["result"] else {})}
                for row in self.campaigns()[:10]]}


@router.get("/stores/{store_id}/plan")
def product_plan(store_id: StoreId, request: Request, user: User,
                 margin: Annotated[int, Query(ge=0, le=80)] = 20, cover: Annotated[int, Query(ge=1, le=180)] = 30,
                 vat: Annotated[int, Query(ge=0, le=27)] = 23) -> dict:
    return Books(request, owned(request, user, store_id)).plan(margin, cover, vat)


@router.get("/stores/{store_id}/attention")
def attention(store_id: StoreId, request: Request, user: User) -> dict:
    books = Books(request, owned(request, user, store_id))
    return {"orders": len(books.payloads), "items": books.attention(), "month": books.month()}


# --- other costs and the goal ---------------------------------------------------------------------------------------

@router.get("/stores/{store_id}/expenses")
def expenses(store_id: StoreId, request: Request, user: User) -> dict:
    books = Books(request, owned(request, user, store_id))
    return {"items": books.expenses, "month": books.month(),
            "this_month": advice.other_costs(books.expenses, books.today.replace(day=1), books.today)}


@router.post("/stores/{store_id}/expenses", status_code=201)
def add_expense(store_id: StoreId, body: ExpenseInput, request: Request, user: User) -> dict:
    store = owned(request, user, store_id)
    if len(db(request).expenses(store_id)) >= MAX_EXPENSES:
        raise Problem(409, "too_many_expenses", "A store can have 200 costs. Delete an old one first.")
    expense_id = db(request).add_expense(store_id, {**body.model_dump(), "name": " ".join(body.name.split())})
    db(request).record("costs.other_saved", user_id=user["id"], organization_id=store["organization_id"],
                       store_id=store_id, details={"category": body.category})
    return {"id": expense_id}


@router.post("/stores/{store_id}/expenses/{item_id}/stop")
def stop_expense(store_id: StoreId, item_id: ItemId, request: Request, user: User) -> dict:
    owned(request, user, store_id)
    if not db(request).stop_expense(store_id, item_id, advice.today()):
        raise Problem(404, "not_found", "Not found.")
    return {"status": "stopped"}


@router.delete("/stores/{store_id}/expenses/{item_id}")
def delete_expense(store_id: StoreId, item_id: ItemId, request: Request, user: User) -> dict:
    owned(request, user, store_id)
    if not db(request).delete_expense(store_id, item_id):
        raise Problem(404, "not_found", "Not found.")
    return {"status": "deleted"}


@router.put("/stores/{store_id}/goal")
def save_goal(store_id: StoreId, body: GoalInput, request: Request, user: User) -> dict:
    store = owned(request, user, store_id)
    db(request).save_goal(store_id, body.goal)
    db(request).record("goal.saved", user_id=user["id"], organization_id=store["organization_id"], store_id=store_id)
    return {"goal": body.goal}


# --- campaigns that really ran --------------------------------------------------------------------------------------

@router.get("/stores/{store_id}/campaigns")
def campaigns(store_id: StoreId, request: Request, user: User) -> dict:
    books = Books(request, owned(request, user, store_id))
    return {"items": books.campaigns(), "today": books.today}


@router.post("/stores/{store_id}/campaigns", status_code=201)
def add_campaign(store_id: StoreId, body: CampaignInput, request: Request, user: User) -> dict:
    store = owned(request, user, store_id)
    if len(db(request).campaigns(store_id)) >= MAX_CAMPAIGNS:
        raise Problem(409, "too_many_campaigns", "A store can have 100 campaigns. Delete an old one first.")
    campaign_id = db(request).add_campaign(store_id, {**body.model_dump(), "name": " ".join(body.name.split())})
    db(request).record("campaign.saved", user_id=user["id"], organization_id=store["organization_id"],
                       store_id=store_id, details={"name": body.name})
    return {"id": campaign_id}


@router.delete("/stores/{store_id}/campaigns/{item_id}")
def delete_campaign(store_id: StoreId, item_id: ItemId, request: Request, user: User) -> dict:
    owned(request, user, store_id)
    if not db(request).delete_campaign(store_id, item_id):
        raise Problem(404, "not_found", "Not found.")
    return {"status": "deleted"}


@router.post("/stores/{store_id}/campaigns/{item_id}/simulate", status_code=201)
def simulate_campaign(store_id: StoreId, item_id: ItemId, body: SimulateInput, request: Request, user: User) -> dict:
    """In a test shop only: sells the campaign days again, with the discount and more or fewer orders."""
    store = owned(request, user, store_id)
    if store["kind"] != "test":
        raise Problem(409, "not_a_test_shop", "This works only in a test shop. Real shops keep their real data.")
    platform, books = db(request), Books(request, store)
    campaign = next((row for row in books.campaigns() if row["id"] == item_id), None)
    if campaign is None:
        raise Problem(404, "not_found", "Not found.")
    if campaign["starts"] > books.today:
        raise Problem(409, "not_started", "This campaign has not started yet. Choose a start date in the past.")
    products = {row["sku"]: row for row in platform.test_products(store_id)}
    if not products:
        raise Problem(409, "no_products", "Add a product first.")
    last = min(campaign["ends"], books.today)
    days = (last - campaign["starts"]).days + 1
    first = campaign["starts"] - timedelta(days=days)
    before = [payload for payload in books.payloads if first <= advice.today(
        datetime.fromisoformat(payload["occurred_at"])) < campaign["starts"]]
    count = min(300, max(1, round((len(before) or 2 * days) * (100 + body.extra_percent) / 100)))
    since, until = advice.day_start(campaign["starts"]), advice.day_start(last + timedelta(days=1))
    platform.delete_test_orders(store_id, since, until)
    number, saved = platform.next_test_order(store_id)
    if saved + count > testshop.MAX_ORDERS:
        raise Problem(409, "too_many_orders", "A test shop can have 2,000 orders. Delete the old ones first.")
    coupon = (PlannedCoupon(kind=campaign["kind"], value=campaign["value"]) if campaign["kind"] in ("percent", "fixed")
              else PlannedCoupon(kind="percent", value=0))
    settings = testshop.OrdersInput(count=count, coupon_share=100,
                                    **({"free_from": 0} if campaign["kind"] == "free_shipping" else {}))
    orders = testshop.make_orders(products, settings, number, min(until, books.now), random.Random(), since=since,
                                  coupon=coupon)
    platform.save_orders(store_id, [order.model_dump(mode="json") for order in orders], [], connector.oldest_kept())
    platform.record("test.orders_created", user_id=user["id"], organization_id=store["organization_id"],
                    store_id=store_id, details={"orders": count})
    return {"orders": count}


# --- what to sell next ----------------------------------------------------------------------------------------------

@router.get("/stores/{store_id}/sales")
def sales_check(store_id: StoreId, request: Request, user: User) -> dict:
    books = Books(request, owned(request, user, store_id))
    return {**books.sales_check(), "hours": growth.shopping_hours(books.payloads, books.now),
            "orders": len(books.payloads)}


@router.get("/stores/{store_id}/months")
def calendar_months(store_id: StoreId, request: Request, user: User,
                    months: Annotated[int, Query(ge=1, le=24)] = 12,
                    ahead: Annotated[int, Query(ge=1, le=12)] = 3) -> dict:
    store = owned(request, user, store_id)
    books = Books(request, store)
    payloads = books.db.recent_orders(store_id, connector.oldest_kept(), profit.LONG_ORDERS)
    latest = max(books.catalog(), key=lambda snapshot: snapshot.day, default=None)
    stock = {sku: item.stock for sku, item in latest.items.items()} if latest else {}
    return outlook.months(payloads, books.costs, books.saved, books.expenses, stock, count=months, ahead=ahead,
                          now=books.now, complete=len(payloads) < profit.LONG_ORDERS)


@router.get("/stores/{store_id}/together")
def bought_together(store_id: StoreId, request: Request, user: User,
                    discount: Annotated[int, Query(ge=0, le=50)] = 10) -> dict:
    books = Books(request, owned(request, user, store_id))
    return growth.together(books.payloads, books.plan(), books.report(), books.costs, discount)


@router.get("/stores/{store_id}/ads")
def ad_limits(store_id: StoreId, request: Request, user: User,
              click: Annotated[int, Query(ge=1, le=100_000)] = 100,
              buyers_bps: Annotated[int, Query(ge=1, le=10_000)] = 200,
              budget: Annotated[int, Query(ge=0, le=99_999_999)] = 50_000) -> dict:
    books = Books(request, owned(request, user, store_id))
    return growth.ads(books.plan(), books.costs, click=click, buyers_bps=buyers_bps, budget=budget)


@router.get("/stores/{store_id}/ideas")
def ideas(store_id: StoreId, request: Request, user: User) -> dict:
    """Saved ideas with a fresh result, and the usual costs of this shop for the next one."""
    books = Books(request, owned(request, user, store_id))
    saved = [(row["id"], growth.ProductCheck.model_validate(row["idea"])) for row in books.db.ideas(store_id)]
    return {"items": [{"id": number, "idea": idea.model_dump(), **growth.check_product(idea)}
                      for number, idea in saved],
            "usual": growth.usual_costs(books.report(), books.payloads, books.costs)}


@router.post("/stores/{store_id}/ideas/check")
def check_idea(store_id: StoreId, body: growth.ProductCheck, request: Request, user: User) -> dict:
    owned(request, user, store_id)
    return growth.check_product(body)


@router.post("/stores/{store_id}/ideas", status_code=201)
def save_idea(store_id: StoreId, body: growth.ProductCheck, request: Request, user: User) -> dict:
    store = owned(request, user, store_id)
    if len(db(request).ideas(store_id)) >= growth.MAX_IDEAS:
        raise Problem(409, "too_many_ideas", "A store can have 50 saved products. Delete an old one first.")
    idea_id = db(request).add_idea(store_id, body.model_dump())
    db(request).record("idea.saved", user_id=user["id"], organization_id=store["organization_id"], store_id=store_id,
                       details={"name": body.name})
    return {"id": idea_id}


@router.delete("/stores/{store_id}/ideas/{item_id}")
def delete_idea(store_id: StoreId, item_id: ItemId, request: Request, user: User) -> dict:
    owned(request, user, store_id)
    if not db(request).delete_idea(store_id, item_id):
        raise Problem(404, "not_found", "Not found.")
    return {"status": "deleted"}
