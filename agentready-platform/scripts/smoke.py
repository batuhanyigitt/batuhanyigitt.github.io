"""End-to-end smoke test against a running platform seeded with `make demo` or `make dev-demo`.

Signs in through the gateway as each demo person and checks that every module answers through one API, with the
store and role limits in place. Standard library only. Exit 0 when every check passes.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

PAGES = {"/orders": "Orders", "/reviews": "Orders waiting for you", "/profit": "Profit", "/pricing?view=stock": "Stock",
         "/campaigns/check": "Can I afford a sale?", "/stores/new": "Add a store", "/messages": "Messages",
         "/calculator": "Order profitability", "/calculator/shipping": "Free shipping",
         "/calculator/analysis": "30-day analysis", "/simulation": "Store simulation", "/readiness": "Storefront readiness",
         "/analyzer": "Store analyzer"}
FAILURES: list[str] = []


def call(base: str, method: str, path: str, token: str | None = None, body: dict | None = None) -> tuple[int, dict]:
    request = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body else None)
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def check(name: str, ok: bool, detail: object = "") -> None:
    print(("ok    " if ok else "FAIL  ") + name + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        FAILURES.append(name)


def test_shop(base: str, organization: int, real: int, tokens: dict) -> None:
    """Adds a test shop, sells its products for a month, reads the profit and deletes the shop again."""
    owner, form = tokens["owner"], {"name": f"Smoke {time.time_ns()}", "kind": "test", "sample": "coffee"}
    status, _ = call(base, "POST", f"/organizations/{organization}/stores", tokens["operator"], form)
    check("an operator cannot add a store", status == 403, status)
    status, added = call(base, "POST", f"/organizations/{organization}/stores", owner, form)
    check("the owner adds a test shop with products", status == 201, added)
    if status != 201:
        return
    shop = f"/stores/{added['store_id']}"
    status, made = call(base, "POST", shop + "/test/orders", owner, {"count": 50})
    check("the test shop sells its products", status == 201 and made.get("orders") == 50, made)
    status, order = call(base, "POST", shop + "/test/order", owner,
                         {"lines": [{"sku": "ESPRESSO-BLEND-1-KG", "qty": 1}], "coupon": {"kind": "percent", "value": 50}})
    check("half price on a thin margin is a loss", order.get("charged") == 6449 and order.get("profit", 0) < 0, order)
    status, report = call(base, "GET", shop + "/profit?days=30", owner)
    counted = report.get("orders", 0) + report.get("excluded", 0) + report.get("incomplete", 0)
    money = sum(report.get(name, 0) for name in ("goods", "carrier", "payment", "packaging", "profit"))
    check("the profit report adds up", counted == 51 and money == report.get("revenue"), report)
    status, plan = call(base, "GET", shop + "/plan?margin=20", owner)
    mill = next((row for row in plan.get("products", []) if row["sku"] == "MLYNEK-RECZNY-STALOWY"), {})
    check("prices: a thin margin is found and a better price is named",
          mill.get("price") == 19900 and mill.get("price_state") in {"low", "loss"} and mill["target_price"] > 19900, mill)
    call(base, "POST", shop + "/expenses", owner, {"name": "Ads", "category": "ads", "amount": 30000, "monthly": False,
                                                   "starts": report["to"]})
    call(base, "PUT", shop + "/goal", owner, {"goal": 99_000_000})
    status, state = call(base, "GET", shop + "/attention", owner)
    check("the overview names what needs attention", {"losing_orders", "goal"} <= {item["kind"] for item in
                                                                                  state.get("items", [])}, state)
    start, end = (date.fromisoformat(report["to"]) - timedelta(days=back) for back in (9, 3))
    status, saved = call(base, "POST", shop + "/campaigns", owner, {
        "name": "Smoke", "kind": "percent", "value": 40, "starts": start.isoformat(), "ends": end.isoformat()})
    call(base, "POST", f"{shop}/campaigns/{saved.get('id')}/simulate", owner, {"extra_percent": 50})
    status, campaigns = call(base, "GET", shop + "/campaigns", owner)
    result = (campaigns.get("items") or [{}])[0].get("result") or {}
    check("a finished campaign is compared with the days before it", result.get("days") == 7
          and result["during"]["orders"] > 0 and result["change"] < 0, campaigns)
    status, _ = call(base, "GET", shop + "/plan", tokens["operator"])
    check("an operator sees no prices and profit", status == 403, status)
    status, ai = call(base, "GET", shop + "/ai", owner)
    status, body = call(base, "POST", shop + "/ai/profit", owner, {"days": 30})
    check("AI explains the profit, or says that it is off",
          status == 200 if ai.get("on") else body.get("code") == "ai_off", body)
    status, body = call(base, "POST", f"/stores/{real}/test/orders", owner, {"count": 1})
    check("a real shop refuses test orders", body.get("code") == "not_a_test_shop", body)
    call(base, "DELETE", shop, owner)
    status, _ = call(base, "GET", shop + "/profit", owner)
    check("a deleted test shop is gone", status == 404, status)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gateway", default="http://127.0.0.1:8000")
    parser.add_argument("--console", default="http://127.0.0.1:3000")
    parser.add_argument("--credentials", type=Path, default=Path(".platform/demo-credentials.json"))
    args = parser.parse_args()
    people = {person["role"]: person for person in json.loads(args.credentials.read_text(encoding="utf-8"))}
    base = args.gateway

    status, _ = call(base, "POST", "/auth/login", body={"email": "owner@demo.example", "password": "not it at all"})
    check("a wrong password is refused", status == 401, status)
    tokens = {}
    for role, person in people.items():
        status, body = call(base, "POST", "/auth/login", body={"email": person["email"], "password": person["password"]})
        check(f"{role} signs in", status == 200, status)
        tokens[role] = body.get("token")

    status, me = call(base, "GET", "/me", tokens["owner"])
    stores = {store["name"]: store for org in me.get("organizations", []) for store in org["stores"]}
    check("the owner sees the agency's three stores", set(stores) >= {"Oakline Home", "Bergwerk Outdoor", "Lale Bebek"})
    oakline, bergwerk = stores["Oakline Home"]["id"], stores["Bergwerk Outdoor"]["id"]

    # Seeding enqueues work. Wait only while the worker still has new tickets.
    deadline = time.monotonic() + 45
    while True:
        status, overview = call(base, "GET", f"/stores/{oakline}/overview", tokens["owner"])
        pending = (overview.get("tickets") or {}).get("new", 0)
        if status != 200 or not pending or time.monotonic() >= deadline:
            break
        time.sleep(1)
    orders, tickets, knowledge = overview.get("orders") or {}, overview.get("tickets") or {}, overview.get("knowledge") or {}
    check("CommerceFlow answers through the gateway", status == 200 and orders.get("pending_reviews", 0) > 0, overview)
    check("tickets were triaged by the worker", tickets.get("triaged", 0) >= 1, tickets)
    check("some drafts cite a verified KnowledgeCore policy", tickets.get("with_policy_source", 0) >= 1, tickets)
    check("customer messages wait for an answer", tickets.get("waiting", 0) >= 1, tickets)
    check("KnowledgeCore is reachable", knowledge.get("reachable") is True, knowledge)

    status, orders_page = call(base, "GET", f"/stores/{oakline}/orders?limit=100", tokens["operator"])
    routes = {item["route"] for item in orders_page.get("items", []) if item["needs_review"]}
    check("no flagged order is routed to fulfilment", status == 200 and "fulfil" not in routes, routes)

    status, answer = call(base, "POST", f"/stores/{oakline}/knowledge/ask", tokens["support_agent"],
                          {"question": "How many days do I have to return something I bought?", "view": "customer"})
    cited = [chunk for claim in answer.get("claims", []) for chunk in claim["chunk_ids"]]
    check("a policy question is answered with citations", status == 200 and answer.get("status") == "answered"
          and all(chunk.startswith("oakline-") for chunk in cited) and cited, answer)
    status, answer = call(base, "POST", f"/stores/{oakline}/knowledge/ask", tokens["owner"],
                          {"question": "How much goodwill credit can support give?", "view": "customer"})
    check("a customer cannot read internal procedures", status == 200 and "goodwill" not in str(answer.get("sources"))
          and (answer.get("written") or answer.get("status") == "insufficient_evidence"), answer)

    status, _ = call(base, "GET", f"/stores/{oakline}/orders", tokens["support_agent"])
    check("a support agent cannot open orders", status == 403, status)
    status, body = call(base, "GET", f"/stores/{bergwerk}/orders", tokens["owner"])
    check("a store without order operations says so", status == 409 and body.get("code") == "not_connected", status)
    basket = {"order_id": "A", "shipping": 0, "refunded_shipping": 0, "expenses": 15800,
              "lines": [{"line_id": "1", "sku": "KAWA", "qty": 1, "net_sales": 20000, "refunded": 0}]}
    status, limits = call(base, "POST", f"/stores/{oakline}/insights/v1/campaign/safe-discount", tokens["owner"],
                          {"orders": [basket], "target_percent": 10, "vat_bps": 2300})
    check("the campaign page finds the highest safe discount", limits.get("all", {}).get("safe") == 12, limits)
    status, plan = call(base, "GET", f"/stores/{bergwerk}/numbers/simulation?source=example", tokens["owner"])
    check("the simulation has numbers to start from", (plan.get("values") or {}).get("orders", 0) > 0, plan)
    status, _ = call(base, "GET", f"/stores/{oakline}/overview")
    check("no token, no data", status == 401, status)
    test_shop(base, stores["Oakline Home"]["organization_id"], oakline, tokens)

    try:
        with urllib.request.urlopen(args.console + "/login", timeout=20) as response:
            check("the console serves the sign-in page", response.status == 200)
        polish = urllib.request.Request(args.console + "/login", headers={"Accept-Language": "pl-PL,pl;q=0.9"})
        with urllib.request.urlopen(polish, timeout=20) as response:
            check("the console speaks Polish to a Polish browser", "Zaloguj się" in response.read().decode())
        for path, title in PAGES.items():
            page = urllib.request.Request(args.console + path, headers={"Cookie": f"ar_session={tokens['owner']}"})
            with urllib.request.urlopen(page, timeout=30) as response:
                check(f"the page {path} opens", f"<h1>{title}</h1>" in response.read().decode(), path)
    except urllib.error.URLError as exc:
        check("the console serves the sign-in page", False, exc)

    print(f"\n{len(FAILURES)} failed" if FAILURES else "\nall checks passed")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
