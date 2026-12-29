"""Operator commands: migrate, create organizations, stores and people, seed the demo, mint service tokens."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import sys
from collections.abc import Callable
from datetime import UTC, date, datetime, time
from typing import Any

import psycopg

from . import automation, messages, plans
from .ai import Assistant, Unavailable, test_call
from .config import Settings
from .db import ROLES, Platform, migrate
from .passwords import WeakPassword, check_strength, generate_password
from .readiness import sample_report, valid_domain
from .upstream import CommerceFlow, KnowledgeCore, UpstreamError

DEMO_STORES = (
    # name, currency, KnowledgeCore tenant, CommerceFlow instance
    ("Oakline Home", "PLN", "oakline", "default"),
    ("Bergwerk Outdoor", "EUR", "bergwerk", None),
    ("Lale Bebek", "TRY", "lale", None),
)
DEMO_PEOPLE = (
    ("owner@demo.example", "Demo Owner", "owner"),
    ("operator@demo.example", "Demo Operator", "operator"),
    ("support@demo.example", "Demo Support", "support_agent"),
)


def _platform(settings: Settings) -> Platform:
    return Platform(settings.require_database(), max_size=2)


def cmd_migrate(settings: Settings, _: argparse.Namespace) -> int:
    with psycopg.connect(settings.require_database(), autocommit=True) as conn:
        applied = migrate(conn)
    print("applied: " + (", ".join(applied) if applied else "nothing (up to date)"))
    return 0


def _password(args: argparse.Namespace) -> str:
    if args.password_env:
        value = os.environ.get(args.password_env, "")
    elif sys.stdin.isatty():
        value = getpass.getpass("Password (12+ characters): ")
    else:
        value = sys.stdin.readline().rstrip("\n")
    check_strength(value)
    return value


def cmd_create_org(settings: Settings, args: argparse.Namespace) -> int:
    platform = _platform(settings)
    try:
        print(json.dumps({"organization_id": platform.create_organization(args.name)}))
    finally:
        platform.close()
    return 0


def cmd_create_store(settings: Settings, args: argparse.Namespace) -> int:
    domain = None
    if args.domain:
        domain = valid_domain(args.domain)
        if domain is None:
            print("invalid domain: use the host only, for example shop.example.com", file=sys.stderr)
            return 2
    platform = _platform(settings)
    try:
        store_id = platform.create_store(args.organization, args.name, args.currency.upper(),
                                         knowledge_tenant=args.knowledge_tenant,
                                         commerceflow_instance=args.commerceflow_instance, domain=domain)
        print(json.dumps({"store_id": store_id}))
    finally:
        platform.close()
    return 0


def cmd_create_user(settings: Settings, args: argparse.Namespace) -> int:
    try:
        password = _password(args)
    except WeakPassword as exc:
        print(f"password refused: {exc}", file=sys.stderr)
        return 2
    platform = _platform(settings)
    try:
        user_id = platform.create_user(args.email, args.name, password)
        platform.add_membership(user_id, args.organization, args.role)
        print(json.dumps({"user_id": user_id}))
    finally:
        platform.close()
    return 0


def _ask(label: str, check: Callable[[str], str | None]) -> str:
    """Asks until `check` returns None. Its answer is the reason to ask again."""
    while True:
        value = input(label + ": ").strip()
        problem = check(value)
        if problem is None:
            return value
        print("  " + problem)
        if not sys.stdin.isatty():
            raise EOFError


def _ask_email(label: str) -> str:
    return _ask(label, lambda value: None if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value)
                else "Write a full e-mail address.").lower()


def _ask_password() -> tuple[str, bool]:
    """The password, and whether it was made here. It is typed hidden, twice."""
    while True:
        secret = getpass.getpass if sys.stdin.isatty() else input
        first = secret("Password, 12 or more characters (press Enter to make one): ")
        if not first:
            return generate_password(), True
        try:
            check_strength(first)
        except WeakPassword as exc:
            print(f"  Not accepted: {exc}.")
        else:
            if secret("The same password again: ") == first:
                return first, False
            print("  The two passwords are different.")
        if not sys.stdin.isatty():
            raise EOFError


def cmd_new_store(settings: Settings, _: argparse.Namespace) -> int:
    """Asks for everything one real shop needs, then creates it in one step."""
    platform = _platform(settings)
    try:
        print("New WooCommerce shop (prices in PLN). Nothing is created before the last answer.\n")
        name = _ask("Shop name", lambda value: "Write 1 to 200 characters." if not 0 < len(value) <= 200 else
                    "A shop with this name exists. Choose another name." if platform.store_named(value) else None)
        address = _ask("Shop address, for example sklep.pl (press Enter to skip)",
                       lambda value: None if not value or valid_domain(_host(value)) else "Write only the domain.")
        email = _ask_email("Owner's e-mail")
        known = platform.user_by_email(email)
        person, password, made = "", None, False
        if known:
            print(f"  {known['name']} already has an account. The password stays the same.\n"
                  "  Did this customer not open it with you? Then stop here (Ctrl+C) and ask for another e-mail.")
        else:
            person = _ask("Owner's name",
                          lambda value: None if 0 < len(value) <= 200 else "Write 1 to 200 characters.")
            password, made = _ask_password()
        domain = valid_domain(_host(address)) if address else None
        org, store = platform.create_shop(name, currency="PLN", domain=domain, email=email, person=person,
                                          password=password)
        platform.record("store.created", organization_id=org, store_id=store, details={"name": name})
    except (EOFError, KeyboardInterrupt):
        print("\nStopped. Nothing was created.", file=sys.stderr)
        return 1
    finally:
        platform.close()
    print(f"\nCreated: {name} (store number {store})\n")
    print(f"1. Sign in as {email}")
    if made:
        print(f"   Password: {password}\n   Write it down now. It is not shown again.")
    print('2. Open "Settings", then "Shop connection", and choose "Create store key".')
    print("3. Install the AgentReady plugin in the shop and paste the three lines into wp-config.php.")
    print(f"\nOptional: put the shop's policies (PDF or text) into stores/{store}/public and run"
          f" make store-docs STORE={store}")
    return 0


def _host(address: str) -> str:
    return re.sub(r"^https?://", "", address.lower()).split("/")[0]


def cmd_set_password(settings: Settings, _: argparse.Namespace) -> int:
    platform = _platform(settings)
    try:
        email = _ask_email("E-mail")
        if platform.user_by_email(email) is None:
            print("Nobody signs in with this e-mail.", file=sys.stderr)
            return 1
        password, made = _ask_password()
        platform.set_password(email, password)
    except (EOFError, KeyboardInterrupt):
        print("\nStopped. The password stays the same.", file=sys.stderr)
        return 1
    finally:
        platform.close()
    print("\nThe password is changed. This person has to sign in again." + (f"\nPassword: {password}" if made else ""))
    return 0


def cmd_reset_link(settings: Settings, _: argparse.Namespace) -> int:
    """For an owner who is locked out and gets no e-mail: a link to a new password, good once for a day."""
    platform = _platform(settings)
    try:
        user = platform.user_by_email(_ask_email("E-mail"))
        if user is None:
            print("Nobody signs in with this e-mail.", file=sys.stderr)
            return 1
        token = platform.create_link("reset", user["id"], hours=24)
    except (EOFError, KeyboardInterrupt):
        print("\nStopped.", file=sys.stderr)
        return 1
    finally:
        platform.close()
    base = settings.mailer.public_url or "http://localhost:3000"
    print(f"\nSend this link only to {user['name']}. It works once, for 24 hours:\n{base}/link#{token}")
    return 0


def cmd_plan(settings: Settings, _: argparse.Namespace) -> int:
    """For a customer who pays by bank transfer: which plan, and until when."""
    platform = _platform(settings)
    try:
        found = {str(org["id"]): org for org in platform.organizations()}
        for number, org in found.items():
            until = f", until {org['plan_until']:%d.%m.%Y}" if org["plan"] else ""
            print(f"  {number}  {org['name']}: {org['plan'] or 'no plan, no limits'}{until}")
        number = _ask("\nNumber of the customer",
                      lambda value: None if value in found else "Write a number from the list.")
        if found[number]["stripe_status"] in ("active", "trialing", "past_due"):
            print("  This customer pays by card. Stripe sets the plan again at the next payment.")
        plan = _ask(f"Plan ({', '.join(plans.PLANS)}, or none for no limits)",
                    lambda value: None if value in (*plans.PLANS, "none") else "Write one of the words above.")
        paid = None
        if plan != "none":
            day = _ask("Paid until, for example 2027-01-31", _day_problem)
            paid = datetime.combine(date.fromisoformat(day), time(23, 59, 59), UTC)
        platform.set_plan(int(number), None if plan == "none" else plan, paid)
        platform.record("plan.set_by_hand", organization_id=int(number), details={"plan": plan})
    except (EOFError, KeyboardInterrupt):
        print("\nStopped. Nothing was changed.", file=sys.stderr)
        return 1
    finally:
        platform.close()
    print("\nSaved.")
    return 0


def _customer(platform: Platform) -> dict[str, Any]:
    found = {str(org["id"]): org for org in platform.organizations()}
    for number, org in found.items():
        print(f"  {number}  {org['name']}")
    return found[_ask("\nNumber of the customer",
                      lambda value: None if value in found else "Write a number from the list.")]


def cmd_export_customer(settings: Settings, args: argparse.Namespace) -> int:
    """All data of one customer as JSON on stdout, so that it can go into a file."""
    platform = _platform(settings)
    try:
        data = platform.export_organization(args.customer) if args.customer else None
        if data is None:
            for org in platform.organizations():
                print(f"  {org['id']}  {org['name']}", file=sys.stderr)
            print("Write the number of the customer, for example: make export-customer ID=4", file=sys.stderr)
            return 2
        json.dump(data, sys.stdout, indent=2, ensure_ascii=False, default=str)
        print()
        platform.record("customer.exported", organization_id=args.customer)
    finally:
        platform.close()
    return 0


def cmd_delete_customer(settings: Settings, _: argparse.Namespace) -> int:
    platform = _platform(settings)
    try:
        org = _customer(platform)
        if org["stripe_status"] in ("active", "trialing", "past_due"):
            print("This customer still pays by card. Cancel the subscription in Stripe first.", file=sys.stderr)
            return 1
        print(f"\nThis deletes {org['name']} with its shops, orders, costs and people. It cannot be undone.")
        _ask("Write the name of the customer to delete it",
             lambda value: None if value == org["name"] else "This is not the same name.")
        stores = platform.delete_organization(org["id"])
        for store in stores:
            automation.forget(store)
        platform.record("customer.deleted", organization_id=org["id"], details={"stores": len(stores)})
    except (EOFError, KeyboardInterrupt):
        print("\nStopped. Nothing was deleted.", file=sys.stderr)
        return 1
    finally:
        platform.close()
    print("\nDeleted. Older backups still hold the data until they are removed (make backup-list).")
    return 0


def _day_problem(value: str) -> str | None:
    try:
        return None if date.fromisoformat(value) >= datetime.now(UTC).date() else "This day is over."
    except ValueError:
        return "Write the day like 2027-01-31."


def cmd_shop_key(settings: Settings, _: argparse.Namespace) -> int:
    """A new key for the store that `make wordpress` fills: the PLN store with order reviews."""
    platform = _platform(settings)
    try:
        found = platform.review_store()
        if found is None:
            print("There is no PLN store with order reviews. Run make demo first.", file=sys.stderr)
            return 1
        key = platform.create_connector_key(found["id"], found["owner"])
        platform.record("connector.key_created", user_id=found["owner"], store_id=found["id"],
                        organization_id=found["organization_id"])
    finally:
        platform.close()
    print(json.dumps({"store": found["id"], "name": found["name"], "key": key}))
    return 0


def cmd_example_messages(settings: Settings, _: argparse.Namespace) -> int:
    """Customer messages to answer in the example shop. Nothing is added while some of them still wait."""
    platform = _platform(settings)
    try:
        store = platform.review_store()
    finally:
        platform.close()
    if store is None or store["instance"] not in settings.commerceflow:
        print("There is no store with order reviews. Run make demo first.", file=sys.stderr)
        return 1
    api = CommerceFlow(settings.commerceflow[store["instance"]])
    try:
        waiting = api.request("GET", "/api/tickets", params={"answered": "false", "limit": 100})["items"]
        if {row["subject"] for row in waiting} & {subject for subject, *_ in messages.EXAMPLES}:
            print("The example messages are there already.")
        else:
            print(f"{messages.add_examples(api)} example messages wait for an answer.")
    except UpstreamError as exc:
        print(exc.message, file=sys.stderr)
        return 1
    finally:
        api.close()
    return 0


def cmd_mail_test(settings: Settings, _: argparse.Namespace) -> int:
    if not settings.mailer.on:
        print("Set SMTP_HOST, MAIL_FROM and CONSOLE_PUBLIC_URL in .env first.", file=sys.stderr)
        return 2
    try:
        to = _ask_email("Send a test e-mail to")
    except (EOFError, KeyboardInterrupt):
        return 1
    sent = settings.mailer.send("known", to, "test")
    print("Sent. Look also in the spam folder." if sent else "The mail server refused it. Check the SMTP settings.")
    return 0 if sent else 1


def cmd_ai_test(settings: Settings, _: argparse.Namespace) -> int:
    platform = _platform(settings)
    try:
        assistant = Assistant.from_env(platform, os.environ)
        store_id = platform.first_store()
        if assistant.provider is None and (store_id is None or not assistant.on(store_id)):
            print("AI is off. Turn it on in the console (Settings, AI) or with: make ai-key")
            return 0
        if store_id is None:
            print("Add a store first: make new-store", file=sys.stderr)
            return 1
        test_call(assistant, store_id)
        status = assistant.status(store_id)
        print(f"AI works: {status['provider']} / {status['model']}")
        return 0
    except Unavailable as exc:
        print(exc.message, file=sys.stderr)
        return 1
    finally:
        platform.close()


def seed_demo(platform: Platform) -> dict[str, Any]:
    """One agency with three synthetic stores and three people. Runs once; a second call changes nothing."""
    with platform.pool.connection() as conn:
        if conn.execute("SELECT 1 FROM organizations LIMIT 1").fetchone():
            return {"seeded": False}
    org = platform.create_organization("Demo Agency")
    stores = {}
    for name, currency, tenant, instance in DEMO_STORES:
        stores[name] = platform.create_store(org, name, currency, knowledge_tenant=tenant,
                                             commerceflow_instance=instance)
    host, checks, html = sample_report()
    platform.add_report(stores["Oakline Home"], host, checks, html, user_id=None, sample=True)
    people = []
    for email, name, role in DEMO_PEOPLE:
        password = generate_password()
        platform.add_membership(platform.create_user(email, name, password), org, role)
        people.append({"email": email, "role": role, "password": password})
    platform.record("demo.seeded", organization_id=org, details={"stores": list(stores)})
    return {"seeded": True, "organization": "Demo Agency", "stores": list(stores), "people": people}


def cmd_seed_demo(settings: Settings, args: argparse.Namespace) -> int:
    platform = _platform(settings)
    try:
        result = seed_demo(platform)
    finally:
        platform.close()
    if not result["seeded"]:
        print("demo already seeded: nothing changed")
        return 0
    if args.credentials_file:
        # Written once with owner-only permissions, so `make demo` can show the sign-in details.
        fd = os.open(args.credentials_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(result["people"], out, indent=2)
        print(f"demo seeded; sign-in details written to {args.credentials_file}")
    else:
        print(json.dumps(result, indent=2))
    return 0


def cmd_mint_token(settings: Settings, args: argparse.Namespace) -> int:
    """A KnowledgeCore token for a trusted service, for example CommerceFlow's worker. Customer clearance only."""
    if not settings.knowledgecore_jwt_secret:
        print("KC_JWT_SECRET is not set", file=sys.stderr)
        return 2
    client = KnowledgeCore(settings.knowledgecore_url or "http://unused", settings.knowledgecore_jwt_secret)
    try:
        print(client.token(args.subject, args.tenant, "customer", lifetime_s=args.days * 86400))
    finally:
        client.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agentready-gateway")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="apply the platform database migrations")
    org = sub.add_parser("create-org", help="create an organization")
    org.add_argument("name")
    store = sub.add_parser("create-store", help="create a store in an organization")
    store.add_argument("--organization", type=int, required=True)
    store.add_argument("--name", required=True)
    store.add_argument("--currency", required=True)
    store.add_argument("--domain")
    store.add_argument("--knowledge-tenant")
    store.add_argument("--commerceflow-instance")
    user = sub.add_parser("create-user", help="create a person; the password is read from stdin or a prompt")
    user.add_argument("--organization", type=int, required=True)
    user.add_argument("--email", required=True)
    user.add_argument("--name", required=True)
    user.add_argument("--role", choices=ROLES, required=True)
    user.add_argument("--password-env", help="read the password from this environment variable")
    sub.add_parser("new-store", help="asks for a real shop's details and creates the shop with its owner")
    sub.add_parser("set-password", help="asks for an e-mail and a new password, and ends open sessions")
    sub.add_parser("reset-link", help="asks for an e-mail and prints a one-time link to a new password")
    sub.add_parser("plan", help="shows the customers and sets a plan that was paid by bank transfer")
    export = sub.add_parser("export-customer", help="writes everything about one customer as JSON")
    export.add_argument("customer", type=int, nargs="?", help="the number of the customer; without it, the list")
    sub.add_parser("delete-customer", help="deletes one customer with all shops, after asking for the name")
    sub.add_parser("shop-key", help="a new key for the example shop of `make wordpress`, as JSON")
    sub.add_parser("example-messages", help="customer messages to answer in the example shop")
    sub.add_parser("mail-test", help="sends one e-mail with the SMTP settings from the environment")
    sub.add_parser("ai-test", help="one small call to the AI provider set in the environment")
    seed = sub.add_parser("seed-demo", help="one synthetic agency with three stores and three people")
    seed.add_argument("--credentials-file", help="write the generated passwords here (mode 600) instead of stdout")
    token = sub.add_parser("mint-token", help="a customer-clearance KnowledgeCore token for a trusted service")
    token.add_argument("--tenant", required=True)
    token.add_argument("--subject", default="service:commerceflow-worker")
    token.add_argument("--days", type=int, default=30, choices=range(1, 366), metavar="1-365")
    args = parser.parse_args(argv)
    settings = Settings.from_env()
    handlers = {"migrate": cmd_migrate, "create-org": cmd_create_org, "create-store": cmd_create_store,
                "create-user": cmd_create_user, "seed-demo": cmd_seed_demo, "mint-token": cmd_mint_token,
                "new-store": cmd_new_store, "set-password": cmd_set_password,
                "ai-test": cmd_ai_test, "reset-link": cmd_reset_link, "plan": cmd_plan, "mail-test": cmd_mail_test,
                "shop-key": cmd_shop_key, "example-messages": cmd_example_messages,
                "export-customer": cmd_export_customer, "delete-customer": cmd_delete_customer}
    return handlers[args.command](settings, args)


if __name__ == "__main__":
    sys.exit(main())
