"""Read-only legacy insights and versioned CSV contribution previews."""
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from io import StringIO
from time import perf_counter
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from . import contribution


class InsightInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    data: str = Field(min_length=1, max_length=100000)
    discount: int = Field(ge=0, le=100)


HEADER = "order,buyer,sku,units,stock,subtotal,cost,shipping,quoted,charged"
ID = re.compile(r"[A-Za-z0-9_-]{1,40}")
AMOUNT = re.compile(r"[0-9]{1,8}(?:\.[0-9]{1,2})?")


def analyze(body: InsightInput, currency: str) -> dict:
    rows = csv.reader(StringIO(body.data.strip()), strict=True)
    if next(rows, []) != HEADER.split(","):
        raise ValueError("Use the sample CSV header in the same order.")
    buyers = Counter()
    sales = Counter()
    stock = {}
    seen = set()
    losses, discrepancies = [], []
    revenue = contribution = scenario = Decimal(0)
    for index, row in enumerate(rows, 2):
        if index > 501:
            raise ValueError("Use at most 500 orders.")
        try:
            _validate_legacy(row)
        except ValueError:
            raise ValueError(f"Check IDs, units, stock and non-negative amounts on line {index}.") from None
        order, buyer, sku = row[:3]
        if order in seen:
            raise ValueError(f"Duplicate order on line {index}. Use one row per order.")
        seen.add(order)
        units, remaining = map(int, row[3:5])
        if stock.setdefault(sku, remaining) != remaining:
            raise ValueError(f"Conflicting current stock on line {index}.")
        subtotal, cost, shipping, quoted, charged = map(Decimal, row[5:])
        if subtotal > charged:
            raise ValueError(f"Net merchandise exceeds the paid total on line {index}.")
        buyers[buyer] += 1
        sales[sku] += units
        net = charged - shipping - cost
        revenue += charged
        contribution += net
        scenario += net - (subtotal * body.discount / 100).quantize(Decimal("0.01"))
        if net < 0:
            losses.append((-net, order))
        if quoted != charged:
            discrepancies.append((abs(quoted - charged), order, quoted, charged))
    if not seen:
        raise ValueError("Include at least one order below the header.")

    def cash(n):
        return f"{n:,.2f} {currency}"

    cover = sorted((30 * stock[key] / count, key) for key, count in sales.items())
    low = [(days, sku) for days, sku in cover if days <= 7]
    repeat = sum(count > 1 for count in buyers.values())
    tasks = []
    for _, order, quoted, charged in sorted(discrepancies, reverse=True)[:3]:
        tasks.append(f"Reconcile {order} · quoted {cash(quoted)}, paid {cash(charged)}. Verify tax and shipping.")
    for loss, order in sorted(losses, reverse=True)[:3]:
        tasks.append(f"Check costs on {order} · negative contribution of {cash(loss)}.")
    for days, sku in low[:3]:
        tasks.append(f"Review replenishment for {sku} · {stock[sku]} left, "
                     f"{sales[sku]} sold in 30 days, {days:.1f} days of cover.")
    if scenario < 0:
        tasks.append("Review the proposed discount before launch. The simulated contribution is negative.")
    return {
        "orders": len(seen), "revenue": cash(revenue), "contribution": cash(contribution),
        "scenario": cash(scenario), "discount": body.discount,
        "loss": cash(sum(value for value, _ in losses)), "negative": len(losses),
        "buyers": len(buyers), "repeat": repeat, "mismatches": len(discrepancies),
        "low": len(low), "skuCount": len(stock), "tasks": tasks,
        "facts": {"worst_order": max(losses)[1] if losses else None,
                  "worst_loss": cash(max(losses)[0]) if losses else cash(Decimal(0)),
                  "first_out": cover[0][1], "first_out_days": f"{cover[0][0]:.1f}",
                  "discount_cost": cash(contribution - scenario)},
        "answers": {
            "Which order lost the most?": (f"{max(losses)[1]} · {cash(max(losses)[0])} below cost."
                                          if losses else "No negative contribution in this sample."),
            "Which item will run out first?": f"{cover[0][1]} · {cover[0][0]:.1f} days at the 30-day sales rate.",
            "How many customers returned?": f"{repeat} of {len(buyers)} buyers ordered twice or more "
                                            f"({repeat/len(buyers):.1%}).",
            "What does this discount cost?": f"{cash(contribution - scenario)} at unchanged volume and costs.",
        },
    }


class BatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    data: str = Field(min_length=1, max_length=1_000_000)
    cost_history: list[contribution.CostEntry] = Field(default_factory=list, max_length=5000)
    returns: list[contribution.ReturnEvent] = Field(default_factory=list, max_length=500)


def displayed_amount(net: int, vat_bps: int) -> int:
    return net + (net * vat_bps + 5000) // 10000


