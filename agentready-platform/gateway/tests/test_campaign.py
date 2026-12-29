"""A planned campaign over recorded orders: three coupon types, product filter, refunds and shipping."""
import pytest

from agentready_gateway import campaign


def order(order_id="1", expenses=15800, shipping=0, lines=None, **extra):
    lines = lines or [{"line_id": "1", "sku": "KAWA", "qty": 1, "net_sales": 20000}]
    return {"order_id": order_id, "shipping": shipping, "expenses": expenses, "lines": lines, **extra}


def compare(*coupons, orders=None, **plan):
    return campaign.compare(campaign.Plan(orders=orders or [order()], scenario=plan.pop("scenario", "coupons"),
                                          coupons=[{"kind": kind, "value": value} for kind, value in coupons], **plan))


@pytest.mark.parametrize(("coupons", "plan", "first", "second"), [
    ([("percent", 20), ("percent", 10)], {}, 16000, 14000),
    ([("percent", 20), ("percent", 10)], {"sequential": True}, 16000, 14400),
    ([("percent", 20), ("fixed", 1000)], {}, 16000, 15000),
    ([("percent", 20), ("fixed", 1000)], {"vat_bps": 2300}, 16000, 15187),  # 10 PLN gross is 8.13 net
    ([("fixed", 5000), ("percent", 0)], {"vat_bps": 2300}, 15935, 15935),
    ([("fixed_product", 1000), ("percent", 20)], {}, 19000, 15000),
])
def test_coupon_types(coupons, plan, first, second):
    row = compare(*coupons, **plan)["risks"][0]
    assert (row["first"], row["second"]) == (first, second)
    assert row["current"] == second - 15800 and row["recorded"] == 4200


def test_removing_the_second_coupon_is_the_alternative():
    result = compare(("percent", 20), ("percent", 10))
    assert (result["count"], result["losses"], result["change"], result["alternative_change"]) == (1, 1, -6000, -4000)
    assert (result["risks"][0]["current"], result["risks"][0]["alternative"]) == (-1800, 200)
    assert compare(("percent", 20))["risks"][0]["alternative"] == 4200  # one coupon: compare with none


LINES = [{"line_id": "1", "sku": "KAWA", "qty": 2, "net_sales": 20000},
         {"line_id": "2", "sku": "KUBEK", "qty": 1, "net_sales": 5000}]


@pytest.mark.parametrize(("coupon", "after"), [
    (("percent", 10), 24500),  # only KUBEK
    (("fixed_product", 1000), 24000),
    (("fixed", 3000), 22000),  # the whole basket, because KUBEK is in it
])
def test_product_filter(coupon, after):
    result = compare(coupon, orders=[order(lines=LINES, expenses=30000), order("2")], sku="KUBEK")
    assert result["count"] == 1 and result["risks"][0]["second"] == after


def test_refund_shrinks_with_the_campaign_price():
    lines = [{**LINES[0], "refunded": 10000}, LINES[1]]
    row = compare(("percent", 50), orders=[order(lines=lines, expenses=20000, shipping=1000)])["risks"][0]
    assert row["recorded"] == 25000 + 1000 - 10000 - 20000
    assert row["refunded"] == 5000 and row["current"] == 12500 + 1000 - 5000 - 20000


def test_shipping_thresholds_use_the_displayed_total():
    plan = {"scenario": "shipping", "threshold": 24601, "alternative_threshold": 24600, "fee": 1500}
    result = campaign.compare(campaign.Plan(orders=[order(expenses=30000)], vat_bps=2300, **plan))
    row = result["risks"][0]
    assert (row["shown"], row["shipping"], row["alternative_shipping"]) == (24600, 1500, 0)


def test_bad_plans_are_refused():
    with pytest.raises(ValueError):
        compare(("percent", 101))
    with pytest.raises(ValueError):
        compare(("percent", 1), orders=[{**order(), "customer": "PRIVATE"}])


@pytest.mark.parametrize(("coupon", "extra"), [
    (("percent", 10), 91),  # 42 PLN becomes 22 PLN: 91% more orders earn the same
    (("percent", 21), None),  # nothing is left per order, more orders do not help
    (("percent", 0), 0),
])
def test_extra_orders_needed(coupon, extra):
    assert compare(coupon)["extra_orders_percent"] == extra


