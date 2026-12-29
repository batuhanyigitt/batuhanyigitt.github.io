"""Holds flagged WooCommerce orders, writes private decision notes, releases approved orders and cancels rejected ones.

It talks to two endpoints, added by woo/mu-plugins/commerceflow-review-notes.php, with its own credentials (a
user with the "CommerceFlow note writer" role). They can put an order on hold, take back only a hold that they made
themselves, and cancel an order that is not sent yet. WooCommerce's own API would need publish_shop_orders, which also
allows creating orders and refunds.

No retry loop here: the note is written by a job, and the worker retries transient failures with backoff.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from commerceflow.http import HttpTransport, TransportError
from commerceflow.integrations.woo_client import WooApiError
from commerceflow.jobs.retry import TransientError, is_transient_status, parse_retry_after

ROUTE = "/wp-json/commerceflow/v1/orders/{order_id}/review-notes"
HOLD_ROUTE = "/wp-json/commerceflow/v1/orders/{order_id}/hold"
NO_ORDER = "commerceflow_order_not_found"

HINTS = {
    "rest_no_route": "the commerceflow-review-notes mu-plugin is missing on the store, or it is an old version",
    "rest_forbidden": "the notes user needs the 'CommerceFlow note writer' role",
    "incorrect_password": "the notes user's application password is wrong",
    "invalid_username": "the notes user does not exist",
    NO_ORDER: "the order does not exist in WooCommerce",
}


@dataclass(frozen=True)
class NoteResult:
    note_id: int
    created: bool  # False: a note with the same marker was already there, nothing was added
    order_status: str = ""  # what WooCommerce says after the decision


class WooReviewNotes:
    def __init__(self, base_url: str, user: str, password: str, transport: HttpTransport, *,
                 timeout: float = 10.0) -> None:
        self.base = base_url.rstrip("/")
        self.auth = (user, password)
        self.transport = transport
        self.timeout = timeout

    def hold(self, order_id: int, review_id: int) -> str:
        """Puts a paid order on hold and returns its status. An order that is already sent stays as it is."""
        data = self._post(HOLD_ROUTE.format(order_id=order_id), {"review_id": review_id})
        try:
            return str(data["order_status"])
        except (KeyError, TypeError) as exc:
            raise WooApiError(200, "unexpected response to a hold request") from exc

    def add_review_note(self, order_id: int, marker: str, note: str, *, cancel_order: bool = False,
                        release_order: bool = False) -> NoteResult:
        payload: dict[str, Any] = {"marker": marker, "note": note}
        if cancel_order:
            payload["cancel_order"] = True
        if release_order:
            payload["release_order"] = True
        data = self._post(ROUTE.format(order_id=order_id), payload)
        if cancel_order and isinstance(data, dict) and data.get("cancel_acknowledged") is not True:
            raise WooApiError(200, "the order was not cancelled: the commerceflow-review-notes mu-plugin on the store "
                                   "is an old version")
        try:
            return NoteResult(note_id=int(data["note_id"]), created=bool(data["created"]),
                              order_status=str(data.get("order_status") or ""))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise WooApiError(200, f"unexpected response: {str(data)[:200]}") from exc

    def _post(self, route: str, payload: dict[str, Any]) -> Any:
        url = self.base + route
        try:
            resp = self.transport.request("POST", url, json=payload,
                                          auth=self.auth, timeout=self.timeout)
        except TransportError as exc:  # includes timeouts: the note may or may not exist; the retry finds out
            raise TransientError(f"network error: {exc}") from exc
        if is_transient_status(resp.status):
            raise TransientError(f"HTTP {resp.status}", retry_after=parse_retry_after(resp.headers.get("retry-after")))
        if resp.status >= 400:
            raise WooApiError(resp.status, _explain(resp.status, resp.text(300)))
        try:
            return resp.json()
        except ValueError as exc:
            raise WooApiError(resp.status, f"unexpected response: {resp.text(200)}") from exc


def _explain(status: int, body: str) -> str:
    for code, hint in HINTS.items():
        if f'"{code}"' in body:
            return f"{hint} ({code})"
    if status in (401, 403):
        return f"the notes user cannot write review notes: {body}"
    return body