class ReplayInput(BatchInput):
    display_vat_bps: int = Field(default=0, ge=0, le=10000)
    start: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    end: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    timezone: str = Field(pattern=r"^[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+)*$", max_length=80)
    cost_version: contribution.Code
    shipping_fee: int | None = Field(default=None, gt=0, le=1000000)
    rules: Literal["baseline-v1"] = "baseline-v1"


BASKET_HEADER = (
    "order_id,line_id,sku,variation_id,qty,net_sales,unit_cost_at_sale,cost_source,cost_valid_from,"
    "occurred_at,currency,shipping_collected,carrier,payment,packaging"
)


def _basket_row(row: list[str]) -> contribution.Order:
    def number(value: str) -> int:
        if not re.fullmatch(r"[0-9]{1,10}", value):
            raise ValueError("Invalid integer")
        return int(value)

    order, key, sku, variation, qty, sales, cost, source, valid, date, currency, shipping, carrier, fee, pack = row
    line = contribution.Line(line_id=key, sku=sku, variation_id=variation or None, qty=number(qty),
                             net_sales=number(sales), unit_cost_at_sale=number(cost) if cost else None,
                             cost_source=source or None, cost_valid_from=valid or None)
    return contribution.Order(order_id=order, occurred_at=date, currency=currency, lines=[line],
                              shipping_collected=number(shipping), carrier=number(carrier),
                              payment=number(fee), packaging=number(pack))


def _validate_legacy(row: list[str]) -> None:
    if (len(row) != 10 or not all(ID.fullmatch(v) for v in row[:3])
            or not all(re.fullmatch(r"[0-9]{1,6}", v) for v in row[3:5])
            or not int(row[3]) or not all(AMOUNT.fullmatch(v) for v in row[5:])):
        raise ValueError("Invalid legacy row")


def _legacy_net(row: list[str]) -> int:
    _validate_legacy(row)
    subtotal, cost, shipping, _, charged = map(Decimal, row[5:])
    if subtotal > charged:
        raise ValueError("Invalid subtotal")
    return int((charged - shipping - cost) * 100)


