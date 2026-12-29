"""Orders for the calculators and the store simulation: from the connected shop, from a file, or an example.

All three become the same simple orders, so every calculator works with every source. Amounts are net, in hundredths of
the store's currency. Nothing here knows who bought: a file arrives with numbers in place of buyers.
"""

from __future__ import annotations

import random
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import Field, model_validator

from . import advice, connector, outlook, profit, testshop
from .common import Problem, StoreId, User, db, store_of
from .contribution import Money, Snapshot
from .example import ORDER_COSTS
from .insights import CouponDay
from .tools import Books

router = APIRouter()
MAX_ROWS = 10_000  # lines of one file
SHOWN = 2_000  # orders sent to the browser, the newest ones
MONTH = 365.25 / 12
Source = Literal["shop", "file", "example"]
Cost = Money | None


class FileRow(Snapshot):
    """One product line. Amounts of the whole order (delivery, fee) may stand in one of its lines or in all of them."""
    order: str = Field(min_length=1, max_length=60)
    day: CouponDay
    product: str = Field(default="", max_length=120)
    qty: int = Field(default=1, ge=1, le=100_000)
    sales: Money
    goods: Cost = None  # what all pieces of the line cost the shop
    shipping: Cost = None
    carrier: Cost = None
    packaging: Cost = None
    payment: Cost = None
    refund: Money = 0
    buyer: Annotated[int, Field(ge=1, le=MAX_ROWS)] | None = None
    stock: Annotated[int, Field(ge=0, le=100_000_000)] | None = None


class FileInput(Snapshot):
    name: str = Field(min_length=1, max_length=120)
    vat: int = Field(default=0, ge=0, le=50)  # percent that customers paid on top: the payment fee is a share of it all
    goods_percent: int | None = Field(default=None, ge=0, le=100)  # for lines without a purchase price
    left_out: int = Field(default=0, ge=0, le=1_000_000)  # rows that the panel could not read or that were cancelled
    rows: list[FileRow] = Field(min_length=1, max_length=MAX_ROWS)

    @model_validator(mode="after")
    def known_costs(self) -> FileInput:
        if self.goods_percent is None and all(row.goods is None for row in self.rows):
            raise ValueError("Say what the goods cost")
        return self


class SimulationInput(Snapshot):
    """What the owner typed. The panel knows what the names mean."""
    cash: int | None = Field(default=None, ge=-99_999_999_999, le=99_999_999_999)
    estimate: dict[Annotated[str, Field(max_length=30)], Annotated[float, Field(ge=-1e12, le=1e12)] | int] | None = (
        Field(default=None, max_length=40))


def _order(number: str, day: date, amounts: dict[str, int], lines: list[tuple], buyer: int | None) -> dict[str, Any]:
    earned = (amounts["sales"] + amounts["shipping"] - amounts["refunds"] - amounts["goods"] - amounts["carrier"]
              - amounts["packaging"] - amounts["payment"])
    return {"id": number, "day": day, **amounts, "profit": earned, "lines": lines, "buyer": buyer}


def from_payloads(payloads: list[dict[str, Any]], costs: connector.OrderCosts, saved: list[dict[str, Any]],
                  stock: dict[str, int | None]) -> dict[str, Any]:
    """Orders of a shop. An order with an unknown purchase price has no profit, so it is only counted."""
    result = profit.calculate(payloads, costs, saved)
    orders = []
    for found in result["orders"]:
        parts = found["breakdown"]
        amounts = {"sales": parts["net_sales"], "shipping": parts["shipping_collected"],
                   **{name: -parts[key] for name, key in (("refunds", "refunds"), ("goods", "goods"),
                                                          ("carrier", "carrier"), ("packaging", "packaging"),
                                                          ("payment", "payment"))}}
        lines = [(line["sku"], line["qty"], line["net_sales"], line["goods_cost"]) for line in found["cost_basis"]]
        orders.append(_order(found["order_id"], advice.order_day(found), amounts, lines, None))
    returned = [payload for payload in payloads if payload["status"] == "refunded"]
    return {"orders": orders, "names": result["labels"], "stock": stock, "no_cost": result["incomplete"],
            "missing": [item["label"] or item["sku"] for item in
                        sorted(result["missing"].values(), key=lambda item: -item["sold"])[:5]],
            "returned": [(advice.today(datetime.fromisoformat(payload["occurred_at"])),
                          sum(line["net_sales"] for line in payload["lines"])) for payload in returned],
            "left_out": result["excluded"] - len(returned)}


