"""The accounting pages: income and costs, VAT and taxes, cash, bills, key figures, and "can I afford it?"."""
from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Path, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import Field, model_validator

from . import advice, connector, profit
from .accounting import Ledger, Settings
from .common import MAX_ID, Problem, StoreId, User, db
from .contribution import Snapshot
from .insights import CouponDay
from .tools import MAX_EXPENSES, Books, owned

router = APIRouter()
ItemId = Annotated[int, Path(gt=0, le=MAX_ID)]
Ahead = Annotated[int, Query(ge=1, le=12)]


class BillInput(Snapshot):
    """A bill to pay, a supplier's invoice, or money that somebody owes the shop."""
    name: str = Field(min_length=1, max_length=120, pattern=r"\S")
    category: Literal["goods", "ads", "software", "rent", "people", "other", "income"]
    amount: int = Field(ge=1, le=9_999_999_999)  # without VAT
    vat: Literal[0, 5, 8, 23] = 23
    starts: CouponDay  # the date on the invoice
    due: CouponDay
    paid: bool = False

    @model_validator(mode="after")
    def in_order(self) -> BillInput:
        if self.due < self.starts:
            raise ValueError("The day to pay comes after the date of the bill")
        return self


class PaidInput(Snapshot):
    paid: bool


class SettingsInput(Snapshot):
    """Only what one form asks: the rest stays as it is."""
    cash: int | None = Field(default=None, ge=-99_999_999_999, le=99_999_999_999)
    payout_days: int | None = Field(default=None, ge=0, le=60)
    reserve: int | None = Field(default=None, ge=0, le=9_999_999_999)
    owner_pay: int | None = Field(default=None, ge=0, le=9_999_999_999)
    vat_payer: bool | None = None
    vat_every: Literal["month", "quarter"] | None = None
    goods_vat: Literal[0, 5, 8, 23] | None = None
    tax_form: Literal["scale", "flat", "lump", "company", "none"] | None = None
    lump_permille: Literal[20, 30, 55, 85, 100, 120, 125, 140, 150, 170] | None = None
    zus: int | None = Field(default=None, ge=0, le=9_999_999)


def ledger_of(request: Request, store: dict[str, Any], *, books: Books | None = None) -> Ledger:
    """Every order that is kept. `books` adds what the stock in the shop is worth."""
    platform = db(request)
    payloads = platform.recent_orders(store["id"], connector.oldest_kept(), profit.LONG_ORDERS)
    return Ledger(payloads, connector.OrderCosts.model_validate(platform.order_costs(store["id"])),
                  platform.cost_history(store["id"]), platform.bills(store["id"]),
                  Settings.model_validate(platform.accounting(store["id"])), datetime.now(UTC),
                  complete=len(payloads) < profit.LONG_ORDERS, stock_value=books.plan()["tied_up"] if books else None)


@router.get("/stores/{store_id}/accounting")
def statement(store_id: StoreId, request: Request, user: User,
              months: Annotated[int, Query(ge=1, le=25)] = 6) -> dict:
    return ledger_of(request, owned(request, user, store_id)).statement(months)


@router.get("/stores/{store_id}/accounting/taxes")
def tax_page(store_id: StoreId, request: Request, user: User) -> dict:
    return ledger_of(request, owned(request, user, store_id)).tax_page()


@router.get("/stores/{store_id}/accounting/cash")
def cash_page(store_id: StoreId, request: Request, user: User, months: Ahead = 3) -> dict:
    return ledger_of(request, owned(request, user, store_id)).cash_page(months)


@router.get("/stores/{store_id}/accounting/figures")
def figures(store_id: StoreId, request: Request, user: User) -> dict:
    store = owned(request, user, store_id)
    return ledger_of(request, store, books=Books(request, store)).figures()


@router.get("/stores/{store_id}/accounting/afford")
def afford(store_id: StoreId, request: Request, user: User, kind: Literal["monthly", "once", "loan"],
           amount: Annotated[int, Query(ge=100, le=9_999_999_999)], percent: Annotated[float, Query(ge=0, le=100)] = 0,
           months: Annotated[int, Query(ge=1, le=360)] = 12) -> dict:
    ledger = ledger_of(request, owned(request, user, store_id))
    if not ledger.payloads:
        raise Problem(409, "no_orders", "Connect your shop first. This needs its orders.")
    return ledger.afford(kind, amount, percent=percent, months=months)


@router.put("/stores/{store_id}/accounting/settings")
def save_settings(store_id: StoreId, body: SettingsInput, request: Request, user: User) -> Settings:
    store = owned(request, user, store_id)
    typed = body.model_dump(exclude_none=True)
    if typed.get("tax_form") == "none":
        typed["tax_form"] = None
    if "cash" in typed:
        typed["cash_on"] = advice.today().isoformat()
    saved = Settings.model_validate({**db(request).accounting(store_id), **typed})
    db(request).save_accounting(store_id, saved.model_dump(mode="json", exclude_defaults=True))
    db(request).record("accounting.saved", user_id=user["id"], organization_id=store["organization_id"],
                       store_id=store_id)
    return saved


@router.get("/stores/{store_id}/accounting.csv")
def month_csv(store_id: StoreId, request: Request, user: User,
              month: Annotated[str, Query(pattern=r"^20\d\d-(0[1-9]|1[0-2])$")],
              language: Literal["en", "pl"] = "pl") -> PlainTextResponse:
    ledger = ledger_of(request, owned(request, user, store_id))
    return PlainTextResponse(ledger.month_csv(date.fromisoformat(month + "-01"), language), media_type="text/csv")


# --- bills ----------------------------------------------------------------------------------------------------------

@router.get("/stores/{store_id}/bills")
def bills(store_id: StoreId, request: Request, user: User) -> dict:
    return ledger_of(request, owned(request, user, store_id)).bills_page()


@router.post("/stores/{store_id}/bills", status_code=201)
def add_bill(store_id: StoreId, body: BillInput, request: Request, user: User) -> dict:
    store = owned(request, user, store_id)
    if db(request).count_bills(store_id) >= 10 * MAX_EXPENSES:
        raise Problem(409, "too_many_bills", "A store can have 2,000 bills. Delete an old one first.")
    name = " ".join(body.name.split())
    bill_id = db(request).add_bill(store_id, {**body.model_dump(exclude={"paid"}), "name": name,
                                             "paid_on": advice.today() if body.paid else None})
    db(request).record("bill.saved", user_id=user["id"], organization_id=store["organization_id"], store_id=store_id,
                       details={"category": body.category})
    return {"id": bill_id}


@router.post("/stores/{store_id}/bills/{item_id}/paid")
def pay_bill(store_id: StoreId, item_id: ItemId, body: PaidInput, request: Request, user: User) -> dict:
    """Only a mark in the panel: no money moves."""
    owned(request, user, store_id)
    if not db(request).mark_bill(store_id, item_id, advice.today() if body.paid else None):
        raise Problem(404, "not_found", "Not found.")
    return {"status": "paid" if body.paid else "open"}


@router.delete("/stores/{store_id}/bills/{item_id}")
def delete_bill(store_id: StoreId, item_id: ItemId, request: Request, user: User) -> dict:
    owned(request, user, store_id)
    if not db(request).delete_expense(store_id, item_id):
        raise Problem(404, "not_found", "Not found.")
    return {"status": "deleted"}