def batch_report(data: str, currency: str, offset: int, limit: int,
                 returns: list[contribution.ReturnEvent] | None = None,
                 cost_history: list[contribution.CostEntry] | None = None, *,
                 replay_rows: list[dict] | None = None) -> dict:
    history = contribution.CostHistory(cost_history or [])
    if cost_history and data.removeprefix("\ufeff").startswith(HEADER):
        raise ValueError("Cost history requires a multi-item CSV.")
    reader = csv.reader(StringIO(data.removeprefix("\ufeff"), newline=""), strict=True)
    header = next(reader, [])
    legacy = header == HEADER.split(",")
    if not legacy and header != BASKET_HEADER.split(","):
        raise ValueError(f"Expected CSV columns in this order: {HEADER} or {BASKET_HEADER}")

    # Keep only bounded records, including nonadjacent lines of the same order.
    groups = defaultdict(list)
    for count, row in enumerate(reader, 1):
        if count > 5000:
            raise ValueError("Use at most 5000 data rows.")
        if not row or not ID.fullmatch(row[0]):
            raise ValueError(f"Cannot identify the order on line {reader.line_num}.")
        groups[row[0]].append((reader.line_num, row))
    if not groups:
        raise ValueError("Include at least one order.")

    if legacy and replay_rows is not None:
        raise ValueError("Historical replay requires a v2 CSV.")
    if legacy and returns:
        raise ValueError("Returns require a multi-item CSV.")
    by_order = defaultdict(list)
    for event in returns or []:
        by_order[event.order_id].append(event)
    accepted = duplicates = rejected = total = orders = 0
    details = []
    review = []
    fixes = []
    incomplete = 0
    for order_id, records in groups.items():
        seen = {}
        basket = None
        net = None
        reason = None
        issue = None
        issue_line = 0
        for index, row in records:
            error_line = index
            if replay_rows is not None and len(row) == 15 and not row[5]:
                if basket is None:
                    try:
                        basket = _basket_row(row[:5] + ["0"] + row[6:])
                    except ValueError:
                        reason = "invalid_row"
                        break
                reason = "missing_sale_price"
                break
            try:
                if legacy:
                    net = _legacy_net(row)
                    key = "1"
                else:
                    parsed = _basket_row(row)
                    key = parsed.lines[0].line_id
                    if parsed.currency == "PLN":
                        parsed.lines[0] = history.resolve(parsed.lines[0], parsed.occurred_at)
                    if basket and basket.currency != parsed.currency:
                        reason = "currency_mismatch"
                        break
                    if basket is None:
                        basket = parsed
                    elif row[9:] != records[0][1][9:]:
                        reason = "conflicting_order"
                        break
                    elif key not in seen:
                        basket.lines.append(parsed.lines[0])
            except ValueError:
                reason = "invalid_row"
                break
            if seen.setdefault(key, row) != row:
                reason = "conflicting_line"
                break
            if len(seen) > 500:
                reason = "too_many_lines"
                break
            if issue is None:
                if currency != "PLN":
                    issue = "currency_mismatch"
                elif basket and basket.currency != "PLN":
                    issue = "unknown_exchange_rate"
                elif basket:
                    issue = contribution.cost_issue(parsed.lines[0], basket.occurred_at)
                elif Decimal(row[6]) == 0:
                    issue = "zero_cost"
                issue_line = index

        if not reason and issue:
            reason = ("unsupported_currency" if issue in {"currency_mismatch", "unknown_exchange_rate"}
                      else "incomplete_cost_snapshot")
            error_line = issue_line
            incomplete += 1
        if not reason and basket:
            try:
                report = contribution.apply_returns(basket, by_order.get(order_id, []))
            except ValueError as exc:
                reason = str(exc) if str(exc) in {"unmatched_return", "excess_return"} else "conflicting_return"
        if reason:
            fixes.append({"order_id": order_id, "line": error_line,
                          "code": issue if reason in {"unsupported_currency", "incomplete_cost_snapshot"} else reason})
            if replay_rows is not None:
                excluded = {"order_id": order_id, "excluded": fixes[-1]["code"], "eligible": False}
                if basket:
                    excluded["occurred_at"] = basket.occurred_at
                replay_rows.append(excluded)
            rejected += len(records)
            review.append({"order_id": order_id, "line": error_line, "reason": reason, "rows": len(records)})
            continue
        if basket:
            net = report["contribution"]
            if replay_rows is not None:
                trial = unchanged_contribution(basket, report["ledger"])
                replay_rows.append({"order_id": order_id, "occurred_at": basket.occurred_at,
                                    "subtotal": sum(line.net_sales for line in basket.lines),
                                    "reference": net, "trial": trial, "difference": trial - net,
                                    "eligible": trial == net})
            if offset <= orders < offset + limit:
                report["order_total"] = report["breakdown"]["net_sales"] + basket.shipping_collected
                report["cost_basis"] = [
                    {**line.model_dump(mode="json"), "goods_cost": line.qty * line.unit_cost_at_sale}
                    for line in basket.lines
                ]
                details.append(report)
        total += net
        orders += 1
        accepted += len(seen)
        duplicates += len(records) - len(seen)

    pending = sorted(by_order.keys() - groups.keys())
    valid = orders + incomplete
    percent = str((Decimal(orders) * 100 / valid).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) if valid else None
    return {"quality": {"valid_orders": valid, "incomplete_orders": incomplete,
                        "rejected_orders": len(groups) - valid, "coverage_percent": percent,
                        "fixes": fixes[offset:offset + limit]},
            "pending_count": len(pending), "pending_orders": pending[offset:offset + limit],
            "next_pending_offset": offset + limit if offset + limit < len(pending) else None,
            "format": "v1" if legacy else "v2", "currency": "PLN", "input_rows": accepted + rejected + duplicates,
            "accepted_rows": accepted, "duplicate_rows": duplicates, "rejected_rows": rejected,
            "accepted_orders": orders, "review_orders": len(review), "contribution": total if orders else None,
            "orders": details, "next_order_offset": offset + limit if not legacy and offset + limit < orders else None,
            "review": review[offset:offset + limit],
            "next_offset": offset + limit if offset + limit < len(review) else None}


def unchanged_contribution(order: contribution.Order, ledger: list[dict]) -> int:
    """Rebuild from discounted line amounts, without reapplying coupons or order fees."""
    goods_margin = sum(line.net_sales - line.qty * line.unit_cost_at_sale for line in order.lines)
    adjustments = sum(event["recovered_cost"] - event["product_amount"] - event["shipping_amount"]
                      - event["extra_cost"] for event in ledger)
    return goods_margin + order.shipping_collected - order.carrier - order.payment - order.packaging + adjustments


