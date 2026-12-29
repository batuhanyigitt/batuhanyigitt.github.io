"""Publish only synthetic Chromium results, never traces or storefront credentials."""
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright
from commerceflow.qa.checks import MARKETS, check_market
from commerceflow.qa.server import serve_storefront


def main():
    root = Path(__file__).resolve().parents[1]
    fixture = root / "commerceflow-ai/qa/storefront/index.html"
    store = os.environ.get("AR_STORE_ID", "")
    if not store.isascii() or not store.isdigit() or len(store) > 19 or not 0 < int(store) < 2**63:
        raise SystemExit("Set AR_STORE_ID to the numeric store ID for this synthetic check.")
    output = root / ".platform/qa" / str(int(store))
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmp, serve_storefront(fixture) as url, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("SHOPPER_CHROMIUM"))
        results = [check_market(browser, url, market, "none", Path(tmp)) for market in MARKETS]
        browser.close()
    report = {"checked": datetime.now(UTC).isoformat(), "markets": [
        {"market": item["market"], "checks": item["checks"]} for item in results]}
    temp = output / f"result-{os.getpid()}.tmp"
    temp.write_text(json.dumps(report))
    temp.replace(output / "latest.json")
    print(json.dumps(report))
    return int(any(item["findings"] for item in results))


if __name__ == "__main__":
    raise SystemExit(main())
