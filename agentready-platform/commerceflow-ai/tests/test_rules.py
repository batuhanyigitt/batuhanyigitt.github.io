import copy
import json
from decimal import Decimal
from pathlib import Path

import pytest

from commerceflow.domain.normalize import normalize_payload
from commerceflow.domain.rules import FlagCode, Route, RuleConfig, evaluate

LABELS = Path(__file__).resolve().parent.parent / "evals" / "datasets" / "orders_v1.jsonl"


def labeled_cases():
    rows = [json.loads(line) for line in LABELS.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [pytest.param(r["order"], r["expected"], id=r["expected"]["scenario"]) for r in rows]


@pytest.mark.parametrize(("payload", "expected"), labeled_cases())
def test_rules_match_hand_written_labels(payload, expected):
    result = evaluate(normalize_payload(payload))
    assert result.route.value == expected["route"]
    assert result.codes == expected["flags"]
    assert result.needs_review == expected["needs_review"]


def test_high_value_threshold_is_inclusive(order_payloads):
    order = normalize_payload(order_payloads[1001])  # 186.96 PLN
    cfg = RuleConfig(high_value_thresholds={"PLN": Decimal("186.96")})
    assert FlagCode.HIGH_VALUE in [f.code for f in evaluate(order, cfg).flags]
    cfg = RuleConfig(high_value_thresholds={"PLN": Decimal("186.97")})
    assert FlagCode.HIGH_VALUE not in [f.code for f in evaluate(order, cfg).flags]


def basket(lines, off, decimals=2):
    """A WooCommerce order with this many lines whose total is `off` away from its parts."""
    price = Decimal(10).quantize(Decimal(1).scaleb(-decimals))
    items = [{"id": n + 1, "product_id": n + 1, "name": "Tea", "sku": f"T-{n}", "quantity": 1,
              "subtotal": str(price), "total": str(price)} for n in range(lines)]
    return {"id": 7, "status": "processing", "currency": "PLN", "total": str(price * lines + Decimal(off)),
            "date_created_gmt": "2026-12-01T10:00:00", "line_items": items}


@pytest.mark.parametrize(("lines", "off", "decimals", "wrong"), [
    (1, "0.01", 2, False), (1, "0.02", 2, True),
    (6, "0.03", 2, False), (6, "0.05", 2, True),  # "round tax at subtotal level" in WooCommerce gives such orders
    (3, "2", 0, False), (3, "3", 0, True),  # a shop that shows no decimals
])
def test_rounding_is_not_a_wrong_total(lines, off, decimals, wrong):
    codes = evaluate(normalize_payload(basket(lines, off, decimals))).codes
    assert codes == (["TOTAL_MISMATCH"] if wrong else [])


def test_flags_on_closed_orders_do_not_open_reviews(order_payloads):
    result = evaluate(normalize_payload(order_payloads[1012]))  # completed + high value
    assert result.route == Route.CLOSED
    assert result.codes == ["HIGH_VALUE"]
    assert result.needs_review is False


def test_every_flag_has_a_human_readable_detail(order_payloads):
    for payload in order_payloads.values():
        for flag in evaluate(normalize_payload(payload)).flags:
            assert flag.detail


def test_flagged_paid_order_is_held_not_fulfilled(order_payloads):
    """A processing order with any flag must not be routed to fulfilment before a person decides."""
    payload = copy.deepcopy(order_payloads[1001])  # processing, 186.96 PLN, no flags
    payload["total"] = str(Decimal(payload["total"]) + Decimal("1.00"))
    result = evaluate(normalize_payload(payload))
    assert result.codes == ["TOTAL_MISMATCH"]
    assert result.needs_review
    assert result.route == Route.HOLD


def test_unflagged_paid_order_still_ships(order_payloads):
    result = evaluate(normalize_payload(order_payloads[1001]))
    assert not result.needs_review
    assert result.route == Route.FULFIL
