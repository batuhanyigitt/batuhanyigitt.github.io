"""One-time links: accept an invitation, choose a new password, open an account. All of it before sign-in."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Request
from psycopg.errors import CheckViolation
from pydantic import Field

from .common import Problem, client_place, db
from .contribution import Snapshot
from .mail import Language, Mailer
from .passwords import WeakPassword, check_strength

router = APIRouter()
EMAIL = r"^\s*[^@\s]+@[^@\s]+\.[^@\s]+\s*$"


class LinkInput(Snapshot):
    token: str = Field(min_length=20, max_length=200)


class ChosenPassword(LinkInput):
    password: str = Field(min_length=1, max_length=256)


class ForgotInput(Snapshot):
    email: str = Field(min_length=6, max_length=254, pattern=EMAIL)
    language: Language = "en"


class SignUpInput(ForgotInput):
    name: str = Field(min_length=1, max_length=200, pattern=r"\S")
    shop: str = Field(min_length=1, max_length=200, pattern=r"\S")


def mailer(request: Request) -> Mailer:
    found: Mailer = request.app.state.mailer
    return found


def signup_open(request: Request) -> bool:
    """New accounts prove their e-mail address, so there is no sign-up without a mail server."""
    return bool(request.app.state.signup) and mailer(request).on


def _slot(request: Request, email: str) -> None:
    """Few e-mails to one address and few requests from one place, whoever asks."""
    place = client_place(request)
    if not request.app.state.mail_by_place.acquire(place) or not request.app.state.mail_by_address.acquire(email):
        raise Problem(429, "too_many_mails", "Too many requests. Try again in an hour.")


@router.get("/auth/options")
def options(request: Request) -> dict[str, bool]:
    return {"mail": mailer(request).on, "signup": signup_open(request)}


@router.post("/auth/forgot", status_code=202)
def forgot(body: ForgotInput, request: Request, later: BackgroundTasks) -> dict[str, str]:
    """The answer is the same whether or not the account exists, and it does not wait for the mail server."""
    if not mailer(request).on:
        raise Problem(409, "no_mail", "This AgentReady cannot send e-mails yet. Ask an owner of your team for a link.")
    email = body.email.strip().lower()
    _slot(request, email)
    user = db(request).user_by_email(email)
    if user is not None and user["disabled_at"] is None:
        token = db(request).create_link("reset", user["id"], hours=1)
        db(request).record("account.reset_requested", user_id=user["id"])
        later.add_task(mailer(request).send, "reset", email, user["name"], language=body.language, token=token)
    return {"status": "sent"}


@router.post("/auth/signup", status_code=202)
def signup(body: SignUpInput, request: Request, later: BackgroundTasks) -> dict[str, str]:
    """Nothing is created before the person opens the link from the e-mail."""
    if not signup_open(request):
        raise Problem(409, "signup_closed", "New accounts are not open here.")
    email, name = body.email.strip().lower(), " ".join(body.name.split())
    _slot(request, email)
    known = db(request).user_by_email(email)
    if known is not None:
        later.add_task(mailer(request).send, "known", email, known["name"], language=body.language)
    else:
        token = db(request).create_link("signup", None, hours=24, details={
            "email": email, "name": name, "shop": " ".join(body.shop.split())})
        later.add_task(mailer(request).send, "signup", email, name, language=body.language, token=token)
    return {"status": "sent"}


def _gone() -> Problem:
    return Problem(410, "link_gone", "This link does not work any more. Ask for a new one.")


@router.post("/auth/link")
def look(body: LinkInput, request: Request) -> dict[str, Any]:
    """What the link is for. Looking does not use it up."""
    link = db(request).link(body.token)
    if link is None:
        raise _gone()
    return {key: link[key] for key in ("kind", "email", "name", "organization")}


@router.post("/auth/link/password")
def choose(body: ChosenPassword, request: Request) -> dict[str, str]:
    """Uses the link up, sets the password and ends every open session of this person."""
    try:
        check_strength(body.password)
    except WeakPassword:
        raise Problem(422, "weak_password", "Use 12 to 256 characters, with at least 5 different ones.") from None
    try:
        done = db(request).use_link(body.token, body.password)
    except CheckViolation:
        raise Problem(422, "invalid_email", "Check the e-mail address.") from None
    if done is None:
        raise _gone()
    db(request).record("account.created" if done["kind"] == "signup" else "account.password_chosen",
                       user_id=done["user_id"], organization_id=done["organization_id"], details={"by": done["kind"]})
    return {"email": done["email"]}
