"""Apply a planned campaign to recorded orders. Amounts are net integer grosz unless a field says otherwise."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from functools import cache
from typing import Any, Literal, NamedTuple

from pydantic import Field, model_validator

from .contribution import Code, Money, Snapshot
from .insights import (
    BasketItem,
    CampaignBasket,
    FixedCoupon,
    FixedProductCoupon,
    PercentCoupon,
    customer_fee,
    displayed_amount,
    preview_coupons,
)

MAX_PRODUCTS = 100
KINDS = {"percent": PercentCoupon, "fixed": FixedCoupon, "fixed_product": FixedProductCoupon}


class PlannedCoupon(Snapshot):
    kind: Literal["percent", "fixed", "fixed_product"]
    # Percent, or grosz as the shop enters coupon amounts: gross when its prices include VAT.
    value: int = Field(ge=0, le=9_999_999_999)

    @model_validator(mode="after")
    def percent_range(self) -> PlannedCoupon:
        if self.kind == "percent" and self.value > 100:
            raise ValueError("A percentage cannot exceed 100")
        return self


class PlannedLine(Snapshot):
    line_id: Code
    sku: Code
    qty: int = Field(ge=1, le=100_000)
    net_sales: Money
    refunded: Money = 0


class PlannedCosts(Snapshot):
    """The known parts of an order's expenses. The payment fee is a share of what the shopper pays."""
    goods: Money = 0
    carrier: Money = 0
    packaging: Money = 0
    payment: Money = 0


class PlannedOrder(Snapshot):
    order_id: Code
    shipping: Money
    refunded_shipping: Money = 0
    expenses: Money
    costs: PlannedCosts | None = None
    lines: list[PlannedLine] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def parts_fit(self) -> PlannedOrder:
        if self.costs and sum(self.costs.model_dump().values()) > self.expenses:
            raise ValueError("The separate costs exceed the expenses")
        return self


class Plan(Snapshot):
    orders: list[PlannedOrder] = Field(min_length=1, max_length=500)
    scenario: Literal["coupons", "shipping"]
    # Percentage and per-product coupons take only this product. A basket coupon needs it in the basket.
    sku: Code | None = None
    coupons: list[PlannedCoupon] = Field(default_factory=list, max_length=2)
    sequential: bool = False
    vat_bps: int = Field(default=0, ge=0, le=10_000)
    threshold: Money = 0
    alternative_threshold: Money = 0
    fee: Money = 0


def _after(order: PlannedOrder, plan: Plan, coupons: list[PlannedCoupon]) -> dict[str, int]:
    """Net line amounts once the shop has applied these coupons."""
    others = sorted({line.sku for line in order.lines if plan.sku and line.sku != plan.sku})
    entered = []
    for index, coupon in enumerate(coupons):
        if not coupon.value:
            continue
        values = {"percent": coupon.value} if coupon.kind == "percent" else {"amount": coupon.value}
        entered.append(KINDS[coupon.kind](kind=coupon.kind, code=f"C{index}", **values,
                                          exclude_skus=[] if coupon.kind == "fixed" else others))
    lines = [BasketItem(line_id=line.line_id, sku=line.sku, categories=[], amount=line.net_sales, quantity=line.qty)
             for line in order.lines]
    result: dict[str, int] = preview_coupons(CampaignBasket(
        as_of="2000-01-01",  # type: ignore[arg-type]  # parsed by the field's validator
        lines=lines, coupons=entered, sequential=plan.sequential, price_vat_bps=plan.vat_bps,
    ))["lines"]
    return result


class Outcome(NamedTuple):
    earned: int
    refunded: int
    expenses: int


def _outcome(order: PlannedOrder, after: dict[str, int], shipping: int) -> Outcome:
    """A returned item is paid back at its campaign price, so its refund shrinks with the discount. Goods, delivery and
    packaging cost the same as before. The payment fee follows the amount that the shopper pays."""
    refunded = order.refunded_shipping + sum(
        (line.refunded * after[line.line_id] * 2 + line.net_sales) // (2 * line.net_sales)
        for line in order.lines if line.refunded and line.net_sales)
    paid = sum(after.values()) + shipping
    before = sum(line.net_sales for line in order.lines) + order.shipping
    expenses = order.expenses
    if order.costs and order.costs.payment and before:
        fee = order.costs.payment
        expenses += (fee * paid * 2 + before) // (2 * before) - fee
    return Outcome(paid - refunded - expenses, refunded, expenses)


