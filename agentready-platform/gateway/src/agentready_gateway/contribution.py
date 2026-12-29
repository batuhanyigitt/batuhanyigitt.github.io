"""One store-scoped, tax-exclusive order snapshot. All amounts are integer grosz."""
from bisect import bisect_right
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

Code = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")]
Money = Annotated[int, Field(ge=0, le=9_999_999_999)]


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    @field_validator("*", mode="before")
    @classmethod
    def parse_timestamp(cls, value, info):
        if info.field_name in {"occurred_at", "cost_valid_from"} and isinstance(value, str):
            return datetime.fromisoformat(value)
        return value


class Line(Snapshot):
    line_id: Code
    sku: Code
    variation_id: Code | None = None
    qty: int = Field(ge=1, le=100_000)
    net_sales: Money
    unit_cost_at_sale: Money | None = None
    cost_source: Literal["manual", "import", "woo"] | None = None
    cost_valid_from: AwareDatetime | None = None


class Refund(Snapshot):
    refund_id: Code
    amount: Money
    recovered_cost: Money
    extra_cost: Money


class Order(Snapshot):
    order_id: Code
    occurred_at: AwareDatetime
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    shipping_collected: Money
    carrier: Money
    payment: Money
    packaging: Money
    lines: list[Line] = Field(min_length=1, max_length=500)
    refunds: list[Refund] = Field(default_factory=list, max_length=500)


def unique[T: Snapshot](items: list[T], field: str) -> list[T]:
    # The authenticated store and single parent order already scope these IDs.
    seen: dict[str, T] = {}
    for item in items:
        if seen.setdefault(getattr(item, field), item) != item:
            raise ValueError(f"Conflicting {field} snapshots.")
    return list(seen.values())


class CostEntry(Snapshot):
    sku: Code
    variation_id: Code | None = None
    currency: Literal["PLN"]
    unit_cost: Money
    cost_source: Literal["manual", "import", "woo"]
    cost_valid_from: AwareDatetime


class CostHistory:
    def __init__(self, entries: list[CostEntry]):
        self.entries: dict[tuple[str, str | None], list[CostEntry]] = {}
        for entry in sorted(entries, key=lambda e: e.cost_valid_from):
            versions = self.entries.setdefault((entry.sku, entry.variation_id), [])
            if versions and versions[-1].cost_valid_from == entry.cost_valid_from:
                if entry != versions[-1]:
                    raise ValueError("Conflicting cost history for the same SKU, variation and time.")
                continue
            versions.append(entry)

    def resolve(self, line: Line, at: datetime) -> Line:
        if line.unit_cost_at_sale is not None:
            return line
        versions = self.entries.get((line.sku, line.variation_id), [])
        end = bisect_right(versions, at, key=lambda e: e.cost_valid_from)
        if not end:
            return line
        entry = versions[end - 1]
        return line.model_copy(update={"unit_cost_at_sale": entry.unit_cost, "cost_source": entry.cost_source,
                                       "cost_valid_from": entry.cost_valid_from})


def cost_issue(line: Line, at: datetime) -> str | None:
    if line.unit_cost_at_sale is None:
        return "missing_cost"
    if line.unit_cost_at_sale == 0:
        return "zero_cost"
    if not line.cost_source or not line.cost_valid_from or line.cost_valid_from > at:
        return "invalid_cost_snapshot"
    return None


def calculate(order: Order, store_currency: str) -> dict:
    lines = unique(order.lines, "line_id")
    refunds = unique(order.refunds, "refund_id")
    problems = [code for line in lines if (code := cost_issue(line, order.occurred_at))]
    missing = len(problems)
    issues = []
    if order.currency != "PLN" or store_currency != "PLN":
        issues.append("unsupported_currency")
    if missing:
        issues.append("incomplete_cost_snapshot")
        issues.extend(sorted(set(problems)))
    result = {"order_id": order.order_id, "currency": order.currency, "line_count": len(lines),
              "costed_lines": len(lines) - missing, "refund_count": len(refunds), "issues": issues}
    if issues:
        return {**result, "contribution": None, "breakdown": None,
                "net_revenue": None, "expenses": None, "margin_percent": None}

    sales = sum(line.net_sales for line in lines)
    cost = sum(line.qty * line.unit_cost_at_sale for line in lines if line.unit_cost_at_sale is not None)
    refunded = sum(r.amount for r in refunds)
    recovered = sum(r.recovered_cost for r in refunds)
    if refunded > sales + order.shipping_collected or recovered > cost:
        raise ValueError("Refund or recovered cost exceeds the original order.")
    breakdown = {"net_sales": sales, "shipping_collected": order.shipping_collected,
                 "goods": -cost, "carrier": -order.carrier, "payment": -order.payment,
                 "packaging": -order.packaging, "refunds": -refunded, "recovered_cost": recovered,
                 "extra_cost": -sum(r.extra_cost for r in refunds)}
    revenue = sales + order.shipping_collected - refunded
    amount = sum(breakdown.values())
    margin = None
    if revenue:
        margin = str((Decimal(amount) * 100 / Decimal(revenue)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    return {**result, "breakdown": breakdown, "contribution": amount, "net_revenue": revenue,
            "expenses": revenue - amount, "margin_percent": margin}


class ReturnEvent(Snapshot):
    order_id: Code
    refund_id: Code
    line_id: Code
    occurred_at: AwareDatetime
    qty: int = Field(ge=0, le=100_000)
    product_amount: Money
    shipping_amount: Money
    extra_cost: Money
    condition: Literal["resalable", "damaged", "unknown"]


def apply_returns(order: Order, events: list[ReturnEvent]) -> dict:
    """Match one immutable transaction per line event in this store/order snapshot."""
    lines = {line.line_id: line for line in order.lines}
    quantities = dict.fromkeys(lines, 0)
    amounts = dict.fromkeys(lines, 0)
    shipping = 0
    ledger = []
    refunds = []
    for event in sorted(unique(events, "refund_id"), key=lambda e: (e.occurred_at, e.refund_id)):
        key = event.line_id
        if key not in lines or event.order_id != order.order_id or event.occurred_at < order.occurred_at:
            raise ValueError("unmatched_return")
        line = lines[key]
        quantities[key] += event.qty
        amounts[key] += event.product_amount
        shipping += event.shipping_amount
        if quantities[key] > line.qty or amounts[key] > line.net_sales or shipping > order.shipping_collected:
            raise ValueError("excess_return")
        recovered = event.qty * line.unit_cost_at_sale if event.condition == "resalable" else 0
        refunds.append(Refund(refund_id=event.refund_id, amount=event.product_amount + event.shipping_amount,
                              recovered_cost=recovered, extra_cost=event.extra_cost))
        ledger.append({**event.model_dump(mode="json"), "recovered_cost": recovered})
    return {"ledger": ledger, "order_date": order.occurred_at.isoformat(),
            **calculate(order.model_copy(update={"refunds": refunds}), "PLN")}
