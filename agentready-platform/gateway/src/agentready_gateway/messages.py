"""Customer messages: the answer a person writes in the panel, and example messages for the demo account."""

from __future__ import annotations

import re
from typing import Any

from .common import Problem
from .mail import Mailer
from .upstream import CommerceFlow, UpstreamError

ADDRESS = re.compile(r"[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+")
UNREACHABLE = ("example.com", "example.org", "example.net", ".example", ".invalid", ".test", ".localhost")
# Invented customers. {order}: an order of the shop, whose own customer then writes.
EXAMPLES = (
    ("Where is my parcel?", "Hello, I ordered on your site and I still have no tracking number. Order {order}. "
     "I need it before the weekend because it is a birthday present. When will you send it?", "Emma Clarke"),
    ("Wrong delivery address", "Hi, I made a mistake in the address of order {order}. The flat number is 14, not 4. "
     "Can you still change it before you send the parcel?", "Tomasz Wójcik"),
    ("The mug arrived broken", "Good morning, the parcel came today, but one mug is broken. The box was not damaged. "
     "I have photos. Can you send me a new one? Order {order}.", "Laura Hoffmann"),
    ("Can I return a lamp?", "Hello, I bought a lamp and it is too big for my table. I have not used it. How many days "
     "do I have to send it back, and who pays for the parcel?", "Daniel Novak"),
    ("Charged twice?", "Hi, I see two payments of the same amount on my bank account for one order. Please check this "
     "as soon as possible.", "Sofia Rossi"),
    ("Invoice for my company", "Good afternoon, I need an invoice with the tax number of my company for order {order}. "
     "Where can I send you the details?", "Marek Zieliński"),
)


def for_demo(email: str) -> bool:
    return email.endswith("@demo.example")


def add_examples(api: CommerceFlow) -> int:
    """Messages that wait for an answer. Those about an order use the newest open orders of the shop."""
    rows = api.request("GET", "/api/orders", params={"limit": 50})["items"]
    open_orders = [row["order_id"] for row in rows if row["status"] in ("processing", "on-hold", "pending")]
    orders = iter(open_orders or [row["order_id"] for row in rows])
    for subject, body, name in EXAMPLES:
        message: dict[str, Any] = {"subject": subject, "customer_name": name,
                                   "customer_email": f"{name.split()[0].lower()}@example.com"}
        number = next(orders, None) if "{order}" in body else None
        if number is not None:
            message = {"subject": subject, "order_id": number}  # its sender is the customer of the order
        text = body.replace("{order}", f"#{number}" if number else "from last week")
        api.request("POST", "/api/tickets", json={**message, "body": text})
    return len(EXAMPLES)


def answer(api: CommerceFlow, mailer: Mailer, ticket_id: int, text: str, *, shop: str, by: str) -> dict[str, Any]:
    """The e-mail first, then the record: an answer marked as sent has really left."""
    ticket = api.request("GET", f"/api/tickets/{ticket_id}")
    if ticket["answered_at"]:
        raise Problem(409, "already_answered", "Somebody has already answered this message.")
    to = str(ticket["customer_email"])
    reachable = bool(ADDRESS.fullmatch(to)) and not to.lower().endswith(UNREACHABLE)
    sent = False
    if mailer.on and reachable:
        sent = mailer.answer(to, shop, ticket["subject"], text, by)
        if not sent:
            raise Problem(502, "mail_failed", "The e-mail did not leave, so nothing was saved. Try again in a minute.")
    try:
        result: dict[str, Any] = api.request("POST", f"/api/tickets/{ticket_id}/reply",
                                             json={"text": text, "sent": sent}, headers={"X-Reviewer": by})
    except UpstreamError as exc:
        if exc.status == 409:
            raise Problem(409, "already_answered", "Somebody has already answered this message.") from exc
        raise
    return result
