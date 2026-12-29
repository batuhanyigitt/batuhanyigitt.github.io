"""Storefront readiness checks through the AgentReady engine and the Cloud reader's network policy."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from decimal import Decimal
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from agentready.public import PATHS, render, scan

Reader = Callable[[str], Awaitable[tuple[str, bytes]]]
DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
SAMPLE_HOST = "oakline.example"
SAMPLE_CHECKS = {"store_api": "ok", "ucp": "http_404", "product": "ok"}


def valid_domain(value: str) -> str | None:
    """A bare lowercase host name, or None. Schemes, paths, ports, IPs and local names are refused."""
    host = value.strip().lower().removesuffix(".")
    if len(host) > 253 or not DOMAIN.fullmatch(host):
        return None
    if host.rsplit(".", 1)[-1] in {"localhost", "local", "internal", "home", "lan", "onion"}:
        return None
    return host


def run_scan(host: str, reader: Reader | None = None) -> tuple[dict[str, str], str]:
    """Three bounded public GETs. The Cloud reader refuses non-public addresses and redirects."""
    if reader is None:
        from agentready_cloud.client import read_public

        reader = read_public
    results = asyncio.run(scan(host, reader))
    return results, render(host, results)


def sample_report() -> tuple[str, dict[str, str], str]:
    html = render(SAMPLE_HOST, SAMPLE_CHECKS).replace(
        "<footer>", "<footer><strong>Sample report with synthetic results.</strong> ", 1
    )
    return SAMPLE_HOST, dict(SAMPLE_CHECKS), html


def summary(checks: dict[str, str]) -> dict[str, int]:
    return {"passed": sum(checks.get(key) == "ok" for key in PATHS), "total": len(PATHS)}


def homepage(value: str) -> str | None:
    if not value.isascii() or "\\" in value or any(ord(c) <= 32 or ord(c) == 127 for c in value):
        return None
    try:
        parts = urlsplit(value if "://" in value else "https://" + value)
    except ValueError:
        return None
    host = valid_domain(parts.netloc)
    return f"https://{host}/" if host and parts.scheme == "https" else None


class LinkLabels(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.label: str | None = None
        self.labels: list[str] = []
        self.links: dict[str, str] = {}
        self.parts: list[str] = []
        self.skip = 0
        self.cards: list[list[str]] = []
        self.depth = 0
        self.card: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript", "template", "del", "s"}:
            self.skip += 1
        if self.skip:
            return
        if tag in {"p", "li", "div", "br", "tr", "h2", "h3"}:
            self.parts.append("\n")
        classes = (dict(attrs).get("class") or "").split()
        if self.depth and tag in {"div", "li", "article"}:
            self.depth += 1
        elif tag in {"div", "li", "article"} and set(classes) & {
            "product-miniature-name-price", "product", "product-card", "wc-block-product"
        }:
            self.depth = 1
            self.card = []
        if tag == "a":
            href = dict(attrs).get("href") or ""
            self.href = href
            self.label = "" if href.strip() and not href.startswith("#") else None

    def handle_data(self, data: str) -> None:
        if self.skip:
            return
        self.parts.append(data)
        if self.depth and data.strip() and len(self.card) < 60:
            self.card.append(" ".join(data.split()))
        if self.label is not None:
            self.label = (self.label + data)[:120]

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "template", "del", "s"}:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag in {"p", "li", "div", "tr", "h2", "h3"}:
            self.parts.append("\n")
        if self.depth and tag in {"div", "li", "article"}:
            self.depth -= 1
            if not self.depth:
                self.cards.append(self.card)
        if tag == "a" and self.label is not None:
            label = " ".join(self.label.split())
            if label and "@" not in label and not re.search(r"\d{4}", label):
                self.labels.append(label)
                self.links.setdefault(label, self.href)
            self.label = None


TOPICS = (
    ("Delivery", r"shipping|delivery|dostaw|wysył|versand|lieferung|kargo|teslimat",
     "When will my order arrive?", "Show delivery costs and estimated dates near the buy button."),
    ("Returns", r"returns?|refund|zwrot|reklamac|rückgabe|retoure|iade",
     "How do I return an item?", "Summarize the return window and first step on product pages."),
    ("Contact", r"contact|kontakt|support|iletişim|i̇letişim|destek",
     "How can I get help?", "Offer a support shortcut with an expected response time."),
)


MONEY = re.compile(r"(?<![\d.,])(\d{1,6}(?:[.,]\d{1,2})?)\s*(zł|PLN|EUR|€|USD|TRY|₺)(?!\w)", re.I)
PERIOD = re.compile(r"\b\d{1,3}(?:\s*[-–]\s*\d{1,3})?\s*(?:(?:business|working|calendar) )?(?:dni|days?|tage[n]?|gün|hours?|godzin\w*)\b", re.I)
POLICY = (r"dostaw|wysył|ship|deliver|liefer|versand|kargo|teslim", r"zwro|zwró|odstąpi|return|refund|rück|retour|iade")


def public_path(source: str, href: str) -> str | None:
    try:
        url = urlsplit(urljoin(source, href))
    except ValueError:
        return None
    if (url.scheme != "https" or url.netloc != urlsplit(source).netloc or url.query
            or not re.fullmatch(r"/[a-zA-Z0-9_./-]{1,300}", url.path)
            or re.search(r"cart|checkout|logout|account|delete|confirm|potwierdz|admin|wp-json", url.path, re.I)):
        return None
    return source.rstrip("/") + url.path


def parse_page(body: bytes) -> LinkLabels:
    parser = LinkLabels()
    parser.feed(body.decode("utf-8", errors="replace"))
    parser.close()
    return parser


def lines(page: LinkLabels) -> list[str]:
    return [" ".join(line.split()) for line in "".join(page.parts).splitlines()
            if 5 <= len(line.strip()) <= 320 and "@" not in line and not re.search(r"\d{6}", line)]


def money(match: re.Match[str]) -> tuple[Decimal, str]:
    unit = match[2].upper()
    return Decimal(match[1].replace(",", ".")), {"ZŁ": "PLN", "€": "EUR", "₺": "TRY"}.get(unit, unit)


def bundle_options(samples: list[tuple[str, Decimal]], target: Decimal, currency: str,
                   *, strict: bool = False) -> list[dict[str, str]]:
    """Rank unique pairs by smallest excess above the banner threshold."""
    pairs = []
    for index, (first, price) in enumerate(samples):
        for second, other in samples[index + 1:]:
            total = price + other
            if (first == second or min(price, other) <= 0 or max(price, other) >= target
                    or total < target or (strict and total == target)):
                continue
            base, extra = (first, second) if price >= other else (second, first)
            pairs.append((total, base, extra, min(price, other)))
    return [{"base": base, "extra": extra, "currency": currency, "total": f"{total:.2f}",
             "addon": f"{addon:.2f}", "excess": f"{total - target:.2f}"}
            for total, base, extra, addon in sorted(pairs)[:3]]


async def prospect(source: str, body: bytes, reader: Reader) -> dict[str, object] | None:
    parser = parse_page(body)
    if not parser.labels:
        return None
    threshold = next((line for line in lines(parser) if re.search(
        r"(?:darmowa dostawa od|free shipping (?:from|over)|versandkostenfrei ab)\s*\d", line, re.I)
        and len(list(MONEY.finditer(line))) == 1), None)
    limit = MONEY.search(threshold) if threshold else None
    samples: list[tuple[str, Decimal]] = []
    products = []
    seen = set()
    for card in parser.cards:
        prices = list(MONEY.finditer(" ".join(card)))
        name = next((t for t in card if len(t) >= 4 and not MONEY.search(t)
                     and t.lower() not in {"sale!", "sale", "bestseller", "new"}), None)
        if not name or len(prices) != 1 or name in seen or "@" in name:
            continue
        seen.add(name)
        amount, unit = money(prices[0])
        gap = None
        if limit and money(limit)[1] == unit:
            gap = max(Decimal(0), money(limit)[0] - amount)
            if amount > 0:
                samples.append((name[:110], amount))
        products.append({"name": name[:110], "price": f"{amount:.2f} {unit}",
                         "gap": f"{gap:.2f} {unit}" if gap is not None else None})
        if len(products) == 8:
            break

    bundles = []
    if limit:
        target, currency = money(limit)
        bundles = bundle_options(samples, target, currency, strict="over" in threshold.lower())
    findings = []
    pages: dict[str, tuple[str, bytes]] = {}
    for index, (topic, pattern, question, suggestion) in enumerate(TOPICS):
        matches = [t for t in parser.labels if re.search(r"\b(?:" + pattern + ")", t, re.I)]
        label = next((t for t in matches if public_path(source, parser.links[t])),
                     matches[0] if matches else None)
        url = public_path(source, parser.links[label]) if label else None
        quote = None
        status = "No matching homepage link detected."
        if label:
            status = "Link found. Check the destination manually."
        if index < 2 and url and re.search(POLICY[index], url, re.I):
            if url not in pages:
                pages[url] = await reader(url)
            result, raw = pages[url]
            status = "Page unavailable. Verify manually."
            if result == "ok":
                quote = next((line for line in lines(parse_page(raw))
                              if PERIOD.search(line) and re.search(POLICY[index], line, re.I)), None)
                status = "Published excerpt" if quote else "No matching time window in the sampled HTML."
        findings.append({"topic": topic, "evidence": label, "question": question, "url": url,
                         "quote": quote, "status": status, "suggestion": suggestion})
    return {"source": source, "checked": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
            "findings": findings, "products": products, "threshold": threshold, "bundles": bundles}