def replay(body: ReplayInput, store_id: int, offset: int, limit: int) -> dict:
    start, end = date.fromisoformat(body.start), date.fromisoformat(body.end)
    if start > end:
        raise ValueError("Reversed period")
    try:
        zone = ZoneInfo(body.timezone)
    except ZoneInfoNotFoundError:
        raise ValueError("Unknown time zone") from None

    snapshot = {"store_id": store_id, **body.model_dump(mode="json", exclude={"shipping_fee"})}
    identity = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
    rows: list[dict] = []
    batch = batch_report(body.data, "PLN", 0, 0, body.returns, body.cost_history, replay_rows=rows)
    selected = []
    for row in sorted(rows, key=lambda item: item["order_id"]):
        if "occurred_at" in row and not start <= row["occurred_at"].astimezone(zone).date() <= end:
            continue
        selected.append(row)
    calculated = [row for row in selected if "difference" in row]
    mismatches = sum(not row["eligible"] for row in calculated)
    scenario = {}
    if body.shipping_fee is not None:
        if mismatches or not calculated:
            raise ValueError("A matching baseline is required")
        for row in calculated:
            subtotal = displayed_amount(row["subtotal"], body.display_vat_bps)
            low = customer_fee(subtotal, 15000, body.shipping_fee)
            high = customer_fee(subtotal, 20000, body.shipping_fee)
            row.update(fee_150=low, fee_200=high, contribution_change=high - low)
        scenario["shipping"] = {
            "fee": body.shipping_fee, "affected": sum(bool(r["contribution_change"]) for r in calculated),
            "change": sum(r["contribution_change"] for r in calculated),
            "basis": "All products after discounts, excluding tax, before returns. Equal qualifies.",
            "assumption": "Order volume, carrier costs and payment fees stay fixed. Lost orders are unknown.",
        }
    else:
        for row in calculated:
            row.pop("subtotal")
    return {**scenario, "snapshot_id": identity, "store_id": store_id, "currency": "PLN", "rules": body.rules,
            "cost_version": body.cost_version, "start": body.start, "end": body.end, "timezone": body.timezone,
            "compared": len(calculated), "excluded": len(selected) - len(calculated),
            "outside_period": len(rows) - len(selected), "pending_returns": batch["pending_count"],
            "mismatches": mismatches, "matched": bool(calculated) and not mismatches,
            "reference": sum(row["reference"] for row in calculated) if calculated else None,
            "trial": sum(row["trial"] for row in calculated) if calculated else None,
            "items": selected[offset:offset + limit],
            "next_offset": offset + limit if offset + limit < len(selected) else None}


def customer_fee(subtotal: int, threshold: int, fee: int) -> int:
    return 0 if subtotal >= threshold else fee


class Offer(contribution.Snapshot):
    sku: contribution.Code
    list_price: contribution.Money = Field(gt=0)
    cost: contribution.Money


class ShippingRule(contribution.Snapshot):
    display_vat_bps: int = Field(default=0, ge=0, le=10000)
    threshold: contribution.Money = Field(gt=0)
    fee: contribution.Money


class OptimizerInput(contribution.Snapshot):
    products: list[Offer] = Field(min_length=1, max_length=500)
    target_percent: int = Field(ge=0, le=100)
    step_percent: int = Field(ge=1, le=100)
    max_percent: int = Field(ge=0, le=100)
    shipping: ShippingRule | None = None


def optimize_offer(product: Offer, body: OptimizerInput) -> dict:
    candidates = []
    best = None
    rule = body.shipping
    for discount in range(0, body.max_percent + 1, body.step_percent):
        price = (product.list_price * (100 - discount) + 50) // 100
        fee = customer_fee(displayed_amount(price, rule.display_vat_bps), rule.threshold, rule.fee) if rule else 0
        revenue = price + fee
        margin = revenue - product.cost
        reason = None
        if not revenue:
            reason = "zero_revenue"
        elif margin * 100 < revenue * body.target_percent:
            reason = "below_target"
        else:
            best = len(candidates)
        candidates.append({"discount_percent": discount, "price": price, "shipping": fee,
                           "revenue": revenue, "cost": product.cost, "contribution": margin, "reason": reason})
    return {"sku": product.sku, "candidates": candidates,
            "best": candidates[best] if best is not None else None,
            "next_rejected": candidates[best + 1] if best is not None and best + 1 < len(candidates) else None,
            "reason": "no_discount_meets_target" if best is None else None}


def optimize(body: OptimizerInput, offset: int, limit: int) -> dict:
    items = [optimize_offer(product, body) for product in body.products[offset:offset + limit]]
    exceptions = StringIO()
    writer = csv.writer(exceptions)
    writer.writerow(["sku", "reason"])
    for item in items:
        if item["reason"]:
            sku = item["sku"]
            writer.writerow(["'" + sku if sku.startswith("-") else sku, item["reason"]])
    return {"currency": "PLN", "items": items, "exceptions_csv": exceptions.getvalue(),
            "next_offset": offset + limit if offset + limit < len(body.products) else None}


class BasketItem(contribution.Snapshot):
    quantity: int = Field(default=1, ge=1, le=100000)
    stock: int | None = Field(default=None, ge=0)
    daily_prices: dict[str, contribution.Money] = Field(default_factory=dict, max_length=365)

    line_id: contribution.Code
    sku: contribution.Code
    categories: list[contribution.Code] = Field(max_length=50)
    amount: contribution.Money


def parse_day(value: object) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Expected YYYY-MM-DD")
    return date.fromisoformat(value)