def safe(orders, **options):
    return campaign.safe_discounts(campaign.SafeDiscountInput(orders=orders, **options))


def test_safe_discount_per_product_and_for_the_whole_shop():
    result = safe([order("1", expenses=15800), order("2", expenses=9000)], target_percent=0)
    assert [result["all"][key] for key in ("on_target", "no_new_loss", "safe")] == [38, 21, 21]
    assert result["products"][0] | {"sku": None} == result["all"]
    assert safe([order(expenses=15800)], target_percent=10)["all"]["on_target"] == 12
    assert safe([order(expenses=15800)], target_percent=10, vat_bps=2300)["all"]["on_target"] == 12


def test_safe_discount_uses_the_whole_basket_but_discounts_one_product():
    # 250 PLN basket, 200 PLN costs. Only KUBEK (50 PLN) is discounted: even free, the basket earns nothing negative.
    result = safe([order(lines=LINES, expenses=20000)], target_percent=0)
    limits = {row["sku"]: row["on_target"] for row in result["products"]}
    assert limits == {"KAWA": 25, "KUBEK": 100}


def test_safe_discount_below_target_and_losing_orders():
    result = safe([order("1", expenses=19000), order("2", expenses=21000)], target_percent=10)
    assert result["all"]["on_target"] is None and result["all"]["safe"] is None
    assert (result["all"]["losing_today"], result["all"]["no_new_loss"]) == (1, 5)
    assert safe([order(expenses=30000)])["all"]["no_new_loss"] is None


def test_safe_discount_is_fast_enough_for_a_full_report():
    from time import perf_counter

    lines = [{"line_id": str(i), "sku": f"P{i}", "qty": 1, "net_sales": 5000} for i in range(3)]
    orders = [order(str(n), expenses=9000, lines=[{**line, "sku": f"P{(n * 7 + i) % 150}"}
                                                 for i, line in enumerate(lines)]) for n in range(500)]
    started = perf_counter()
    result = safe(orders)
    assert len(result["products"]) == 100 and result["more_products"] == 50
    assert perf_counter() - started < 10


def test_each_cost_is_calculated_on_its_own():
    costs = {"goods": 12000, "carrier": 1300, "packaging": 200, "payment": 330}
    plain, split = order(expenses=14000, shipping=2000), order(expenses=14000, shipping=2000, costs=costs)
    result = compare(("percent", 20), orders=[split])
    before, after = result["steps"]["before"], result["steps"]["after"]
    assert before == {"sales": 20000, "shipping": 2000, "refunds": 0, "goods": -12000, "carrier": -1300,
                      "packaging": -200, "payment": -330, "other": -170, "profit": 8000}
    # The shopper pays 180 PLN instead of 220 PLN, so the payment fee falls too. The other costs stay.
    assert after == {**before, "sales": 16000, "payment": -270, "profit": 4060}
    for side in (before, after):
        assert sum(value for name, value in side.items() if name != "profit") == side["profit"]
    assert result["change"] == 4060 - 8000 and result["risks"] == [] or result["risks"][0]["steps"]["after"] == after
    assert compare(("percent", 20), orders=[plain])["steps"] is None  # nothing is known about the parts
    assert compare(("percent", 20), orders=[plain])["change"] == -4000
    with pytest.raises(ValueError):
        compare(("percent", 20), orders=[order(expenses=13000, costs=costs)])


def test_free_delivery_shows_the_lost_delivery_fee_as_its_own_step():
    costs = {"goods": 12000, "carrier": 1300, "packaging": 200, "payment": 330}
    plan = {"scenario": "shipping", "threshold": 20000, "alternative_threshold": 30000, "fee": 2000}
    steps = campaign.compare(campaign.Plan(orders=[order(expenses=13830, shipping=2000, costs=costs)], **plan))["steps"]
    assert (steps["before"]["shipping"], steps["after"]["shipping"]) == (2000, 0)
    assert steps["after"]["payment"] == -300 and steps["after"]["profit"] == 20000 - 12000 - 1300 - 200 - 300
