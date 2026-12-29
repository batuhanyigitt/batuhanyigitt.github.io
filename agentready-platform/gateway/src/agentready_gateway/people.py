"""People of an organization, managed by its owners, and everyone's own password."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path, Request
from psycopg.errors import CheckViolation, UniqueViolation
from pydantic import Field

from . import plans
from .common import MAX_ID, Problem, User, db, session_token
from .contribution import Snapshot
from .mail import Language, Mailer
from .passwords import WeakPassword, check_strength, generate_password, verify_password

router = APIRouter()
OrgId = Annotated[int, Path(gt=0, le=MAX_ID)]
PersonId = Annotated[int, Path(gt=0, le=MAX_ID)]
Role = Literal["owner", "operator", "support_agent"]
MAX_PEOPLE = 50


class NewPerson(Snapshot):
    name: str = Field(min_length=1, max_length=200, pattern=r"\S")
    email: str = Field(min_length=6, max_length=254, pattern=r"^\s*[^@\s]+@[^@\s]+\.[^@\s]+\s*$")
    role: Role
    language: Language = "en"


class RoleInput(Snapshot):
    role: Role


class PasswordInput(Snapshot):
    current: str = Field(min_length=1, max_length=256)
    new: str = Field(min_length=1, max_length=256)


def _link(request: Request, kind: Literal["invite", "reset"], person_id: int, organization: str,
          language: Language) -> dict[str, Any]:
    """A link to choose a password. The owner sees it once, and it goes out by e-mail when a mail server is set."""
    token = db(request).create_link(kind, person_id, hours=7 * 24 if kind == "invite" else 24,
                                    details={"organization": organization})
    person = db(request).link(token)
    assert person is not None
    mail: Mailer = request.app.state.mailer
    mailed = kind == "invite" and mail.send("invite", person["email"], person["name"], language=language, token=token,
                                            organization=organization)
    return {"token": token, "mailed": mailed}


def _owned(request: Request, user: dict[str, Any], org_id: int) -> None:
    org = next((org for org in db(request).memberships(user["id"]) if org["id"] == org_id), None)
    if org is None:
        raise Problem(404, "not_found", "Not found.")
    if org["role"] != "owner":
        raise Problem(403, "forbidden", "Only an owner can manage people.")


def _colleague(request: Request, user: dict[str, Any], org_id: int, person_id: int) -> dict[str, Any]:
    """Someone else in the organization. An owner can never lock themselves out here."""
    _owned(request, user, org_id)
    person = next((row for row in db(request).people(org_id) if row["id"] == person_id), None)
    if person is None:
        raise Problem(404, "not_found", "Not found.")
    if person_id == user["id"]:
        raise Problem(409, "own_account", "You cannot change your own access. Ask another owner.")
    return person


@router.get("/organizations/{org_id}/people")
def people(org_id: OrgId, request: Request, user: User) -> dict:
    _owned(request, user, org_id)
    return {"people": db(request).people(org_id)}


@router.post("/organizations/{org_id}/people", status_code=201)
def add_person(org_id: OrgId, body: NewPerson, request: Request, user: User) -> dict:
    _owned(request, user, org_id)
    platform = db(request)
    email = body.email.strip().lower()
    team = platform.people(org_id)
    if any(row["email"] == email for row in team):
        raise Problem(409, "already_here", "This person is already in the team.")
    if len(team) >= MAX_PEOPLE:
        raise Problem(409, "too_many_people", "A team can have 50 people.")
    org = platform.organization(org_id) or {}
    limit = plans.people_limit(org)
    if limit and len(team) >= limit:
        raise Problem(409, "plan_people", "Your plan has no room for another person. Choose a bigger plan.")
    plans.require_active(org)
    known, link = platform.user_by_email(email), True
    if known is None:
        try:  # nobody knows this password: the person chooses one with the link
            person_id = platform.create_user(email, " ".join(body.name.split()), generate_password())
        except (UniqueViolation, CheckViolation):
            raise Problem(422, "invalid_email", "Check the e-mail address.") from None
    elif platform.only_owned_by(known["id"], user["id"]):
        person_id = known["id"]
        # An account without a team gets a new password: whoever made it may still know the old one. A person who
        # already works in another team of this owner keeps the password.
        link = not platform.belongs_elsewhere(known["id"], org_id)
        if link:
            platform.set_password(email, generate_password())
    else:
        # Otherwise a stranger could open the account first, wait until this team adds it, and sign in here.
        raise Problem(409, "other_company", "This e-mail already belongs to another company here. Use another address.")
    platform.add_membership(person_id, org_id, body.role)
    platform.record("people.added", user_id=user["id"], organization_id=org_id,
                    details={"person": person_id, "role": body.role})
    return {"id": person_id, **(_link(request, "invite", person_id, org["name"], body.language) if link else
                                {"token": None, "mailed": False})}


@router.patch("/organizations/{org_id}/people/{person_id}")
def change_role(org_id: OrgId, person_id: PersonId, body: RoleInput, request: Request, user: User) -> dict:
    _colleague(request, user, org_id, person_id)
    db(request).add_membership(person_id, org_id, body.role)
    db(request).record("people.role_changed", user_id=user["id"], organization_id=org_id,
                       details={"person": person_id, "role": body.role})
    return {"role": body.role}


@router.delete("/organizations/{org_id}/people/{person_id}")
def remove_person(org_id: OrgId, person_id: PersonId, request: Request, user: User) -> dict:
    _colleague(request, user, org_id, person_id)
    db(request).remove_membership(person_id, org_id)
    db(request).record("people.removed", user_id=user["id"], organization_id=org_id, details={"person": person_id})
    return {"status": "removed"}


@router.post("/organizations/{org_id}/people/{person_id}/password")
def new_password(org_id: OrgId, person_id: PersonId, request: Request, user: User) -> dict:
    """A link to a new password. The old password works until the person uses the link."""
    _colleague(request, user, org_id, person_id)
    # Otherwise the owner of one organization could sign in to another one as this person.
    if db(request).belongs_elsewhere(person_id, org_id):
        raise Problem(409, "shared_account", "This person also works in another organization, so only they can change "
                                             "the password.")
    db(request).record("people.password_reset", user_id=user["id"], organization_id=org_id,
                       details={"person": person_id})
    return _link(request, "reset", person_id, (db(request).organization(org_id) or {})["name"], "en")


@router.post("/account/password")
def change_password(body: PasswordInput, request: Request, user: User,
                    token: Annotated[str, Depends(session_token)]) -> dict:
    limit, key = request.app.state.password_limit, str(user["id"])
    if limit.blocked(key):
        raise Problem(429, "too_many_attempts", "Too many wrong passwords. Try again in 15 minutes.")
    account = db(request).user_by_email(user["email"])
    if account is None or not verify_password(body.current, account["password_hash"]):
        limit.fail(key)
        raise Problem(422, "wrong_password", "The current password is not correct.")
    try:
        check_strength(body.new)
    except WeakPassword:
        raise Problem(422, "weak_password", "Use 12 to 256 characters, with at least 5 different ones.") from None
    limit.reset(key)
    db(request).change_own_password(user["id"], body.new, token)
    db(request).record("account.password_changed", user_id=user["id"])
    return {"status": "changed"}
