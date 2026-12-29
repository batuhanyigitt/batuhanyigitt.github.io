"""A shop that exists only here: invented products, a till for single orders, and a month of sales in one step.

Orders take the same form as those from the WordPress connector, so every page treats them like real sales.
"""
from __future__ import annotations

import random
import re
import unicodedata
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from pydantic import Field, field_validator

from .campaign import KINDS, PlannedCoupon
from .connector import LineRefund, SoldLine, SoldOrder
from .contribution import Code, Snapshot
from .insights import BasketItem, CampaignBasket, CatalogDay, CatalogItem, net_amount, preview_coupons
from .profit import WARSAW

VAT_BPS = 2300
MAX_PRODUCTS, MAX_ORDERS = 200, 2000
Price = int


class TestProduct(Snapshot):
    __test__ = False  # not a pytest class
    sku: Code | None = None
    name: str = Field(min_length=1, max_length=120)
    price: Price = Field(gt=0, le=99_999_999)  # with VAT
    cost: Price | None = Field(default=None, gt=0, le=99_999_999)  # without VAT
    stock: int | None = Field(default=None, ge=0, le=1_000_000)
    lowest: Price | None = Field(default=None, gt=0, le=99_999_999)  # lowest price with VAT in the last 30 days

    @field_validator("name")
    @classmethod
    def clean(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Write a name")
        return value


class ProductsInput(Snapshot):
    products: list[TestProduct] = Field(min_length=1, max_length=50)


class SampleInput(Snapshot):
    kind: Literal["coffee", "cosmetics", "home"]
    language: Literal["en", "pl"] = "pl"


class IdeasInput(Snapshot):
    description: str = Field(min_length=3, max_length=500)
    count: int = Field(default=8, ge=1, le=20)
    language: Literal["en", "pl"] = "en"


class Delivery(Snapshot):
    fee: int = Field(default=1499, ge=0, le=99_999)  # what the shopper pays, with VAT
    free_from: int | None = Field(default=20_000, ge=0, le=99_999_999)  # basket with VAT, after coupons


class OrdersInput(Delivery):
    count: int = Field(default=60, ge=1, le=300)
    days: int = Field(default=30, ge=1, le=365)
    coupon_percent: int = Field(default=10, ge=0, le=90)
    coupon_share: int = Field(default=25, ge=0, le=100)  # orders with the coupon, in percent
    refund_share: int = Field(default=5, ge=0, le=100)


class BasketLine(Snapshot):
    sku: Code
    qty: int = Field(ge=1, le=1000)


class BasketInput(Delivery):
    lines: list[BasketLine] = Field(min_length=1, max_length=50)
    coupon: PlannedCoupon | None = None


# name, price with VAT, cost without VAT, stock (all amounts in grosz). One or two in each set earn almost nothing.
SAMPLES: dict[str, tuple[tuple[str, int, int, int], ...]] = {
    "coffee": (("Kawa ziarnista Brazylia 1 kg", 8900, 4100, 60), ("Kawa ziarnista Etiopia 250 g", 4900, 2300, 45),
               ("Espresso Blend 1 kg", 9900, 6900, 80), ("Kawa bezkofeinowa 250 g", 4500, 2500, 12),
               ("Zestaw kaw na prezent", 14900, 9200, 20), ("Młynek ręczny stalowy", 19900, 14800, 9),
               ("Dripper ceramiczny", 7900, 3400, 25), ("Filtry papierowe 100 szt.", 1900, 700, 200)),
    "cosmetics": (("Krem nawilżający 50 ml", 6900, 2100, 70), ("Serum z witaminą C 30 ml", 8900, 3200, 40),
                  ("Olejek do twarzy 30 ml", 7900, 4900, 18), ("Szampon naturalny 300 ml", 3900, 1700, 90),
                  ("Mydło ręcznie robione", 1900, 800, 150), ("Balsam do ciała 200 ml", 4900, 2900, 35),
                  ("Zestaw podróżny mini", 9900, 7300, 15), ("Peeling kawowy 200 g", 3500, 1300, 6)),
    "home": (("Świeca sojowa 200 ml", 4900, 1900, 80), ("Koc wełniany 130 x 170 cm", 24900, 17500, 14),
             ("Poszewka lniana 45 x 45 cm", 6900, 3100, 50), ("Wazon ceramiczny", 8900, 4300, 22),
             ("Deska do krojenia dąb", 11900, 8800, 17), ("Kubek kamionkowy 350 ml", 3900, 1600, 120),
             ("Lampka nocna", 15900, 9400, 8), ("Ręcznik kuchenny 2 szt.", 2900, 1900, 5)),
}


# The same products in English, in the same order.
ENGLISH: dict[str, tuple[str, ...]] = {
    "coffee": ("Brazil coffee beans 1 kg", "Ethiopia coffee beans 250 g", "Espresso blend 1 kg", "Decaf coffee 250 g",
               "Coffee gift set", "Steel hand grinder", "Ceramic dripper", "Paper filters, 100 pcs"),
    "cosmetics": ("Moisturising cream 50 ml", "Vitamin C serum 30 ml", "Face oil 30 ml", "Natural shampoo 300 ml",
                  "Handmade soap", "Body lotion 200 ml", "Mini travel set", "Coffee scrub 200 g"),
    "home": ("Soy candle 200 ml", "Wool blanket 130 x 170 cm", "Linen cushion cover 45 x 45 cm", "Ceramic vase",
             "Oak cutting board", "Stoneware mug 350 ml", "Bedside lamp", "Kitchen towels, 2 pcs"),
}


def sample_products(kind: str, language: str = "pl") -> list[TestProduct]:
    names = [row[0] for row in SAMPLES[kind]] if language == "pl" else ENGLISH[kind]
    return [TestProduct(name=name, price=price, cost=cost, stock=stock)
            for name, (_, price, cost, stock) in zip(names, SAMPLES[kind], strict=True)]


def code_for(name: str, taken: set[str]) -> str:
    plain = unicodedata.normalize("NFKD", name.replace("ł", "l").replace("Ł", "L")).encode("ascii", "ignore").decode()
    base = re.sub(r"[^A-Z0-9]+", "-", plain.upper()).strip("-")[:34].strip("-") or "PRODUKT"
    code, number = base, 2
    while code in taken:
        code, number = f"{base}-{number}", number + 1
    return code


def _priced(products: dict[str, dict[str, Any]], lines: list[tuple[str, int]], coupon: PlannedCoupon | None,
            delivery: Delivery) -> dict[str, Any]:
    """What the shopper pays, calculated with VAT inside the prices, the way a Polish WooCommerce shop does it."""
    items = [BasketItem(line_id=str(index), sku=sku, categories=[], quantity=qty, amount=products[sku]["price"] * qty)
             for index, (sku, qty) in enumerate(lines, 1)]
    coupons = []
    if coupon and coupon.value:
        field = "percent" if coupon.kind == "percent" else "amount"
        coupons = [KINDS[coupon.kind](**{"kind": coupon.kind, "code": "TEST", field: coupon.value})]
    paid = preview_coupons(CampaignBasket(as_of="2026-01-01", lines=items, coupons=coupons))["lines"]  # type: ignore[arg-type]
    basket = sum(paid.values())
    fee = 0 if delivery.free_from is not None and basket >= delivery.free_from else delivery.fee
    return {"paid": paid, "before": sum(item.amount for item in items), "basket": basket, "fee": fee,
            "charged": basket + fee}


def _order(number: int, at: datetime, products: dict[str, dict[str, Any]], lines: list[tuple[str, int]],
           priced: dict[str, Any]) -> SoldOrder:
    return SoldOrder(
        order_id=f"T-{number}", occurred_at=at, status="completed", shipping=net_amount(priced["fee"], VAT_BPS),
        charged=priced["charged"],
        lines=[SoldLine(line_id=str(index), sku=sku, label=products[sku]["name"], qty=qty,
                        net_sales=net_amount(priced["paid"][str(index)], VAT_BPS), unit_cost=products[sku]["cost"])
               for index, (sku, qty) in enumerate(lines, 1)])


def place_order(products: dict[str, dict[str, Any]], body: BasketInput, number: int,
                now: datetime) -> tuple[SoldOrder, dict[str, Any]]:
    lines = [(line.sku, line.qty) for line in body.lines]
    priced = _priced(products, lines, body.coupon, body)
    return _order(number, now, products, lines, priced), priced


# How busy a shop is in each hour of a day in Poland: quiet at night, busiest in the evening.
HOURS = (1, 1, 1, 1, 1, 2, 4, 7, 10, 13, 15, 15, 14, 13, 12, 13, 14, 15, 18, 22, 24, 20, 11, 4)


def _usual_time(at: datetime) -> datetime:
    """Moves a moment spread evenly over the day to a usual shopping time of the same day."""
    local = at.astimezone(WARSAW)
    share = (local.hour * 3600 + local.minute * 60 + local.second) / 86_400 * sum(HOURS)
    for hour, weight in enumerate(HOURS):
        if share < weight:
            return local.replace(hour=hour, minute=int(share / weight * 60), second=local.second).astimezone(UTC)
        share -= weight
    return at


def make_orders(products: dict[str, dict[str, Any]], body: OrdersInput, number: int, now: datetime,
                rng: random.Random, *, since: datetime | None = None,
                coupon: PlannedCoupon | None = None) -> list[SoldOrder]:
    """Sales spread over the last days: the first products sell best, most baskets are small."""
    skus = list(products)
    weights = [1 / (index + 1) ** 0.6 for index in range(len(skus))]
    coupon = coupon or PlannedCoupon(kind="percent", value=body.coupon_percent)
    seconds = (now - since).total_seconds() if since else body.days * 86400
    even = [now - timedelta(seconds=rng.uniform(min(60, seconds / 2), seconds)) for _ in range(body.count)]
    start = now - timedelta(seconds=seconds)
    moments = sorted(usual if start <= (usual := _usual_time(at)) < now else at for at in even)
    orders = []
    for offset, at in enumerate(moments):
        chosen: dict[str, int] = {}
        for sku in rng.choices(skus, weights, k=rng.choices((1, 2, 3), (60, 28, 12))[0]):
            chosen[sku] = rng.choices((1, 2, 3), (78, 17, 5))[0]
        lines = list(chosen.items())
        used = coupon if rng.random() * 100 < body.coupon_share else None
        order = _order(number + offset, at, products, lines, _priced(products, lines, used, body))
        if rng.random() * 100 < body.refund_share:
            order = _refunded(order, min(now, at + timedelta(days=rng.uniform(1, 10))), rng)
        orders.append(order)
    return orders


def _refunded(order: SoldOrder, at: datetime, rng: random.Random) -> SoldOrder:
    line = rng.choice(order.lines)
    if len(order.lines) == 1 and line.qty == 1:
        return order.model_copy(update={"status": "refunded"})
    refund = LineRefund(refund_id="R1", line_id=line.line_id, occurred_at=at, qty=1, amount=line.net_sales // line.qty)
    return order.model_copy(update={"refunds": [refund]})


def catalog(products: list[dict[str, Any]], today: date | None = None) -> list[CatalogDay]:
    """Today's prices and stock, and 30 earlier days at the lowest price the owner typed."""
    if not products:
        return []
    day = today or datetime.now(UTC).date()

    def snapshot(at: date, *, past: bool) -> CatalogDay:
        items = {}
        for row in products:
            price = (row["lowest"] if past else None) or row["price"]
            items[row["sku"]] = CatalogItem(net_unit_price=net_amount(price, VAT_BPS), stock=row["stock"],
                                            label=row["name"])
        return CatalogDay(source="snapshot", day=at.isoformat(), currency="PLN", items=items)  # type: ignore[arg-type]

    return [snapshot(day, past=False), *(snapshot(day - timedelta(days=back), past=True) for back in range(1, 31))]