CouponDay = Annotated[date, BeforeValidator(parse_day)]


class Coupon(contribution.Snapshot):
    code: contribution.Code
    minimum: contribution.Money = 0
    exclude_skus: list[contribution.Code] = Field(default_factory=list, max_length=500)
    exclude_categories: list[contribution.Code] = Field(default_factory=list, max_length=100)
    stackable: bool = True
    valid_from: CouponDay | None = None
    valid_until: CouponDay | None = None

    @model_validator(mode="after")
    def check_period(self):
        if self.valid_from and self.valid_until and self.valid_from > self.valid_until:
            raise ValueError("Invalid coupon period")
        return self


class PercentCoupon(Coupon):
    kind: Literal["percent"]
    percent: int = Field(ge=1, le=100)


class FixedCoupon(Coupon):
    kind: Literal["fixed"]
    amount: contribution.Money = Field(gt=0)


class FixedProductCoupon(Coupon):
    """An amount off every eligible piece, WooCommerce's fixed product discount."""
    kind: Literal["fixed_product"]
    amount: contribution.Money = Field(gt=0)


AnyCoupon = PercentCoupon | FixedCoupon | FixedProductCoupon


class CampaignBasket(contribution.Snapshot):
    as_of: CouponDay
    lines: list[BasketItem] = Field(min_length=1, max_length=500)
    coupons: list[AnyCoupon] = Field(max_length=20)
    shipping: ShippingRule | None = None
    shipping_basis: Literal["before", "after"] = "after"
    sequential: bool = False
    # VAT already inside the prices the store enters. Fixed coupons then reduce the gross price.
    price_vat_bps: int = Field(default=0, ge=0, le=10000)
    # VAT inside the basket total shown to the shopper. Minimum spend and free shipping compare that total.
    display_vat_bps: int | None = Field(default=None, ge=0, le=10000)
    pricing_engine: contribution.Code = "standard"

    @property
    def shown_vat_bps(self) -> int:
        if self.display_vat_bps is not None:
            return self.display_vat_bps
        return (self.shipping.display_vat_bps if self.shipping else 0) or self.price_vat_bps

    @model_validator(mode="after")
    def one_display_rate(self):
        if self.shipping and self.shipping.display_vat_bps not in (0, self.shown_vat_bps):
            raise ValueError("Conflicting display VAT rates")
        return self

    @model_validator(mode="after")
    def unique_lines(self):
        if len({line.line_id for line in self.lines}) != len(self.lines):
            raise ValueError("Duplicate basket line")
        stock = {}
        for line in self.lines:
            if line.stock is not None and stock.setdefault(line.sku, line.stock) != line.stock:
                raise ValueError("Conflicting stock for SKU")
            for day in line.daily_prices:
                parse_day(day)
        return self


class CatalogItem(contribution.Snapshot):
    net_unit_price: contribution.Money
    # None: the store does not track stock for this product, or sells it on backorder.
    stock: int | None = Field(default=None, ge=0, le=1_000_000_000)
    label: str = Field(default="", max_length=120)


class CatalogDay(contribution.Snapshot):
    source: Literal["daily_low", "snapshot"] = "daily_low"
    day: CouponDay
    currency: Literal["PLN"]
    items: dict[contribution.Code, CatalogItem] = Field(min_length=1, max_length=5000)


class CouponInput(CampaignBasket):
    use_catalog: bool = False

    @model_validator(mode="after")
    def check_catalog_source(self):
        if self.use_catalog and any(line.stock is not None or line.daily_prices for line in self.lines):
            raise ValueError("Choose catalog or inline evidence")
        if self.use_catalog and self.as_of.toordinal() <= 30:
            raise ValueError("Insufficient calendar range")
        return self

    coupons: list[AnyCoupon] = Field(min_length=1, max_length=20)


def catalog_preview(body: CouponInput, days: list[CatalogDay]) -> dict:
    by_day = {snapshot.day: snapshot.items for snapshot in days}
    current = by_day.get(body.as_of, {})
    missing = sorted({line.sku for line in body.lines if line.sku not in current})
    if missing:
        return {"status": "blocked", "incompatibilities": [
            {"reason": "missing_campaign_stock", "sku": sku} for sku in missing]}
    lines = []
    for line in body.lines:
        prices = {day.isoformat(): items[line.sku].net_unit_price for day, items in by_day.items()
                  if day < body.as_of and line.sku in items}
        lines.append(line.model_copy(update={"stock": current[line.sku].stock, "daily_prices": prices}))
    result = preview_coupons(body.model_copy(update={"lines": lines, "use_catalog": False}))
    if any(day.source == "snapshot" and day.day < body.as_of for day in days):
        for check in result.get("checks", []):
            check["lowest_observed_30d"] = check["lowest_30d"]
            check["lowest_30d"] = check["below_prior_low"] = None
    return result


