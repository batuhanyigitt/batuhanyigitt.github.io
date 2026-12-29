"""The AgentReady page inside WordPress: a short summary of the shop, and a button that opens the panel.

The plugin never shows the panel itself. It asks for a few totals with the store's key, and for a link that works once.
A link signs a person in only after this person signed in with a password once and agreed to it on the panel.
"""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Path, Request
from pydantic import Field

from . import adviser
from .accounting_pages import ledger_of
from .common import MAX_ID, Connector, Problem, StoreId, User, client_place, db, store_of
from .contribution import Snapshot
from .links import LinkInput
from .tools import Books
from .upstream import UpstreamError

router = APIRouter()
EVERYONE = ("owner", "operator", "support_agent")
LOCAL = "http://localhost:3000"
WpUser = Annotated[int, Path(gt=0, le=MAX_ID)]


class OpenInput(Snapshot):
    wp_user: int = Field(gt=0, le=MAX_ID)
    wp_name: str = Field(default="", max_length=120)


def _gone() -> Problem:
    return Problem(410, "link_gone", "This link does not work any more. Press the button in WordPress again.")


def _by_plugin(request: Request) -> None:
    if "x-agentready-catalog" not in request.headers:
        raise Problem(403, "plugin_only", "Only the WordPress plugin can ask for this.")


@router.get("/stores/{store_id}/insights/v1/summary")
def summary(store_id: StoreId, request: Request, user: Connector) -> dict[str, Any]:
    """Totals only: no order and no product. The plugin shows them to administrators of the shop."""
    _by_plugin(request)
    store = store_of(request, user, store_id, ("owner",))
    if store["currency"] != "PLN":
        raise Problem(422, "unsupported_currency", "Profit reports require a PLN store.")
    books, ledger = Books(request, store), ledger_of(request, store)
    month, steps = books.month(), adviser.steps(books, ledger)
    waiting = {"reviews": 0, "messages": 0}
    module = request.app.state.commerceflow.get(store["commerceflow_instance"])
    if module is not None:
        try:
            found = module.request("GET", "/api/pulse")
            waiting = {name: int(found.get(name) or 0) for name in waiting}
        except (UpstreamError, Problem):
            pass  # the totals are still useful
    due = next((row for row in ledger.deadlines() if row["amount"]), None)
    return {"month": month["first"], "orders": month["orders"], "sales": month["revenue"], "profit": month["profit"],
            "goal": month["goal"], "waiting": waiting, "steps": len(steps),
            "more_a_month": sum(step["amount"] for step in steps if step["per"] == "month"),
            "next_payment": {"kind": due["kind"], "amount": due["amount"], "on": due["on"]} if due else None}


@router.post("/stores/{store_id}/insights/v1/open", status_code=201)
def make_link(store_id: StoreId, body: OpenInput, request: Request, user: Connector) -> dict[str, str]:
    _by_plugin(request)
    if db(request).store_for_user(user["id"], store_id) is None:
        raise Problem(404, "not_found", "Store not found.")
    token = db(request).create_panel_link(store_id, body.wp_user, " ".join(body.wp_name.split()))
    base = request.app.state.mailer.public_url or LOCAL
    # After the # sign, so that no server log has it.
    return {"url": f"{base}/open#{token}"}


@router.post("/auth/open")
def open_panel(body: LinkInput, request: Request) -> dict[str, Any]:
    """Signs in a person who agreed to it before. For anybody else it only says which shop the link is for."""
    place = client_place(request)
    if request.app.state.open_by_place.blocked(place):
        raise Problem(429, "too_many_attempts", "Too many failed sign-ins. Try again in 15 minutes.")
    link = db(request).panel_link(body.token)
    if link is None:
        request.app.state.open_by_place.fail(place)
        raise _gone()
    if link["user_id"] is None or db(request).store_for_user(link["user_id"], link["store_id"]) is None:
        db(request).keep_panel_link(body.token, minutes=15)  # time to type a password once
        return {"known": False, "store_id": link["store_id"], "store": link["store"], "wp_name": link["wp_name"]}
    if not db(request).use_panel_link(body.token):  # used by another request in the same moment
        raise _gone()
    token, expires = db(request).create_session(link["user_id"], request.app.state.session_hours)
    db(request).record("auth.opened_from_wordpress", user_id=link["user_id"], store_id=link["store_id"])
    return {"known": True, "store_id": link["store_id"], "token": token, "expires_at": expires}


@router.post("/stores/{store_id}/openers", status_code=201)
def remember(store_id: StoreId, body: LinkInput, request: Request, user: User) -> dict[str, str]:
    """The person is signed in and says: this WordPress user is me."""
    store = store_of(request, user, store_id, EVERYONE)
    link = db(request).panel_link(body.token)
    if link is None or link["store_id"] != store_id:
        raise _gone()
    db(request).use_panel_link(body.token)
    db(request).add_opener(store_id, link["wp_user"], link["wp_name"], user["id"])
    db(request).record("panel.opener_added", user_id=user["id"], organization_id=store["organization_id"],
                       store_id=store_id)
    return {"status": "remembered"}


@router.get("/stores/{store_id}/openers")
def openers(store_id: StoreId, request: Request, user: User) -> dict[str, Any]:
    store_of(request, user, store_id, ("owner",))
    return {"items": db(request).openers(store_id)}


@router.delete("/stores/{store_id}/openers/{wp_user}")
def forget(store_id: StoreId, wp_user: WpUser, request: Request, user: User) -> dict[str, str]:
    store = store_of(request, user, store_id, ("owner",))
    if not db(request).delete_opener(store_id, wp_user):
        raise Problem(404, "not_found", "Not found.")
    db(request).record("panel.opener_removed", user_id=user["id"], organization_id=store["organization_id"],
                       store_id=store_id)
    return {"status": "deleted"}

