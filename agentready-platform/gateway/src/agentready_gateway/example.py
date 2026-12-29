"""A finished example shop in one step: products, a year of sales, a sale that lost money, costs and a goal."""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from typing import Any

from . import advice, connector, outlook, testshop
from .campaign import PlannedCoupon
from .db import Platform

NAMES = {"en": "Example coffee shop", "pl": "Przykładowy sklep z kawą"}
WORDS = {"en": ("Weekend sale", "Shop software"), "pl": ("Weekendowa promocja", "Oprogramowanie sklepu")}
INVOICES = {"en": ("Roastery, invoice {}", "Office coffee for Nowa Sp. z o.o."),
            "pl": ("Palarnia, faktura {}", "Kawa do biura Nowa Sp. z o.o.")}
# What the owner of the example said on the accounting pages. Nothing of it changes the profit pages.
BOOKS = {"cash": 1_850_000, "reserve": 300_000, "owner_pay": 150_000, "tax_form": "flat"}
SUPPLIES = (980_000, 940_000, 1_010_000)  # the newest first
ORDER_COSTS = {"carrier": 1300, "packaging": 150, "payment_bps": 150}
GOAL = 300_000
# Orders in each of the months before the last eight weeks, the newest first. The shop grows and has a weak summer.
EARLIER = (128, 117, 104, 88, 79, 84, 92, 85, 77, 70, 66)


def existing(stores: list[dict[str, Any]]) -> int | None:
    return next((store["id"] for store in stores if store["kind"] == "test" and store["name"] in NAMES.values()), None)


def build(platform: Platform, organization_id: int, user_id: int, language: str, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    store = platform.create_store(organization_id, NAMES[language], "PLN", kind="test")
    platform.save_costs(store, user_id, order_costs=ORDER_COSTS, products={}, labels={}, correct_past=False)
    products: dict[str, dict[str, Any]] = {}
    for product in testshop.sample_products("coffee", language):
        sku = testshop.code_for(product.name, set(products))
        products[sku] = {**product.model_dump(), "sku": sku}
    platform.save_test_products(store, list(products.values()))

    # The same numbers every time, so that a guide or a film about the example stays true.
    chance = random.Random(24)
    today = advice.today(now)
    first, last = today - timedelta(days=7), today - timedelta(days=1)
    starts, ends = advice.day_start(first), advice.day_start(today)
    # In the second month another product sells best and one stops selling, so the sales check has something to find.
    names = list(products)
    later = {sku: products[sku] for sku in (names[6], *names[:3], names[4], names[7], names[3])}
    half = starts - timedelta(days=23)
    usual = testshop.make_orders(products, testshop.OrdersInput(count=155), 1001, half, chance,
                                 since=starts - timedelta(days=54))
    usual += testshop.make_orders(later, testshop.OrdersInput(count=115), 1001 + len(usual), starts, chance, since=half)
    sale = testshop.make_orders(later, testshop.OrdersInput(count=52, coupon_share=100), 1001 + len(usual), ends,
                                chance, since=starts, coupon=PlannedCoupon(kind="percent", value=25))
    # Older sales have a dice of their own, so that they change nothing in the last two months.
    long_ago = random.Random(12)
    end, history = starts - timedelta(days=54), []
    for number, count in enumerate(EARLIER):
        begin = end - timedelta(days=30)
        history += testshop.make_orders(products, testshop.OrdersInput(count=count), 3001 + 200 * number, end, long_ago,
                                        since=begin)
        end = begin
    orders = [order.model_dump(mode="json") for order in history + usual + sale]
    for start in range(0, len(orders), 200):
        platform.save_orders(store, orders[start:start + 200], [], connector.oldest_kept())

    campaign, software = WORDS[language]
    platform.add_campaign(store, {"name": campaign, "kind": "percent", "value": 25, "ad_spend": 30_000,
                                  "starts": first, "ends": last})
    platform.add_expense(store, {"name": software, "category": "software", "amount": 12_900, "monthly": True,
                                 "starts": outlook.shift(today, -11), "vat": 23})
    platform.save_goal(store, GOAL)
    supplier, cafe = INVOICES[language]
    for number, amount in enumerate(SUPPLIES):
        written = outlook.shift(today, -number) if number else today - timedelta(days=9)
        platform.add_bill(store, {"name": supplier.format(118 - 3 * number), "category": "goods", "amount": amount,
                                  "starts": written, "vat": 23, "due": written + timedelta(days=14),
                                  "paid_on": written + timedelta(days=12) if number else None})
    platform.add_bill(store, {"name": cafe, "category": "income", "amount": 120_000, "vat": 23,
                              "starts": today - timedelta(days=20), "due": today - timedelta(days=6), "paid_on": None})
    platform.save_accounting(store, {**BOOKS, "cash_on": today.isoformat()})
    return store