def net_amount(gross: int, vat_bps: int) -> int:
    scale = 10000 + vat_bps
    return (gross * 10000 + scale // 2) // scale


# WooCommerce 11.4 hands out leftover grosz one per unit, most expensive unit first.
def spread_leftover(rest: int, units: list[tuple[str, int]], room: dict[str, int], shares: dict[str, int]) -> None:
    for key, quantity in units:
        given = min(rest, quantity, room[key] - shares[key])
        shares[key] += given
        rest -= given


def percent_shares(percent: int, prices: dict[str, int], units: list[tuple[str, int]],
                   room: dict[str, int]) -> dict[str, int]:
    """Round each line down, then lift the basket discount to its own half-down rounded total."""
    shares = {key: min(room[key], prices[key] * percent // 100) for key, _ in units}
    target = (sum(prices[key] for key, _ in units) * percent + 49) // 100
    spread_leftover(max(0, target - sum(shares.values())), units, room, shares)
    return shares


def fixed_shares(amount: int, units: list[tuple[str, int]], room: dict[str, int]) -> dict[str, int]:
    """Split a fixed basket coupon evenly per unit, not by price."""
    shares = {key: 0 for key, _ in units}
    rest = min(amount, sum(room[key] for key, _ in units))
    while rest:
        open_units = [(key, quantity) for key, quantity in units if room[key] > shares[key]]
        each = rest // sum(quantity for _, quantity in open_units)
        if not each:
            spread_leftover(rest, open_units, room, shares)
            break
        for key, quantity in open_units:
            given = min(each * quantity, room[key] - shares[key])
            shares[key] += given
            rest -= given
    return shares


def preview_coupons(body: CampaignBasket) -> dict:
    if body.pricing_engine != "standard":
        return {"status": "staging_required", "incompatibilities": [{"reason": "unknown_pricing_engine"}]}
    requested = Counter()
    available = {}
    for line in body.lines:
        requested[line.sku] += line.quantity
        if line.stock is not None:
            available[line.sku] = line.stock
    shortages = [{"reason": "insufficient_stock", "sku": sku, "requested": requested[sku], "stock": stock}
                 for sku, stock in available.items() if requested[sku] > stock]
    if shortages:
        return {"status": "blocked", "incompatibilities": shortages}
    # Work in the prices the store enters, then report net amounts.
    balances = {line.line_id: displayed_amount(line.amount, body.price_vat_bps) for line in body.lines}
    prices = balances.copy()
    by_unit_price = sorted(body.lines, key=lambda line: -Fraction(prices[line.line_id], line.quantity))

    def net(values: dict[str, int]) -> int:
        return sum(net_amount(value, body.price_vat_bps) for value in values.values())

    def shown(values: dict[str, int]) -> int:
        if body.shown_vat_bps == body.price_vat_bps:
            return sum(values.values())
        return sum(displayed_amount(net_amount(value, body.price_vat_bps), body.shown_vat_bps)
                   for value in values.values())

    seen: set[str] = set()
    trace, issues = [], []
    applied = exclusive = False
    # WC 11.4 applies fixed product coupons, then percentages, then basket coupons. Keep input
    # positions for coverage and removal even when calculation order differs.
    stage = {"fixed_product": 0, "percent": 1, "fixed": 2}

    def priority(entry):
        coupon = entry[1]
        amount = coupon.percent if isinstance(coupon, PercentCoupon) else coupon.amount
        return stage[coupon.kind], 0 if body.sequential else amount

    for position, coupon in sorted(enumerate(body.coupons, 1), key=priority):
        before = net(balances)
        eligible = {line.line_id: balances[line.line_id] for line in body.lines
                    if line.sku not in coupon.exclude_skus
                    and not set(line.categories).intersection(coupon.exclude_categories)}
        units = [(line.line_id, line.quantity) for line in by_unit_price if eligible.get(line.line_id)]
        previous = balances.copy()
        code = coupon.code.lower()
        reason = None
        shares = {}
        if code in seen:
            reason = "duplicate_code"
        elif exclusive or (applied and not coupon.stackable):
            reason = "not_stackable"
        elif coupon.valid_from and body.as_of < coupon.valid_from:
            reason = "not_started"
        elif coupon.valid_until and body.as_of > coupon.valid_until:
            reason = "expired"
        elif not units:
            reason = "no_eligible_lines"
        elif isinstance(coupon, FixedCoupon) and len(eligible) < len(balances):
            # A basket coupon with an excluded product in the basket is refused as a whole.
            reason = "excluded_item_in_basket"
        elif shown(prices) < coupon.minimum:
            reason = "minimum_not_met"
        else:
            if isinstance(coupon, PercentCoupon):
                shares = percent_shares(coupon.percent, balances if body.sequential else prices, units, balances)
            elif isinstance(coupon, FixedProductCoupon):
                shares = {key: min(balances[key], coupon.amount * quantity) for key, quantity in units}
            else:
                shares = fixed_shares(coupon.amount, units, balances)
            for key, share in shares.items():
                balances[key] -= share
            applied, exclusive = True, not coupon.stackable
        seen.add(code)
        step = {"position": position, "code": coupon.code, "kind": coupon.kind, "reason": reason}
        if reason:
            issues.append(step)
        shares = {key: net_amount(previous[key], body.price_vat_bps) - net_amount(balances[key], body.price_vat_bps)
                  for key in shares}
        trace.append({**step, "before": before, "eligible": net(eligible), "discount": sum(shares.values()),
                      "shares": shares, "after": net(balances)})
    basis = shown(prices if body.shipping_basis == "before" else balances)
    subtotal = net(balances)
    balances = {key: net_amount(value, body.price_vat_bps) for key, value in balances.items()}
    rule = body.shipping
    fee = customer_fee(basis, rule.threshold, rule.fee) if rule else 0
    checks = []
    for line in body.lines:
        prices = [value for day, value in line.daily_prices.items()
                  if 0 < (body.as_of - parse_day(day)).days <= 30]
        lowest = min(prices) if len(prices) == 30 else None
        checks.append({"line_id": line.line_id, "stock_checked": line.sku in available,
                       "price_days": len(prices), "lowest_30d": lowest,
                       "below_prior_low": None if lowest is None else balances[line.line_id] < lowest * line.quantity})
    return {"status": "preview", "currency": "PLN", "checks": checks, "trace": trace, "incompatibilities": issues,
            "lines": balances, "subtotal": subtotal, "total": subtotal + fee,
            "shipping": {"basis": body.shipping_basis, "subtotal": basis, "fee": fee,
                         "threshold": rule.threshold if rule else None}}


class StressCosts(contribution.Snapshot):
    low: int | None = Field(default=None, ge=0, le=1000)
    standard: int | None = Field(default=None, ge=0, le=1000)
    free_carrier: contribution.Money | None = None
    paid_carrier: contribution.Money | None = None


class StressInput(contribution.Snapshot):
    costs: StressCosts = Field(default_factory=lambda: StressCosts(
        low=79, standard=50, free_carrier=0, paid_carrier=0))

    as_of: CouponDay
    coupons: list[PercentCoupon | FixedCoupon] = Field(min_length=2, max_length=2)
    shipping: ShippingRule
    target_percent: int = Field(ge=0, le=100)
    sequential: bool = False
    pricing_engine: contribution.Code = "standard"


def carrier_field(shipping: dict) -> str:
    return "free_carrier" if shipping["subtotal"] >= shipping["threshold"] else "paid_carrier"


def explain_loss(basket: CampaignBasket, costs: StressCosts, goods: dict, identity: str) -> dict:
    def calculate(coupons: list) -> dict:
        preview = preview_coupons(basket.model_copy(update={"coupons": coupons}))
        field = carrier_field(preview["shipping"])
        carrier = getattr(costs, field)
        total_cost = None if carrier is None else sum(goods.values()) + carrier
        return {"subtotal": preview["subtotal"], "shipping_fee": preview["shipping"]["fee"],
                "shipping_basis_amount": preview["shipping"]["subtotal"], "revenue": preview["total"],
                "carrier": carrier, "cost": total_cost, "missing_cost": field if carrier is None else None,
                "contribution": None if total_cost is None else preview["total"] - total_cost,
                "trace": preview["trace"]}

    current = calculate(basket.coupons)
    applied = [step for step in current["trace"] if not step["reason"] and step["discount"]]
    result = {"id": identity, "basket": basket.model_dump(mode="json"), "goods_costs": goods,
              "baseline": calculate([]), "current": current, "alternative": None,
              "scenario_effect": None, "changes": [], "recommendation": "Review product and delivery costs."}
    if not applied:
        return result
    removed = max(applied, key=lambda step: step["position"])
    alternative = calculate([c for i, c in enumerate(basket.coupons, 1) if i != removed["position"]])
    result.update(alternative=alternative, removed_coupon=removed["code"])
    for key in ("subtotal", "shipping_basis_amount", "shipping_fee", "revenue", "carrier", "cost", "contribution"):
        if current[key] != alternative[key]:
            result["changes"].append({"field": key, "before": current[key], "after": alternative[key]})
    if alternative["missing_cost"]:
        result["recommendation"] = f"Enter {alternative['missing_cost']} to compare scenarios."
    else:
        effect = alternative["contribution"] - current["contribution"]
        result["scenario_effect"] = effect
        if effect > 0:
            result["recommendation"] = "Disable coupon stacking." if len(applied) > 1 else "Reduce the discount cap."
    return result


def stress_test(body: StressInput, offset: int, limit: int) -> dict:
    started = perf_counter()
    version = "stress-v1"
    # First net grosz whose rounded display amount reaches the threshold.
    scale = 10000 + body.shipping.display_vat_bps
    threshold = (body.shipping.threshold * 10000 - 5000 + scale - 1) // scale
    worst = None
    missing_costs: Counter[str] = Counter()
    seen: set[str] = set()
    skipped: Counter[str] = Counter()
    rejected: Counter[str] = Counter()
    coverage: Counter[str] = Counter()
    results = []
    generated = untested = 0
    for variations in ((0, -1, 1, -2, 2), range(3, 10)):
        for delta in variations:
            amount = threshold + delta
            for slots in ((0, 1), (0,), (1,), ()):
                coupons = [body.coupons[index] for index in slots]
                for weight in (100, 75, 50, 25, 0):
                    for basis in ("before", "after"):
                        generated += 1
                        if not 0 < amount <= 9_999_999_999:
                            skipped["invalid_amount"] += 1
                            continue
                        low = amount * weight // 100
                        parts = [("low", low, body.costs.low), ("standard", amount - low, body.costs.standard)]
                        lines = [BasketItem(line_id=sku, sku=sku, categories=[sku], amount=value)
                                 for sku, value, _ in parts if value]
                        basket = CampaignBasket(as_of=body.as_of.isoformat(), lines=lines, coupons=coupons,
                                                shipping=body.shipping, shipping_basis=basis,
                                                pricing_engine=body.pricing_engine, sequential=body.sequential)
                        key = json.dumps([version, basket.model_dump(mode="json")], sort_keys=True)
                        identity = hashlib.sha256(key.encode()).hexdigest()
                        if identity in seen:
                            skipped["duplicate"] += 1
                            continue
                        seen.add(identity)
                        preview = preview_coupons(basket)
                        if preview["status"] != "preview":
                            untested += 1
                            continue
                        field = carrier_field(preview["shipping"])
                        carrier = getattr(body.costs, field)
                        missing_fields = [sku for sku, value, rate in parts if value and rate is None]
                        if carrier is None:
                            missing_fields.append(field)
                        if missing_fields:
                            missing_costs.update(missing_fields)
                            untested += 1
                            continue
                        goods = {sku: (value * rate + 50) // 100 for sku, value, rate in parts if value}
                        cost = sum(goods.values()) + carrier
                        revenue = preview["total"]
                        margin = revenue - cost
                        if margin < 0 and (worst is None or (margin, identity) < worst[:2]):
                            worst = (margin, identity, basket, goods)
                        gap = margin * 100 - revenue * body.target_percent
                        applied = [step["code"] for step in preview["trace"] if not step["reason"]]
                        rejected.update(issue["reason"] for issue in preview["incompatibilities"])
                        coverage[basis] += 1
                        coverage["below" if delta < 0 else "above" if delta > 0 else "equal"] += 1
                        if len(applied) == 2:
                            coverage["stacked"] += 1
                        for step in preview["trace"]:
                            idx = slots[step["position"] - 1]
                            if not step["reason"]:
                                coverage[f"coupon_{idx + 1}"] += 1
                        results.append({"id": identity, "basket": {line.sku: line.amount for line in lines},
                                        "cost": cost, "revenue": revenue, "contribution": margin,
                                        "below_target": gap < 0 or revenue == 0, "target_gap_x100": gap,
                                        "applied": applied, "excluded": preview["incompatibilities"],
                                        "shipping": preview["shipping"]})
        if len(results) >= 100 or body.pricing_engine != "standard":
            break
    results.sort(key=lambda row: (row["target_gap_x100"], row["id"]))
    rules = ("below", "equal", "above", "before", "after", "coupon_1", "coupon_2", "stacked")
    missing = [rule for rule in rules if not coverage[rule]]
    explanation = explain_loss(worst[2], body.costs, worst[3], worst[1]) if worst else None
    return {"worst_loss": explanation, "missing_costs": missing_costs,
            "loss_count": sum(row["contribution"] < 0 for row in results),
            "positive_below_target": sum(row["contribution"] > 0 and row["below_target"] for row in results),
            "version": version, "synthetic": True, "currency": "PLN", "generated": generated,
            "removed": sum(skipped.values()), "removal_reasons": skipped, "executed": len(results),
            "risky": sum(row["below_target"] for row in results), "untested": untested,
            "untested_rules": missing, "rejections": rejected,
            "status": "staging_required" if body.pricing_engine != "standard" else
            "incomplete" if missing or untested or len(results) < 100 else "complete",
            "elapsed_ms": round((perf_counter() - started) * 1000, 3),
            "items": results[offset:offset + limit],
            "next_offset": offset + limit if offset + limit < len(results) else None}
