import os
import re
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")  # without Playwright this file is skipped, not the whole run stopped

from playwright.sync_api import expect, sync_playwright  # noqa: E402

from commerceflow.qa.checks import check_market  # noqa: E402
from commerceflow.qa.server import serve_storefront  # noqa: E402

pytestmark = pytest.mark.browser

STOREFRONT = Path(__file__).resolve().parents[2] / "qa" / "storefront" / "index.html"


@pytest.fixture(scope="module")
def storefront_url():
    with serve_storefront(STOREFRONT) as url:
        yield url


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright, \
            playwright.chromium.launch(executable_path=os.getenv("SHOPPER_CHROMIUM") or None) as chromium:
        yield chromium


def test_default_storefront_uses_english(browser, storefront_url):
    page = browser.new_page(locale="tr-TR")
    try:
        page.goto(storefront_url)
        expect(page.locator("html")).to_have_attribute("lang", "en-US")
        expect(page.locator("#add")).to_have_text("Add to cart")
    finally:
        page.close()


@pytest.mark.parametrize(
    ("market", "locale", "currency", "add", "checkout", "submit", "confirmation"),
    [
        ("pl", "pl-PL", "zł", "Dodaj do koszyka", "Przejdź do płatności", "Złóż zamówienie",
         "Zamówienie potwierdzone"),
        ("de", "de-DE", "€", "In den Warenkorb", "Zur Kasse", "Bestellen", "Bestellung bestätigt"),
        ("tr", "tr-TR", "₺", "Sepete ekle", "Ödemeye geç", "Sipariş ver", "Sipariş onaylandı"),
    ],
    ids=["pl", "de", "tr"],
)
def test_checkout_completes_in_market_language(
    browser, storefront_url, market, locale, currency, add, checkout, submit, confirmation,
):
    with browser.new_context(locale=locale) as context:
        page = context.new_page()
        page.goto(f"{storefront_url}/?market={market}")
        expect(page.get_by_test_id("price")).to_contain_text(re.compile(re.escape(currency)))
        page.get_by_role("button", name=add, exact=True).click()
        page.get_by_role("button", name=checkout, exact=True).click()
        page.get_by_role("button", name=submit, exact=True).click()
        expect(page.get_by_role("status")).to_have_text(confirmation)


def test_turkish_label_check_rejects_english_mutation(browser, storefront_url):
    with browser.new_context(locale="tr-TR") as context:
        page = context.new_page()
        page.goto(f"{storefront_url}/?market=tr&bug=translation")
        expect(page.get_by_role("button", name="Add to cart", exact=True)).to_be_visible()
        with pytest.raises(AssertionError):
            expect(page.get_by_role("button", name="Sepete ekle", exact=True)).to_be_visible(timeout=500)



@pytest.fixture
def checkout_page(browser, storefront_url):
    with browser.new_context(locale="tr-TR") as context:
        page = context.new_page()

        def open_checkout(bug):
            page.goto(f"{storefront_url}/?market=tr&bug={bug}")
            page.get_by_role("button", name="Sepete ekle", exact=True).click()
            page.get_by_role("button", name="Ödemeye geç", exact=True).click()
            return page

        yield open_checkout


def test_checkout_script_failure_emits_page_error(checkout_page):
    page = checkout_page("checkout")
    with page.expect_event("pageerror", timeout=3000) as error:
        page.get_by_role("button", name="Sipariş ver", exact=True).click()
    assert "Checkout script failed" in str(error.value)


def test_shipping_failure_emits_console_error(checkout_page):
    page = checkout_page("api")
    with page.expect_console_message(
        predicate=lambda message: message.type == "error" and "Shipping rates unavailable" in message.text,
        timeout=3000,
    ) as message:
        page.get_by_role("button", name="Sipariş ver", exact=True).click()
    assert message.value.type == "error"


def test_shipping_failure_returns_http_500(checkout_page):
    page = checkout_page("api")
    with page.expect_response(
        lambda response: "/api/shipping-rates" in response.url,
        timeout=3000,
    ) as response:
        page.get_by_role("button", name="Sipariş ver", exact=True).click()
    assert response.value.status == 500