STEPS = ("sales", "shipping", "refunds", "goods", "carrier", "packaging", "payment", "other", "profit")


def _steps(order: PlannedOrder, after: dict[str, int], shipping: int) -> dict[str, int]:
    """Where the money of one order goes, one cost at a time. The parts add up to the profit."""
    assert order.costs is not None
    result, costs = _outcome(order, after, shipping), order.costs
    fee = costs.payment + result.expenses - order.expenses
    return dict(zip(STEPS, (
        sum(after.values()), shipping, -result.refunded, -costs.goods, -costs.carrier, -costs.packaging, -fee,
        sum(costs.model_dump().values()) - order.expenses, result.earned), strict=True))


def compare(plan: Plan) -> dict:
    rows: list[dict[str, Any]] = []
    for order in plan.orders:
        if plan.sku and all(line.sku != plan.sku for line in order.lines):
            continue
        recorded_lines = {line.line_id: line.net_sales for line in order.lines}
        sales = sum(recorded_lines.values())
        recorded = _outcome(order, recorded_lines, order.shipping).earned
        row: dict[str, Any] = {"order_id": order.order_id, "sales": sales, "recorded": recorded,
                               "expenses": order.expenses}
        if plan.scenario == "coupons":
            both = _after(order, plan, plan.coupons)
            first = _after(order, plan, plan.coupons[:1]) if len(plan.coupons) > 1 and plan.coupons[1].value else both
            fewer = first if first is not both else recorded_lines
            lines, shipping = both, order.shipping
            row.update(first=sum(first.values()), second=sum(both.values()),
                       alternative=_outcome(order, fewer, order.shipping).earned)
        else:
            shown = sum(displayed_amount(value, plan.vat_bps) for value in recorded_lines.values())
            lines, shipping = recorded_lines, customer_fee(shown, plan.threshold, plan.fee)
            lower = customer_fee(shown, plan.alternative_threshold, plan.fee)
            row.update(shown=shown, alternative_shipping=lower,
                       alternative=_outcome(order, recorded_lines, lower).earned)
        result = _outcome(order, lines, shipping)
        row.update(shipping=shipping, refunded=result.refunded, current=result.earned)
        if order.costs:
            row["steps"] = {"before": _steps(order, recorded_lines, order.shipping),
                            "after": _steps(order, lines, shipping)}
        rows.append(row)
    before = sum(row["recorded"] for row in rows)
    after = sum(row["current"] for row in rows)
    # How many more orders like these earn the same. Impossible when an average order no longer earns anything.
    extra = (before * 100 + after - 1) // after - 100 if before > after > 0 else 0 if after >= before else None
    risks = sorted((row for row in rows if row["current"] < 0 or row["current"] < row["recorded"]),
                   key=lambda row: (row["current"], row["order_id"]))
    steps = {side: {name: sum(row["steps"][side][name] for row in rows) for name in STEPS}
             for side in ("before", "after")} if rows and all("steps" in row for row in rows) else None
    return {"count": len(rows), "change": after - before, "extra_orders_percent": extra, "steps": steps,
            "losses": sum(row["current"] < 0 for row in rows), "risks": risks[:3],
            "alternative_change": sum(row["alternative"] - row["recorded"] for row in rows)}


class SafeDiscountInput(Snapshot):
    orders: list[PlannedOrder] = Field(min_length=1, max_length=500)
    # Contribution that must remain, as a share of net revenue.
    target_percent: int = Field(default=10, ge=0, le=90)
    vat_bps: int = Field(default=0, ge=0, le=10_000)


def _highest(fits: Callable[[int], bool]) -> int | None:
    """The highest whole percentage that fits. A higher discount never earns more, so halving the range is enough."""
    if not fits(0):
        return None
    low, high = 0, 100
    while low < high:
        middle = (low + high + 1) // 2
        low, high = (middle, high) if fits(middle) else (low, middle - 1)
    return low