def from_file(file: dict[str, Any], costs: connector.OrderCosts) -> dict[str, Any]:
    content = FileInput.model_validate(file)
    grouped: dict[str, list[FileRow]] = defaultdict(list)
    for row in content.rows:
        grouped[row.order].append(row)
    orders, no_cost, missing, stock = [], 0, Counter[str](), {}
    for number, rows in grouped.items():
        lines = []
        for row in rows:
            goods = row.goods
            if goods is None and content.goods_percent is not None:
                goods = round(row.sales * content.goods_percent / 100)
            if goods is None:
                missing[row.product] += row.qty
            lines.append((row.product, row.qty, row.sales, goods))
            if row.stock is not None:
                stock[row.product] = row.stock
        if any(goods is None for *_, goods in lines):
            no_cost += 1
            continue

        def once(name: str, usual: int, rows: list[FileRow] = rows) -> int:
            known = [value for row in rows if (value := getattr(row, name)) is not None]
            return max(known) if known else usual

        sales, shipping = sum(row.sales for row in rows), once("shipping", 0)
        paid = (sales + shipping) * (100 + content.vat) / 100
        amounts = {"sales": sales, "shipping": shipping, "refunds": sum(row.refund for row in rows),
                   "goods": sum(goods for *_, goods in lines), "carrier": once("carrier", costs.carrier),
                   "packaging": once("packaging", costs.packaging),
                   "payment": once("payment", round(paid * costs.payment_bps / 10_000))}
        orders.append(_order(number, min(row.day for row in rows), amounts, lines,
                             next((row.buyer for row in rows if row.buyer), None)))
    return {"orders": orders, "names": {}, "stock": stock, "no_cost": no_cost, "returned": [],
            "missing": [name for name, _ in missing.most_common(5)], "left_out": content.left_out}


@lru_cache(maxsize=4)
def example(day: date) -> dict[str, Any]:
    """Three months of an invented coffee shop: the same orders all day long."""
    products: dict[str, dict[str, Any]] = {}
    for product in testshop.sample_products("coffee", "en"):
        sku = testshop.code_for(product.name, set(products))
        products[sku] = {**product.model_dump(), "sku": sku}
    end = advice.day_start(day)
    made = testshop.make_orders(products, testshop.OrdersInput(count=270), 1001, end, random.Random(7),
                                since=end - timedelta(days=90))
    return from_payloads([order.model_dump(mode="json") for order in made],
                         connector.OrderCosts.model_validate(ORDER_COSTS), [],
                         {row["sku"]: row["stock"] for row in products.values()})


class Desk:
    """The three sources of one store. Only the chosen one is read in full."""

    def __init__(self, request: Request, store: dict[str, Any], source: Source | None, days: int) -> None:
        self.db, self.store = db(request), store
        self.today = advice.today()
        self.costs = connector.OrderCosts.model_validate(self.db.order_costs(store["id"]))
        self.kept = self.db.store_numbers(store["id"])
        self.count = self.db.order_count(store["id"]) if store["currency"] == "PLN" else 0
        file = self.kept.get("file")
        if source == "file" and not file:
            source = None
        self.source: Source = source or ("shop" if self.count else "file" if file else "example")
        if self.source == "shop":
            since = datetime.now(UTC) - timedelta(days=2 * days + 1) if days else connector.oldest_kept()
            since = max(since, connector.oldest_kept())
            books = Books(request, store)
            payloads = self.db.recent_orders(store["id"], since, profit.LONG_ORDERS)
            latest = max(books.catalog(), key=lambda snapshot: snapshot.day, default=None)
            stock = {sku: item.stock for sku, item in latest.items.items()} if latest else {}
            self.data = from_payloads(payloads, self.costs, books.saved, stock)
            self.last = self.today
        else:
            self.data = from_file(file, self.costs) if self.source == "file" and file else example(self.today)
            self.last = max((order["day"] for order in self.data["orders"]), default=self.today)
        self.orders = sorted(self.data["orders"], key=lambda order: (order["day"], order["id"]), reverse=True)

    def sources(self) -> dict[str, Any]:
        file = self.kept.get("file")
        days = [row["day"] for row in file["rows"]] if file else []
        return {"shop": self.count, "file": {
            "name": file["name"], "orders": len({row["order"] for row in file["rows"]}), "from": min(days),
            "to": max(days), "saved_at": self.kept["updated_at"]} if file else None}