@pytest.mark.parametrize(
    ("market", "bug", "expected"),
    [
        ("de", "none", set()),
        ("de", "currency", {"de:price_currency"}),
        ("tr", "translation", {"tr:add_to_cart_label"}),
        ("tr", "checkout", {"tr:checkout_completes", "tr:no_js_errors"}),
        ("tr", "api", {"tr:checkout_completes", "tr:no_console_errors", "tr:no_5xx"}),
    ],
    ids=["healthy", "wrong-currency", "wrong-translation", "javascript", "shipping-http-500"],
)
def test_qa_report_matches_injected_failure(browser, storefront_url, tmp_path, market, bug, expected):
    result = check_market(browser, storefront_url, market, bug, tmp_path)
    assert set(result["findings"]) == expected

    evidence = result["evidence"]
    if expected:
        assert set(evidence) == {"screenshot", "trace"}
        assert all((tmp_path / filename).stat().st_size > 0 for filename in evidence.values())
    else:
        assert evidence == {}
        assert list(tmp_path.iterdir()) == []


@pytest.fixture
def staging_permit():
    from datetime import UTC, datetime, timedelta

    from commerceflow.qa.staging import SCENARIO, TARGET, Permit

    start = datetime(2026, 1, 1, tzinfo=UTC)
    return Permit(TARGET, "tester", SCENARIO, start, start + timedelta(minutes=5))


@pytest.mark.parametrize("target", ["https://other.test/", "https://staging.agentready.test/checkout", ""])
def test_t11_rejects_other_targets_before_browser(staging_permit, target):
    from commerceflow.qa.staging import rehearse

    with pytest.raises(PermissionError):
        rehearse(None, staging_permit, target, "tester", lambda: staging_permit.start)


def test_t11_rejects_changed_scope(staging_permit):
    from dataclasses import replace

    permit = staging_permit
    for invalid in (replace(permit, operator="other"), replace(permit, scenario="submit"),
                    replace(permit, target="https://other.test/")):
        with pytest.raises(PermissionError):
            invalid.check(invalid.target, "tester", permit.start)
    with pytest.raises(PermissionError):
        permit.check(permit.target, "tester", permit.end)


@pytest.fixture
def staging_browser(browser):  # one Playwright per process: a second one cannot start
    return browser


def test_t11_cart_stops_before_checkout(staging_browser, staging_permit):
    from commerceflow.qa.staging import rehearse

    report = rehearse(staging_browser, staging_permit, staging_permit.target, "tester", lambda: staging_permit.start)
    assert report["cart"] == "created" and not staging_browser.contexts


@pytest.mark.parametrize("action", ["location.href='https://other.test/'", "location.hash='checkout'",
                                    "fetch('/api/shipping-rates', {method:'POST'})"])
def test_t11_stops_on_unapproved_request(staging_browser, staging_permit, tmp_path, monkeypatch, action):
    from commerceflow.qa import staging

    fixture = tmp_path / "store.html"
    marker = "checkout.hidden = false;"
    fixture.write_text(STOREFRONT.read_text().replace(marker, f"{marker} {action};"))
    monkeypatch.setattr(staging, "FIXTURE", fixture)
    with pytest.raises(PermissionError):
        staging.rehearse(staging_browser, staging_permit, staging_permit.target, "tester", lambda: staging_permit.start)
    assert not staging_browser.contexts


def test_cart_top_ten_reproduces_shipping_difference(staging_browser, tmp_path):
    from commerceflow.qa.compare import run

    rows = run(staging_browser, tmp_path / "totals.png")
    assert len(rows) == len({row["id"] for row in rows}) == 10
    assert not staging_browser.contexts
    assert sum(row["status"] == "match" for row in rows) == 7
    differences = [row for row in rows if row["status"] == "difference"]
    assert {row["expected_net"] for row in differences} == {14400, 14401, 14402}
    for row in differences:
        assert row["first_difference"] == "delivery" and row["delta"] == 1500
        assert row["basis"] == "before"
        assert [step["step"] for step in row["steps"]] == ["add", "SAVE", "MORE", "delivery"]
    assert [row["repeat"]["reproduced"] for row in rows if "repeat" in row] == [True]
    assert (tmp_path / "totals.png").is_file()


