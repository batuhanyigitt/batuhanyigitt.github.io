"""Orders sent by the WordPress connector: sales lines only, never customer data. Amounts are net integer grosz."""
from __future__ import annotations

import base64
import csv
import json
from collections import Counter
from datetime import UTC, date, datetime
from io import StringIO
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, model_validator

from . import insights
from .contribution import Code, CostEntry, Money, ReturnEvent, Snapshot

KEEP_DAYS = 761  # 25 months: a year, the year before, and the month that runs now
RECENT_DAYS = 90  # what the pages about products, sales and campaigns look at
REPORT_ORDERS = 500
Label = Annotated[str, Field(max_length=120)]


def code(url: str, store_id: int, key: str) -> str:
    """Everything the plugin needs, in one line to copy. It holds the key, so it is shown once, like the key."""
    parts = json.dumps({"url": url, "store": str(store_id), "key": key}, separators=(",", ":"))
    return "AR1-" + base64.urlsafe_b64encode(parts.encode()).decode().rstrip("=")


class SoldLine(Snapshot):
    line_id: Code
    sku: Code
    label: Label = ""
    qty: int = Field(ge=1, le=100_000)
    net_sales: Money
    unit_cost: Money | None = None


class LineRefund(Snapshot):
    refund_id: Code
    line_id: Code
    occurred_at: AwareDatetime
    qty: int = Field(ge=0, le=100_000)
    amount: Money
    shipping: Money = 0


class SoldOrder(Snapshot):
    order_id: Code
    occurred_at: AwareDatetime
    status: Literal["processing", "completed", "refunded"]
    shipping: Money  # shipping and fees charged to the shopper, net
    charged: Money  # what the shopper paid, gross: payment fees are a share of it
    lines: list[SoldLine] = Field(min_length=1, max_length=500)
    refunds: list[LineRefund] = Field(default_factory=list, max_length=500)
    # A refund that WooCommerce does not assign to products cannot be placed in a profit report.
    refund_unassigned: bool = False


class OrderBatch(Snapshot):
    currency: Literal["PLN"]
    orders: list[SoldOrder] = Field(max_length=200)
    removed: list[Code] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def distinct(self) -> OrderBatch:
        ids = [order.order_id for order in self.orders] + self.removed
        if not ids or len(set(ids)) != len(ids):
            raise ValueError("Send each order once")
        return self


class OrderCosts(Snapshot):
    """Costs of every order that WooCommerce does not know."""
    carrier: Money = 0
    packaging: Money = 0
    payment_bps: int = Field(default=0, ge=0, le=10_000)


class CostsInput(Snapshot):
    order_costs: OrderCosts | None = None
    # None removes a saved cost.
    products: dict[Code, Annotated[int, Field(gt=0, le=9_999_999_999)] | None] = Field(default_factory=dict,
                                                                                    max_length=5000)
    labels: dict[Code, Label] = Field(default_factory=dict, max_length=5000)
    # A changed cost normally counts from today. True corrects a mistake in all earlier sales too.
    correct_past: bool = False


class ReportInput(Snapshot):
    days: int = Field(default=30, ge=1, le=KEEP_DAYS)


def _csv(orders: list[SoldOrder], costs: OrderCosts) -> str:
    out = StringIO()
    rows = csv.writer(out, lineterminator="\n")
    rows.writerow(insights.BASKET_HEADER.split(","))
    for order in orders:
        at = order.occurred_at.isoformat()
        payment = (order.charged * costs.payment_bps + 5000) // 10_000
        for line in order.lines:
            known = bool(line.unit_cost)
            rows.writerow([order.order_id, line.line_id, line.sku, "", line.qty, line.net_sales,
                           line.unit_cost if known else "", "woo" if known else "", at if known else "", at, "PLN",
                           order.shipping, costs.carrier, payment, costs.packaging])
    return out.getvalue()


def _returns(order: SoldOrder) -> list[ReturnEvent]:
    # WooCommerce does not record whether a returned item can be sold again, so no cost is recovered.
    return [ReturnEvent(order_id=order.order_id, refund_id=f"{part.refund_id}-{part.line_id}", line_id=part.line_id,
                        occurred_at=part.occurred_at, qty=part.qty, product_amount=part.amount,
                        shipping_amount=part.shipping, extra_cost=0, condition="unknown")
            for part in order.refunds]


