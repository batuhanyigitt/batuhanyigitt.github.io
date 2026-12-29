"""T11 rehearsal. Only the bundled synthetic storefront can be served."""
import hashlib
import json
import os
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from playwright.sync_api import Browser, Error, Route, expect, sync_playwright

FIXTURE = Path(__file__).resolve().parents[3] / "qa/storefront/index.html"
TARGET = "https://staging.agentready.test/?market=pl"
SCENARIO = "product-cart-only"


@dataclass(frozen=True)
class Permit:
    target: str
    operator: str
    scenario: str
    start: datetime
    end: datetime

    def check(self, target: str, operator: str, now: datetime) -> None:
        if not (target == self.target == TARGET and operator and operator == self.operator
                and self.scenario == SCENARIO and self.start <= now < self.end):
            raise PermissionError("Outside the synthetic staging permit")


def utc_now() -> datetime:
    return datetime.now(UTC)


@contextmanager
def isolated_page(browser: Browser, permit: Permit, target: str, operator: str,
                  clock: Callable[[], datetime], html: bytes):
    permit.check(target, operator, clock())
    blocked = False
    served = False

    def intercept(route: Route) -> None:
        nonlocal blocked, served
        request = route.request
        if (not served and not blocked and request.url == target
                and request.method == "GET" and request.is_navigation_request()):
            served = True
            route.fulfill(body=html, content_type="text/html")
            return
        blocked = True
        route.abort()

    with browser.new_context(offline=True, service_workers="block", accept_downloads=False) as context:
        context.route("**/*", intercept)
        page = context.new_page()
        page.set_default_timeout(2500)

        def guard() -> None:
            permit.check(target, operator, clock())
            if blocked or page.url != target or len(context.pages) != 1:
                raise PermissionError("Staging navigation blocked")

        try:
            page.goto(target)
            guard()
            yield page, guard
            guard()
        except (Error, AssertionError):
            guard()
            raise



def rehearse(browser: Browser, permit: Permit, target: str, operator: str,
             clock: Callable[[], datetime] = utc_now) -> dict:
    permit.check(target, operator, clock())
    html = FIXTURE.read_bytes()
    with isolated_page(browser, permit, target, operator, clock, html) as (page, guard):
        expect(page.get_by_test_id("price")).to_contain_text("49")
        guard()
        page.locator("#add").click()
        guard()
        expect(page.locator("#checkout")).to_be_visible()
        expect(page.locator("#place-order")).to_be_hidden()
        expect(page.get_by_role("status")).to_be_empty()
        guard()
    return {"check": "T11", "scope": "synthetic-only", "scenario": SCENARIO,
            "fixture_sha256": hashlib.sha256(html).hexdigest(), "chromium": browser.version,
            "cart": "created", "checkout": "not submitted", "cleanup": "isolated context closed",
            "unavailable": ["payment", "email", "warehouse", "shipping", "order export"],
            "unverified": ["merchant staging", "provider logs", "backup restore"]}


if __name__ == "__main__":
    start = utc_now()
    local_permit = Permit(TARGET, "local-qa", SCENARIO, start, start + timedelta(minutes=5))
    with sync_playwright() as pw, pw.chromium.launch(executable_path=os.getenv("SHOPPER_CHROMIUM")) as browser:
        print(json.dumps(rehearse(browser, local_permit, TARGET, "local-qa")))
