"""Reconcile the ten highest-risk T07 scenarios against a separate offline cart."""
import json
import os
from datetime import timedelta
from pathlib import Path

from agentready_gateway.insights import StressInput, stress_test
from playwright.sync_api import Browser, Error, sync_playwright

from commerceflow.qa.staging import FIXTURE, SCENARIO, TARGET, Permit, isolated_page, utc_now

CART = FIXTURE.with_name("cart.html")


def top_ten():
    campaign = StressInput(sequential=True, as_of="2026-02-01", target_percent=25, shipping={"threshold": 20000, "fee": 1500},
                           coupons=[{"kind": "percent", "code": "SAVE", "percent": 20},
                                    {"kind": "percent", "code": "MORE", "percent": 10}])
    return stress_test(campaign, 0, 10)["items"]


def compare(browser: Browser, permit: Permit, case: dict, screenshot: Path | None = None) -> dict:
    price = case["basket"]["low"]
    result = {"id": case["id"], "sku": "low", "variant": f"V{price}", "quantity": 1,
              "zone": "PL", "basis": case["shipping"]["basis"], "coupons": case["applied"],
              "expected_net": case["revenue"], "steps": [], "first_difference": None}

    def observe(step, goods, shipping=0):
        guard()
        tax = ((goods + shipping) * 23 + 50) // 100
        expected = [goods, shipping, tax, goods + shipping + tax]
        actual = [int(value) for value in page.locator("td").all_text_contents()]
        if len(actual) != 4 or actual[3] != sum(actual[:3]):
            raise ValueError("Invalid cart totals")
        if expected != actual and not result["first_difference"]:
            result["first_difference"] = step
        result["steps"].append({"step": step, "expected": expected, "observed": actual})
        return actual[3] - actual[2]

    try:
        with isolated_page(browser, permit, TARGET, "local-qa", utc_now, CART.read_bytes()) as (page, guard):
            page.locator("#variant").select_option(label=result["variant"])
            if int(page.locator("#price").inner_text()) != price or int(page.locator("#stock").inner_text()) != 5:
                return dict(result, status="snapshot_changed")
            guard()
            page.locator("#add").click()
            observe("add", price)
            goods = price
            for code in case["applied"]:
                page.locator("#code").fill(code)
                page.locator("#apply").click()
                goods = (goods * {"SAVE": 80, "MORE": 90}[code] + 50) // 100
                observe(code, goods)
            page.locator("#zone").select_option("PL")
            fee = case["shipping"]["fee"]
            actual = observe("delivery", case["revenue"] - fee, fee)
            if screenshot:
                page.locator("table").screenshot(path=screenshot)
    except (Error, ValueError):
        return dict(result, status="browser_error")
    return dict(result, observed_net=actual, delta=actual - case["revenue"],
                status="difference" if result["first_difference"] else "match")


def run(browser: Browser, screenshot: Path | None = None):
    now = utc_now()
    permit = Permit(TARGET, "local-qa", SCENARIO, now, now + timedelta(minutes=5))
    cases = top_ten()
    rows = [compare(browser, permit, case) for case in cases]
    differences = [i for i, row in enumerate(rows) if row["status"] == "difference"]
    if differences:
        index = max(differences, key=lambda i: abs(rows[i]["delta"]))
        repeat = compare(browser, permit, cases[index], screenshot)
        rows[index]["repeat"] = {"status": repeat["status"], "reproduced": repeat == rows[index],
                                 "observed_net": repeat.get("observed_net")}
    return rows


if __name__ == "__main__":
    with sync_playwright() as pw, pw.chromium.launch(executable_path=os.getenv("SHOPPER_CHROMIUM")) as chromium:
        print(json.dumps(run(chromium, Path("cart-totals.png")), indent=2))