@pytest.mark.parametrize(("original", "replacement", "status"), [
    ('id="stock">5', 'id="stock">4', "snapshot_changed"),
    ("value = pick.value", "value = 1", "snapshot_changed"),
    ("cell.textContent = values[index]", "cell.textContent = 'error'", "browser_error"),
])
def test_cart_unreliable_observations_are_not_price_differences(
        staging_browser, monkeypatch, tmp_path, original, replacement, status):
    from datetime import timedelta

    from commerceflow.qa import compare

    fixture = tmp_path / "cart.html"
    fixture.write_text(compare.CART.read_text().replace(original, replacement))
    monkeypatch.setattr(compare, "CART", fixture)
    now = compare.utc_now()
    permit = compare.Permit(compare.TARGET, "local-qa", compare.SCENARIO, now, now + timedelta(minutes=5))
    result = compare.compare(staging_browser, permit, compare.top_ten()[0])
    assert result["status"] == status and "delta" not in result
    assert not staging_browser.contexts


def test_cart_shipping_basis_replay_and_rollback(staging_browser, monkeypatch, tmp_path):
    from datetime import timedelta

    from commerceflow.qa import compare

    cases = compare.top_ten()
    now = compare.utc_now()
    permit = compare.Permit(compare.TARGET, "local-qa", compare.SCENARIO, now, now + timedelta(minutes=5))

    def replay():
        rows = [compare.compare(staging_browser, permit, case) for case in cases]
        assert not staging_browser.contexts
        assert all(row["status"] in {"match", "difference"} for row in rows)
        return rows

    original = compare.CART.read_text()
    before = replay()
    assert before[0]["variant"] == "V20002" and before[0]["delta"] == 1500
    candidate = tmp_path / "before-discounts.html"
    assert original.count("goods < 20000") == 1
    candidate.write_text(original.replace("goods < 20000", "Number(pick.value) < 20000"))
    with monkeypatch.context() as patch:
        patch.setattr(compare, "CART", candidate)
        after = replay()
    assert replay() == before
    assert len(before) == len(after) == 10
    for case, old, new in zip(cases, before, after, strict=True):
        assert old["steps"][:-1] == new["steps"][:-1]
        if case["basket"]["low"] < 20000:
            assert old == new and new["status"] == "match"
        elif old["basis"] == "before":
            assert old["first_difference"] == "delivery" and new["status"] == "match"
        else:
            assert old["status"] == "match" and new["first_difference"] == "delivery"
            assert new["delta"] == -1500
    cost = cases[0]["cost"]
    assert (before[0]["observed_net"] - cost, after[0]["observed_net"] - cost) == (100, -1400)


def test_cart_decision_report_matches_replay_on_mobile(staging_browser):
    from commerceflow.qa.compare import top_ten

    report = Path(__file__).resolve().parents[3] / "docs" / "cart-decision.html"
    with staging_browser.new_context(offline=True, viewport={"width": 320, "height": 700}) as context:
        page = context.new_page()
        page.set_content(report.read_text())
        page.locator("a").click()
        assert page.evaluate("location.hash") == "#kanit"
        rows = page.locator("#results tbody tr")
        assert rows.count() == 10
        cases = {(f"V{case['basket']['low']}", case["shipping"]["basis"]): case for case in top_ten()}
        assert len(cases) == 10
        for row in rows.all():
            variant, basis, *prices = row.locator("td").all_text_contents()
            case = cases.pop((variant, {"Önce": "before", "Sonra": "after"}[basis]))
            goods = case["revenue"] - case["shipping"]["fee"]
            initial = goods + 1500
            trial = goods + (1500 if case["basket"]["low"] < 20000 else 0)
            assert [int(value.replace(",", "")) for value in prices] == [case["revenue"], initial, trial, initial]
        page.locator("#product").evaluate("el => el.textContent = 'Ürün'.repeat(100)")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
