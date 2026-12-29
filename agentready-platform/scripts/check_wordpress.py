"""End-to-end check of `make wordpress`: buys in the shop like a visitor, then follows the orders into the panel and back.

Standard library only. SHOP_WP and GATEWAY_URL replace the two docker commands when the services run without Docker.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHOP = "http://localhost:8090"
WP = shlex.split(os.environ.get("SHOP_WP", "docker compose exec -T -u www-data wordpress wp"))
GATEWAY = os.environ.get("GATEWAY_URL", "")
CREDENTIALS = ("docker compose run --rm -T --no-deps --entrypoint cat init /run/platform/demo-credentials.json"
               if not GATEWAY else "cat .platform/demo-credentials.json")
CALL = """
import sys, urllib.error, urllib.request
method, url, token, body = sys.stdin.read().split("\\n", 3)
headers = {"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})}
try:
    answer = urllib.request.urlopen(urllib.request.Request(url, body.encode() or None, headers, method=method), timeout=60)
except urllib.error.HTTPError as error:
    sys.exit(f"{method} {url}: {error.code} {error.read()[:300]}")
sys.stdout.buffer.write(answer.read())
"""


def run(command: list[str], data: str = "") -> str:
    done = subprocess.run(command, cwd=ROOT, input=data, capture_output=True, text=True, encoding="utf-8", check=False)
    if done.returncode:
        sys.exit(f"FAIL  {' '.join(command[:7])}\n{done.stderr[-1500:]}{done.stdout[-500:]}")
    return done.stdout


def panel(method: str, path: str, body: dict | None = None, token: str = "") -> str:
    python = [sys.executable] if GATEWAY else ["docker", "compose", "exec", "-T", "gateway", "python"]
    url = (GATEWAY or "http://127.0.0.1:8000") + path
    return run([*python, "-c", CALL], "\n".join((method, url, token, json.dumps(body) if body else "")))


def status(order: int) -> str:
    return run([*WP, "eval", f"echo 'STATUS ' . wc_get_order({order})->get_status();"]).rsplit("STATUS ", 1)[1].strip()


def staff(order: int, new: str) -> None:
    """A person of the shop changes the status of an order in the WooCommerce admin."""
    run([*WP, "eval", f"wp_set_current_user(1); wc_get_order({order})->update_status('{new}', '', true);"])


def buy(sku: str, pieces: int, **instead: str) -> int:
    """The checkout page of WooCommerce makes the same calls."""
    def store(method: str, path: str, body: dict | None = None) -> dict:
        request = urllib.request.Request(f"{SHOP}/wp-json/wc/store/v1/{path}", json.dumps(body).encode() if body else None,
                                         {"Content-Type": "application/json", **cart}, method=method)
        try:
            with urllib.request.urlopen(request, timeout=60) as answer:
                cart["Cart-Token"] = answer.headers.get("Cart-Token") or cart.get("Cart-Token", "")
                return json.load(answer)
        except urllib.error.HTTPError as error:
            sys.exit(f"FAIL  shop {method} {path}: {error.code} {error.read()[:400]!r}")

    cart: dict[str, str] = {}
    store("GET", "cart")
    [product] = store("GET", f"products?sku={sku}")
    # The "Add to cart" button of the shop page sends its request inside a batch.
    [added] = store("POST", "batch", {"requests": [{
        "path": "/wc/store/v1/cart/add-item", "method": "POST", "headers": dict(cart),
        "body": {"id": product["id"], "quantity": pieces}}]})["responses"]
    if added["status"] != 201:
        sys.exit(f"FAIL  Add to cart: {added}")
    person = {"first_name": "Kasia", "last_name": "Maj", "address_1": "Leśna 8", "city": "Poznań", "postcode": "60-101",
              "country": "PL", "state": "", "company": "", "address_2": "", "phone": "", **instead}
    order = store("POST", "checkout", {"billing_address": {**person, "email": "kasia@example.com"},
                                       "shipping_address": person, "payment_method": "cod"})
    return order["order_id"]


def until(what: str, check, seconds: int = 90):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if found := check():
            print(f"PASS  {what}", flush=True)
            return found
        urllib.request.urlopen(SHOP, timeout=60).close()  # like any visitor: WordPress does its waiting jobs then
        time.sleep(2)
    sys.exit(f"FAIL  {what} (waited {seconds} seconds)")


def main() -> None:
    owner = next(person for person in json.loads(run(shlex.split(CREDENTIALS))) if person["role"] == "owner")
    token = json.loads(panel("POST", "/auth/login", {"email": owner["email"], "password": owner["password"]}))["token"]
    organizations = json.loads(panel("GET", "/me", token=token))["organizations"]
    store = next(s["id"] for o in organizations for s in o["stores"] if s["name"] == "Oakline Home")

    def sales() -> str:
        return panel("GET", f"/stores/{store}/profit.csv?days=30", token=token)

    def waiting(order: int) -> dict | None:
        after = 0
        while after is not None:
            page = json.loads(panel("GET", f"/stores/{store}/reviews?status=pending&limit=100&after_id={after}", token=token))
            if found := next((r for r in page["items"] if r["order_id"] == order), None):
                return found
            after = page["next_after_id"]
        return None

    until("the example sales of the shop are in the panel", lambda: "5001" in sales() or sales().count("\n") > 20)
    small, big = buy("MUG-CER-01", 2), buy("CHR-OAK-01", 3)
    until(f"order {small} from the checkout is in the profit report", lambda: str(small) in sales())
    review = until(f"order {big} waits in the review queue", lambda: waiting(big))
    until("and WooCommerce put it on hold", lambda: status(big) == "on-hold")
    if waiting(small) or status(small) != "processing":
        sys.exit(f"FAIL  the normal order {small} should not wait")
    panel("POST", f"/stores/{store}/reviews/{review['review_id']}/decision",
          {"decision": "approve", "reason": "We know this customer."}, token)
    until("a yes in the panel releases it in WooCommerce", lambda: status(big) == "processing")

    # Nobody sends a parcel to an invented address. Cash on delivery makes such an order "Processing" at once.
    strange = buy("MUG-CER-01", 1, first_name="asdf", last_name="qwerty", address_1="sdfsdf", city="dfgdfg", postcode="00-999")
    until(f"order {strange} with an invented address is on hold in WooCommerce", lambda: status(strange) == "on-hold")
    seen = json.loads(panel("GET", f"/stores/{store}/orders/{strange}", token=token))
    failed = {check["code"] for check in seen["checks"] if not check["ok"]}
    if failed != {"ADDRESS_CHECK", "NAME_CHECK"} or not waiting(strange):
        sys.exit(f"FAIL  the panel should stop order {strange}: {json.dumps(seen)[:600]}")
    print("PASS  and the panel says what is wrong with it")

    def decision(order: int) -> str:
        """Status in the panel, the answer, and who gave it: both sides must say the same."""
        now = json.loads(panel("GET", f"/stores/{store}/orders/{order}", token=token))
        return f"{now['status']} {now['decision']['status']} {now['decision']['by']}"

    panel("POST", f"/stores/{store}/reviews/{waiting(strange)['review_id']}/decision",
          {"decision": "reject", "reason": "There is no such address."}, token)
    until("a no in the panel cancels it in WooCommerce", lambda: status(strange) == "cancelled")
    until("and the panel says so too", lambda: decision(strange).startswith("cancelled rejected"))
    staff(strange, "processing")
    until("the staff open it again in WooCommerce, and the panel follows",
          lambda: decision(strange) == "processing approved WooCommerce")
    other = buy("MUG-CER-01", 1, first_name="qwrt", last_name="zxcv", address_1="sdfsdf", city="dfgdfg", postcode="00-999")
    until(f"order {other} waits too", lambda: waiting(other) and status(other) == "on-hold")
    staff(other, "cancelled")
    until("the staff cancel it in WooCommerce, and nobody has to decide in the panel any more",
          lambda: decision(other) == "cancelled rejected WooCommerce")

    panel("POST", f"/stores/{store}/orders/{small}/stop", {"reason": "The customer called."}, token)
    until(f"a person stops order {small}, and WooCommerce holds it", lambda: status(small) == "on-hold")
    staff(small, "processing")
    until("the staff send it on in WooCommerce, and the panel follows",
          lambda: decision(small) == "processing approved WooCommerce")

    messages = json.loads(panel("GET", f"/stores/{store}/tickets?answered=false&limit=100", token=token))["items"]
    message = next((row for row in messages if row["customer_name"]), None)
    if message is None:
        sys.exit("FAIL  no example message waits for an answer")
    panel("POST", f"/stores/{store}/tickets/{message['ticket_id']}/reply", {"text": "Your parcel leaves today."}, token)
    answered = json.loads(panel("GET", f"/stores/{store}/tickets/{message['ticket_id']}", token=token))
    if answered["reply"] != "Your parcel leaves today.":
        sys.exit(f"FAIL  the answer to a customer: {json.dumps(answered)[:600]}")
    print("PASS  a customer message is answered in the panel")

    # The page "Test orders": some of today, and past months that the panel can learn from.
    code = ("$left = AgentReady_Test_Orders::fill(4, 240) + AgentReady_Test_Orders::today(12, 60);"
            "echo 'MADE ' . $left . ' ' . wp_json_encode(AgentReady_Test_Orders::send());")
    made = run([*WP, "eval", code])
    if 'MADE 0 {"left":0,"problem":""}' not in made:
        sys.exit(f"FAIL  test orders: {made[-400:]}")
    report = json.loads(panel("GET", f"/stores/{store}/months?months=6&ahead=3", token=token))
    if len(report["rows"]) < 5 or not report["forecast"] or min(row["orders"] for row in report["rows"]) < 25:
        sys.exit(f"FAIL  months: {json.dumps(report)[:600]}")
    print(f"PASS  {report['totals']['orders']} orders in {len(report['rows'])} months give a forecast")

    # The page of the plugin: totals, and a button that opens the panel. The first time the panel asks who it is.
    code = ("wp_set_current_user( (int) get_option( 'agentready_connector_settings' )['owner'] );"
            "delete_transient( 'agentready_connector_summary' );"
            "echo 'PAGE ' . wp_json_encode( array( AgentReady_Connector::summary(), AgentReady_Connector::panel_link() ) );")

    def page() -> tuple[dict, str]:
        found = run([*WP, "eval", code])
        summary, link = json.loads(found[found.index("PAGE ") + 5:].splitlines()[0])
        return summary, link.partition("/open#")[2]

    summary, link = page()
    if not summary or summary["orders"] < 25 or not link:
        sys.exit(f"FAIL  the summary in WordPress: {summary}")
    if json.loads(panel("POST", "/auth/open", {"token": link}))["known"]:
        sys.exit("FAIL  a stranger was signed in from WordPress")
    panel("POST", f"/stores/{store}/openers", {"token": link}, token)
    opened = json.loads(panel("POST", "/auth/open", {"token": page()[1]}))
    if json.loads(panel("GET", "/me", token=opened.get("token", "")))["user"]["email"] != owner["email"]:
        sys.exit("FAIL  WordPress did not open the panel")
    print("PASS  WordPress shows the totals and opens the panel for a person who agreed to it once")

    books = json.loads(panel("GET", f"/stores/{store}/accounting?months=3", token=token))
    sold = json.loads(panel("GET", f"/stores/{store}/months?months=3&ahead=3", token=token))
    if [row["result"] - row["income"] for row in books["rows"]] != [row["kept"] for row in sold["rows"]]:
        sys.exit(f"FAIL  the books and the profit differ: {json.dumps(books)[:600]}")
    tax = json.loads(panel("GET", f"/stores/{store}/accounting/taxes", token=token))
    if tax["no_vat_in_shop"] or not tax["vat"][-1]["sales"]:
        sys.exit(f"FAIL  VAT of the shop: {json.dumps(tax)[:600]}")
    print("PASS  the books say the same as the profit, and know the VAT of WooCommerce")


if __name__ == "__main__":
    main()