def report(payloads: list[dict], costs: OrderCosts, saved: list[dict]) -> dict:
    """The same calculation as an uploaded CSV, over the stored orders. A cost recorded by WooCommerce at the time
    of sale wins. Saved product costs fill the gaps."""
    usable: list[SoldOrder] = []
    left_out = []
    rows = 0
    for payload in payloads:
        order = SoldOrder.model_validate(payload)
        rows += len(order.lines)
        reason = ("fully_refunded" if order.status == "refunded" else
                  "refund_without_products" if order.refund_unassigned else
                  "too_many_lines" if rows > 5000 else None)
        if reason:
            left_out.append({"order_id": order.order_id, "line": 0, "reason": reason, "rows": len(order.lines)})
        else:
            usable.append(order)
    if not usable:
        return {"accepted_orders": 0, "review_orders": len(left_out), "review": left_out, "orders": [],
                "contribution": None, "labels": {}, "missing_costs": [],
                "quality": {"valid_orders": 0, "incomplete_orders": 0, "rejected_orders": 0,
                            "coverage_percent": None, "fixes": []}}
    history = [CostEntry(sku=row["sku"], currency="PLN", unit_cost=row["unit_cost"], cost_source="manual",
                         cost_valid_from=row["valid_from"]) for row in saved]
    known = {row["sku"] for row in saved}
    result = insights.batch_report(_csv(usable, costs), "PLN", 0, REPORT_ORDERS,
                                   [event for order in usable for event in _returns(order)], history)
    labels = {line.sku: line.label for order in usable for line in order.lines if line.label}
    missing = Counter({line.sku: 0 for order in usable for line in order.lines
                       if not line.unit_cost and line.sku not in known})
    for order in usable:
        for line in order.lines:
            if line.sku in missing:
                missing[line.sku] += line.qty
    return {**result, "review": left_out + result["review"], "review_orders": len(left_out) + result["review_orders"],
            "labels": labels, "missing_costs": [{"sku": sku, "label": labels.get(sku, ""), "sold": sold}
                                                for sku, sold in missing.most_common(200)]}


class ProductCoupon(Snapshot):
    kind: Literal["percent", "fixed_product"]
    value: int = Field(gt=0, le=9_999_999_999)


class CatalogCheck(Snapshot):
    coupons: list[ProductCoupon] = Field(default_factory=list, max_length=2)
    sequential: bool = False
    price_vat_bps: int = Field(default=0, ge=0, le=10_000)
    sold: dict[Code, Annotated[int, Field(ge=0, le=100_000_000)]] = Field(min_length=1, max_length=5000)


def check_catalog(body: CatalogCheck, days: list[insights.CatalogDay]) -> dict:
    """Compare campaign prices with observed prices, and stock with the units sold in the reviewed orders."""
    if not days:
        return {"day": None, "observed_days": 0, "missing": len(body.sold), "items": []}
    latest = max(days, key=lambda snapshot: snapshot.day)
    earlier = [snapshot for snapshot in days if snapshot.day < latest.day]
    coupons: list[insights.AnyCoupon] = [
        insights.PercentCoupon(kind="percent", code=f"C{index}", percent=min(coupon.value, 100))
        if coupon.kind == "percent"
        else insights.FixedProductCoupon(kind="fixed_product", code=f"C{index}", amount=coupon.value)
        for index, coupon in enumerate(body.coupons)]
    items = []
    missing = 0
    for sku, sold in body.sold.items():
        product = latest.items.get(sku)
        if product is None:
            missing += 1
            continue
        price = product.net_unit_price
        line = insights.BasketItem(line_id="item", sku=sku, categories=[], amount=price)
        campaign = insights.preview_coupons(insights.CampaignBasket(
            as_of=latest.day.isoformat(),  # type: ignore[arg-type]  # parsed by the field's validator
            lines=[line], coupons=coupons, sequential=body.sequential,
            price_vat_bps=body.price_vat_bps))["subtotal"]
        seen = [snapshot.items[sku].net_unit_price for snapshot in earlier if sku in snapshot.items]
        lowest = min(seen) if seen else None
        items.append({"sku": sku, "label": product.label, "price": price, "campaign_price": campaign,
                      "lowest_seen": lowest, "days_seen": len(seen), "stock": product.stock, "sold": sold,
                      "stock_short": product.stock is not None and product.stock < sold,
                      "not_a_new_low": lowest is not None and campaign >= lowest})
    items.sort(key=lambda row: (not row["stock_short"], not row["not_a_new_low"], -row["sold"], row["sku"]))
    return {"day": latest.day, "observed_days": len(earlier), "missing": missing, "items": items[:200]}


def oldest_kept(today: date | None = None) -> datetime:
    return _days_before(today, KEEP_DAYS)


def recent_from(today: date | None = None) -> datetime:
    return _days_before(today, RECENT_DAYS)


def _days_before(today: date | None, days: int) -> datetime:
    day = today or datetime.now(UTC).date()
    return datetime.fromordinal(day.toordinal() - days).replace(tzinfo=UTC)