def _totals(orders: list[dict[str, Any]]) -> dict[str, int]:
    return {"orders": len(orders),
            "sales": sum(order["sales"] + order["shipping"] - order["refunds"] for order in orders),
            "profit": sum(order["profit"] for order in orders)}


def report(desk: Desk, days: int) -> dict[str, Any]:
    """The orders of the last `days` days (0: all), and the totals of the same number of days before."""
    first = desk.last - timedelta(days=days - 1) if days else min((order["day"] for order in desk.orders),
                                                                  default=desk.last)
    current = [order for order in desk.orders if order["day"] >= first]
    earlier = []
    if days and desk.orders:
        begin = first - timedelta(days=days)
        # A shop that opened in the middle of the earlier days would make them look weak.
        if desk.orders[-1]["day"] <= begin + timedelta(days=max(3, days // 10)):
            earlier = [order for order in desk.orders if begin <= order["day"] < first]
    shown = current[:SHOWN]
    index: dict[str, int] = {}
    rows = []
    for order in shown:
        lines = [[index.setdefault(sku, len(index)), qty, sales, goods] for sku, qty, sales, goods in order["lines"]]
        rows.append({**order, "lines": lines})
    names, stock = desk.data["names"], desk.data["stock"]
    return {
        "source": desk.source, "sources": desk.sources(), "currency": desk.store["currency"], "days": days,
        "from": first, "to": desk.last, "orders": rows, "hidden": len(current) - len(shown),
        "products": [{"sku": sku, "name": names.get(sku) or sku, "stock": stock.get(sku)} for sku in index],
        "before": _totals(earlier) if earlier else None, "no_cost": desk.data["no_cost"],
        "missing": desk.data["missing"], "left_out": desk.data["left_out"],
        "returned": sum(day >= first for day, _ in desk.data["returned"]), "order_costs": desk.costs}


def _months(orders: list[dict[str, Any]], last: date) -> tuple[list[float], date]:
    """Orders in each full calendar month, the oldest first, and the newest of these months."""
    first = min(order["day"] for order in orders)
    begin = outlook.first_of(first) if first.day <= 2 else outlook.shift(first, 1)
    end = outlook.shift(last, 1) if last == outlook.last_of(outlook.first_of(last)) else outlook.first_of(last)
    found = Counter(outlook.first_of(order["day"]) for order in orders)
    counts, month = [], begin
    while month < end:
        counts.append(float(found[month]))
        month = outlook.shift(month, 1)
    return counts, outlook.shift(end, -1)


def start(desk: Desk, expenses: list[dict[str, Any]]) -> dict[str, Any]:
    """What the simulation knows about a shop: an average month, how it changes, and the costs outside orders."""
    base = {"source": desk.source, "sources": desk.sources(), "currency": desk.store["currency"],
            "saved": desk.kept.get("simulation") or {}}
    if not desk.orders:
        return {**base, "values": None}
    oldest = desk.orders[-1]["day"]
    days = max(1, min(90, (desk.last - oldest).days + 1))
    since = desk.last - timedelta(days=days - 1)
    recent = [order for order in desk.orders if order["day"] >= since]
    returned = [sales for day, sales in desk.data["returned"] if day >= since]
    count = len(recent) + len(returned)
    total = {name: sum(order[name] for order in recent)
             for name in ("sales", "shipping", "refunds", "goods", "carrier", "packaging", "payment")}
    sold = total["sales"] + sum(returned)
    outside: dict[str, int] = defaultdict(int)
    for item in advice.other_costs(expenses, desk.today + timedelta(days=1), desk.today + timedelta(days=30))["items"]:
        outside[item["category"] if item["category"] in ("ads", "people") else "fixed"] += round(
            item["amount"] * MONTH / 30)
    counts, newest = _months(desk.orders, desk.last)
    seasons = outlook._seasons(counts) if len(counts) >= 12 else None
    growth = 0.0
    if len(counts) >= 4:
        # A good December is a season, not growth. And nobody grows by more than 5% every month of a year.
        flat = [count / max(0.1, seasons[(index - len(counts)) % 12]) if seasons else count
                for index, count in enumerate(counts)]
        size = 3 if len(flat) >= 6 else 2
        now, then = sum(flat[-size:]), sum(flat[-2 * size:-size])
        growth = min(0.05, max(-0.05, (now / then) ** (1 / size) - 1)) if now and then else 0.0
    values = {
        "orders": round(count / days * MONTH, 1), "basket": round(sold / count),
        "goods": round(total["goods"] * 100 / total["sales"], 1) if total["sales"] else 0,
        "delivery": round(total["carrier"] / len(recent)) if recent else 0,
        "shipping": round(total["shipping"] / len(recent)) if recent else 0,
        "packaging": round(total["packaging"] / len(recent)) if recent else 0,
        "payment": round(total["payment"] * 100 / max(1, total["sales"] + total["shipping"]), 2),
        "returns": round((total["refunds"] + sum(returned)) * 100 / sold, 1) if sold else 0,
        "ads": outside["ads"], "fixed": outside["fixed"], "wages": outside["people"], "growth": round(growth * 100, 1),
        "swings": round(min(0.6, max(0.05, outlook.usual_error(counts))) * 100) if len(counts) >= 3 else 25}
    return {**base, "values": values, "days": days, "orders": count, "full_months": len(counts),
            "no_cost": desk.data["no_cost"],
            # The usual difference of each calendar month, January first.
            "season": [round(seasons[(month - newest.month - 1) % 12], 3) for month in range(1, 13)] if seasons else None}


def owner_store(request: Request, user: dict[str, Any], store_id: int) -> dict[str, Any]:
    return store_of(request, user, store_id, ("owner",))


@router.get("/stores/{store_id}/numbers")
def numbers(store_id: StoreId, request: Request, user: User, source: Source | None = None,
            days: Annotated[int, Query(ge=0, le=365)] = 30) -> dict:
    return report(Desk(request, owner_store(request, user, store_id), source, days), days)


@router.put("/stores/{store_id}/numbers/file")
def save_file(store_id: StoreId, body: FileInput, request: Request, user: User) -> dict:
    store = owner_store(request, user, store_id)
    db(request).save_store_numbers(store_id, "file", body.model_dump(mode="json", exclude_defaults=True))
    db(request).record("numbers.file_saved", user_id=user["id"], organization_id=store["organization_id"],
                       store_id=store_id, details={"rows": len(body.rows)})
    return {"rows": len(body.rows), "orders": len({row.order for row in body.rows})}


@router.delete("/stores/{store_id}/numbers/file")
def delete_file(store_id: StoreId, request: Request, user: User) -> dict:
    store = owner_store(request, user, store_id)
    if not db(request).store_numbers(store_id).get("file"):
        raise Problem(404, "not_found", "Not found.")
    db(request).save_store_numbers(store_id, "file", None)
    db(request).record("numbers.file_deleted", user_id=user["id"], organization_id=store["organization_id"],
                       store_id=store_id)
    return {"status": "deleted"}


@router.get("/stores/{store_id}/numbers/simulation")
def simulation(store_id: StoreId, request: Request, user: User, source: Source | None = None) -> dict:
    store = owner_store(request, user, store_id)
    return start(Desk(request, store, source, 0), db(request).expenses(store_id))


@router.put("/stores/{store_id}/numbers/simulation")
def save_simulation(store_id: StoreId, body: SimulationInput, request: Request, user: User) -> dict:
    owner_store(request, user, store_id)
    db(request).save_store_numbers(store_id, "simulation", body.model_dump(exclude_none=True))
    return {"status": "saved"}