def _safe_row(orders: list[PlannedOrder], sku: str | None, body: SafeDiscountInput) -> dict[str, Any]:
    plan = Plan(orders=orders, scenario="coupons", sku=sku, vat_bps=body.vat_bps)

    @cache
    def outcome(percent: int) -> list[tuple[int, int]]:
        coupon = [PlannedCoupon(kind="percent", value=percent)]
        results = []
        for order in orders:
            result = _outcome(order, _after(order, plan, coupon), order.shipping)
            results.append((result.earned, result.earned + result.expenses))  # what remains, and its net revenue
        return results

    def on_target(percent: int) -> bool:
        results = outcome(percent)
        return sum(earned for earned, _ in results) * 100 >= body.target_percent * sum(total for _, total in results)

    fine_today = [index for index, (earned, _) in enumerate(outcome(0)) if earned >= 0]
    lines = [line for order in orders for line in order.lines if sku is None or line.sku == sku]
    earned = sum(value for value, _ in outcome(0))
    revenue = sum(total for _, total in outcome(0))
    target = _highest(on_target)
    no_new_loss = _highest(lambda percent: all(outcome(percent)[index][0] >= 0 for index in fine_today)
                           ) if fine_today else None
    return {"sku": sku, "orders": len(orders), "sold": sum(line.qty for line in lines),
            "sales": sum(line.net_sales for line in lines), "losing_today": len(orders) - len(fine_today),
            "margin_percent": round(earned * 100 / revenue, 1) if revenue > 0 else None,
            "on_target": target, "no_new_loss": no_new_loss,
            "safe": min(target, no_new_loss) if target is not None and no_new_loss is not None else None}


def safe_discounts(body: SafeDiscountInput) -> dict[str, Any]:
    """How far each product can be discounted, measured on the real baskets it was sold in. Every order keeps its own
    delivery, payment and packaging cost, so a cheap product in a small basket gets a lower limit."""
    baskets: dict[str, list[PlannedOrder]] = defaultdict(list)
    for order in body.orders:
        for sku in {line.sku for line in order.lines}:
            baskets[sku].append(order)
    popular = sorted(baskets, key=lambda sku: (-len(baskets[sku]), sku))
    products = [_safe_row(baskets[sku], sku, body) for sku in popular[:MAX_PRODUCTS]]
    return {"target_percent": body.target_percent, "all": _safe_row(body.orders, None, body), "products": products,
            "more_products": max(0, len(popular) - MAX_PRODUCTS)}


def _pln(value: int) -> str:
    return f"{value / 100:.2f} PLN"


def facts(plan: Plan, result: dict[str, Any]) -> dict[str, Any]:
    """What a hosted model may see about a campaign: the plan and its totals, no order."""
    limit = _safe_row([order for order in plan.orders if plan.sku is None or any(line.sku == plan.sku
                                                                                 for line in order.lines)],
                      plan.sku, SafeDiscountInput(orders=plan.orders, vat_bps=plan.vat_bps))
    data: dict[str, Any] = {"product": plan.sku or "all products", "orders": result["count"],
                            "change_in_profit": _pln(result["change"]), "orders_with_a_loss": result["losses"],
                            "margin_today_percent": limit["margin_percent"],
                            "highest_discount_that_keeps_a_10_percent_margin_and_adds_no_loss": limit["safe"]}
    more = result["extra_orders_percent"]
    data["more_orders_needed_for_the_same_profit"] = "impossible at this price" if more is None else f"{more}%"
    if plan.scenario == "shipping":
        return {**data, "free_shipping_from": _pln(plan.threshold), "customer_pays_below": _pln(plan.fee),
                "other_threshold": _pln(plan.alternative_threshold),
                "change_in_profit_with_other_threshold": _pln(result["alternative_change"])}
    names = {"percent": "% off", "fixed": "off the basket", "fixed_product": "off each piece"}
    used = [coupon for coupon in plan.coupons if coupon.value]
    data["coupons"] = [f"{coupon.value}{names[coupon.kind]}" if coupon.kind == "percent"
                       else f"{_pln(coupon.value)} {names[coupon.kind]}" for coupon in used]
    if len(used) == 2:
        data["change_in_profit_with_only_the_first_coupon"] = _pln(result["alternative_change"])
    return data
