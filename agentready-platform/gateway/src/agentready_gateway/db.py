"""The platform database: organizations, stores, users, sessions, readiness reports and the audit trail."""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, date, datetime, timedelta
from importlib import resources
from typing import Any, Literal

from psycopg import Connection
from psycopg.rows import DictRow, dict_row
from psycopg.sql import SQL, Identifier
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .passwords import hash_password

ROLES = ("owner", "operator", "support_agent")
MIGRATION_LOCK = 7_310_221  # pg_advisory_xact_lock key: one migrator at a time
AI_LOCK = 7_402_026
TRIAL = timedelta(days=14)


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


def migrate(conn: Connection[Any]) -> list[str]:
    """Apply the bundled SQL files in order, each once. Returns the versions applied now."""
    applied_now = []
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK,))
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY,"
            " applied_at timestamptz NOT NULL DEFAULT now())"
        )
        done = {row[0] for row in conn.execute("SELECT version FROM schema_migrations").fetchall()}
        folder = resources.files("agentready_gateway") / "migrations"
        for item in sorted(folder.iterdir(), key=lambda entry: entry.name):
            version = item.name.removesuffix(".sql")
            if not item.name.endswith(".sql") or version in done:
                continue
            conn.execute(item.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (version,))
            applied_now.append(version)
    return applied_now


class Platform:
    def __init__(self, url: str, *, min_size: int = 1, max_size: int = 8) -> None:
        self.pool: ConnectionPool[Connection[DictRow]] = ConnectionPool(
            url, min_size=min_size, max_size=max_size, connection_class=Connection[DictRow],
            kwargs={"row_factory": dict_row, "autocommit": True}, open=True,
        )

    def close(self) -> None:
        self.pool.close()

    def ping(self) -> None:
        with self.pool.connection(timeout=2) as conn:
            conn.execute("SELECT 1")

    # --- setup -----------------------------------------------------------------------------------------------

    def create_organization(self, name: str) -> int:
        with self.pool.connection() as conn:
            row = conn.execute("INSERT INTO organizations (name) VALUES (%s) RETURNING id", (name,)).fetchone()
        assert row is not None
        return int(row["id"])

    def create_store(
        self,
        organization_id: int,
        name: str,
        currency: str,
        *,
        knowledge_tenant: str | None = None,
        commerceflow_instance: str | None = None,
        domain: str | None = None,
        kind: str = "woocommerce",
    ) -> int:
        with self.pool.connection() as conn:
            row = conn.execute(
                "INSERT INTO stores (organization_id, name, currency, knowledge_tenant, commerceflow_instance, domain,"
                " kind) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (organization_id, name, currency, knowledge_tenant, commerceflow_instance, domain, kind),
            ).fetchone()
        assert row is not None
        return int(row["id"])

    def create_user(self, email: str, name: str, password: str) -> int:
        with self.pool.connection() as conn:
            row = conn.execute(
                "INSERT INTO users (email, name, password_hash) VALUES (%s, %s, %s) RETURNING id",
                (email.strip().lower(), name, hash_password(password)),
            ).fetchone()
        assert row is not None
        return int(row["id"])

    def add_membership(self, user_id: int, organization_id: int, role: str) -> None:
        if role not in ROLES:
            raise ValueError(f"role must be one of {', '.join(ROLES)}")
        with self.pool.connection() as conn:
            conn.execute(
                "INSERT INTO memberships (user_id, organization_id, role) VALUES (%s, %s, %s)"
                " ON CONFLICT (user_id, organization_id) DO UPDATE SET role = EXCLUDED.role",
                (user_id, organization_id, role),
            )

    def create_shop(self, name: str, *, currency: str, domain: str | None, email: str, person: str,
                    password: str | None) -> tuple[int, int]:
        """An organization, its store and its owner, all or nothing. A known e-mail keeps its name and password."""
        with self.pool.connection() as conn:
            org = conn.execute("INSERT INTO organizations (name) VALUES (%s) RETURNING id", (name,)).fetchone()
            assert org is not None
            store = conn.execute("INSERT INTO stores (organization_id, name, currency, domain) VALUES (%s, %s, %s, %s)"
                                 " RETURNING id", (org["id"], name, currency, domain)).fetchone()
            user = conn.execute("SELECT id FROM users WHERE email = %s", (email.strip().lower(),)).fetchone()
            if user is None:
                if password is None:
                    raise ValueError("a new person needs a password")
                user = conn.execute("INSERT INTO users (email, name, password_hash) VALUES (%s, %s, %s) RETURNING id",
                                    (email.strip().lower(), person, hash_password(password))).fetchone()
            assert store is not None and user is not None
            conn.execute("INSERT INTO memberships (user_id, organization_id, role) VALUES (%s, %s, 'owner')",
                         (user["id"], org["id"]))
        return int(org["id"]), int(store["id"])

    def first_store(self) -> int | None:
        with self.pool.connection() as conn:
            row = conn.execute("SELECT id FROM stores ORDER BY id LIMIT 1").fetchone()
        return row["id"] if row else None

    def store_named(self, name: str) -> bool:
        with self.pool.connection() as conn:
            return conn.execute("SELECT 1 FROM stores WHERE lower(name) = lower(%s)", (name,)).fetchone() is not None

    def set_password(self, email: str, password: str) -> bool:
        """Also ends every open session of this person."""
        with self.pool.connection() as conn:
            row = conn.execute("UPDATE users SET password_hash = %s WHERE email = %s RETURNING id",
                               (hash_password(password), email.strip().lower())).fetchone()
            if row is None:
                return False
            conn.execute("UPDATE sessions SET revoked_at = now() WHERE user_id = %s AND revoked_at IS NULL",
                         (row["id"],))
            conn.execute("DELETE FROM panel_openers WHERE user_id = %s", (row["id"],))
        return True

    # --- people of an organization ---------------------------------------------------------------------------

    def people(self, organization_id: int) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute(
                "SELECT u.id, u.name, u.email, m.role,"
                " (SELECT max(s.created_at) FROM sessions s WHERE s.user_id = u.id) AS last_sign_in FROM "
                "memberships m JOIN users u ON u.id = m.user_id WHERE m.organization_id = %s"
                " ORDER BY u.name, u.id", (organization_id,)).fetchall()

    def remove_membership(self, user_id: int, organization_id: int) -> None:
        """The person keeps the account, for other organizations. An open session loses this one at once."""
        with self.pool.connection() as conn:
            conn.execute("DELETE FROM memberships WHERE user_id = %s AND organization_id = %s",
                         (user_id, organization_id))

    def belongs_elsewhere(self, user_id: int, organization_id: int) -> bool:
        with self.pool.connection() as conn:
            return conn.execute("SELECT 1 FROM memberships WHERE user_id = %s AND organization_id <> %s LIMIT 1",
                                (user_id, organization_id)).fetchone() is not None

    def only_owned_by(self, user_id: int, owner_id: int) -> bool:
        """True when `owner_id` owns every organization of this person, also when there is none."""
        with self.pool.connection() as conn:
            return conn.execute("SELECT 1 FROM memberships m WHERE m.user_id = %s AND NOT EXISTS (SELECT 1 FROM"
                                " memberships o WHERE o.organization_id = m.organization_id AND o.user_id = %s"
                                " AND o.role = 'owner') LIMIT 1", (user_id, owner_id)).fetchone() is None

    def change_own_password(self, user_id: int, password: str, token: str) -> None:
        """Ends the other sessions of this person and the way in from WordPress, and keeps the session in use."""
        with self.pool.connection() as conn:
            conn.execute("UPDATE users SET password_hash = %s WHERE id = %s", (hash_password(password), user_id))
            conn.execute("UPDATE sessions SET revoked_at = now() WHERE user_id = %s AND revoked_at IS NULL"
                         " AND token_hash <> %s", (user_id, token_hash(token)))
            conn.execute("DELETE FROM panel_openers WHERE user_id = %s", (user_id,))

    # --- sign-in ---------------------------------------------------------------------------------------------

    def user_by_email(self, email: str) -> dict[str, Any] | None:
        with self.pool.connection() as conn:
            return conn.execute(
                "SELECT id, email, name, password_hash, disabled_at FROM users WHERE email = %s",
                (email.strip().lower(),),
            ).fetchone()

    def create_session(self, user_id: int, hours: int) -> tuple[str, datetime]:
        token = secrets.token_urlsafe(32)
        expires = datetime.now(UTC) + timedelta(hours=hours)
        with self.pool.connection() as conn:
            conn.execute(
                "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (%s, %s, %s)",
                (token_hash(token), user_id, expires),
            )
        return token, expires

    def session_user(self, token: str) -> dict[str, Any] | None:
        if not token or len(token) > 200:
            return None
        with self.pool.connection() as conn:
            return conn.execute(
                "SELECT u.id, u.email, u.name FROM sessions s JOIN users u ON u.id = s.user_id"
                " WHERE s.token_hash = %s AND s.revoked_at IS NULL AND s.expires_at > now()"
                " AND u.disabled_at IS NULL",
                (token_hash(token),),
            ).fetchone()

    def revoke_session(self, token: str) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                "UPDATE sessions SET revoked_at = now() WHERE token_hash = %s AND revoked_at IS NULL",
                (token_hash(token),),
            )

    # --- the button in WordPress -----------------------------------------------------------------------------

    def create_panel_link(self, store_id: int, wp_user: int, wp_name: str) -> str:
        """Works once and for one minute. A new link of the same person replaces the earlier one."""
        token = secrets.token_urlsafe(32)
        with self.pool.connection() as conn, conn.transaction():
            conn.execute("DELETE FROM panel_links WHERE expires_at < now() OR (store_id = %s AND wp_user = %s)",
                         (store_id, wp_user))
            conn.execute("INSERT INTO panel_links (token_hash, store_id, wp_user, wp_name, expires_at)"
                         " VALUES (%s, %s, %s, %s, now() + interval '1 minute')",
                         (token_hash(token), store_id, wp_user, wp_name))
        return token

    def panel_link(self, token: str) -> dict[str, Any] | None:
        """The shop of a link, and the person who agreed to be signed in by it, if there is one."""
        with self.pool.connection() as conn:
            return conn.execute(
                "SELECT l.store_id, l.wp_user, l.wp_name, s.name AS store, u.id AS user_id FROM panel_links l"
                " JOIN stores s ON s.id = l.store_id LEFT JOIN panel_openers o"
                " ON o.store_id = l.store_id AND o.wp_user = l.wp_user"
                " LEFT JOIN users u ON u.id = o.user_id AND u.disabled_at IS NULL"
                " WHERE l.token_hash = %s AND l.expires_at > now()", (token_hash(token),)).fetchone()

    def keep_panel_link(self, token: str, *, minutes: int) -> None:
        with self.pool.connection() as conn:
            conn.execute("UPDATE panel_links SET expires_at = greatest(expires_at, now() + make_interval(mins => %s))"
                         " WHERE token_hash = %s AND expires_at < now() + interval '1 minute'",
                         (minutes, token_hash(token)))

    def use_panel_link(self, token: str) -> bool:
        with self.pool.connection() as conn:
            return conn.execute("DELETE FROM panel_links WHERE token_hash = %s AND expires_at > now()",
                                (token_hash(token),)).rowcount == 1

    def add_opener(self, store_id: int, wp_user: int, wp_name: str, user_id: int) -> None:
        with self.pool.connection() as conn:
            conn.execute("INSERT INTO panel_openers (store_id, wp_user, wp_name, user_id) VALUES (%s, %s, %s, %s)"
                         " ON CONFLICT (store_id, wp_user) DO UPDATE SET wp_name = EXCLUDED.wp_name,"
                         " user_id = EXCLUDED.user_id, created_at = now()", (store_id, wp_user, wp_name, user_id))

    def openers(self, store_id: int) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute("SELECT o.wp_user, o.wp_name, o.created_at, u.name, u.email FROM panel_openers o"
                                " JOIN users u ON u.id = o.user_id WHERE o.store_id = %s ORDER BY o.created_at",
                                (store_id,)).fetchall()

    def delete_opener(self, store_id: int, wp_user: int) -> bool:
        with self.pool.connection() as conn:
            return conn.execute("DELETE FROM panel_openers WHERE store_id = %s AND wp_user = %s",
                                (store_id, wp_user)).rowcount == 1

    # --- one-time links and shared limits --------------------------------------------------------------------

    def create_link(self, kind: str, user_id: int | None, *, hours: int, details: dict[str, Any] | None = None) -> str:
        """The link itself is only in the answer. A new link to a person replaces the earlier ones."""
        token = secrets.token_urlsafe(32)
        with self.pool.connection() as conn, conn.transaction():
            conn.execute("DELETE FROM account_links WHERE user_id = %s OR expires_at < now() - interval '1 day'",
                         (user_id,))
            conn.execute("INSERT INTO account_links (token_hash, kind, user_id, details, expires_at) VALUES"
                         " (%s, %s, %s, %s, now() + make_interval(hours => %s))",
                         (token_hash(token), kind, user_id, Jsonb(details or {}), hours))
        return token

    LINK = ("SELECT l.kind, l.user_id, l.details, coalesce(u.email, l.details->>'email') AS email,"
            " coalesce(u.name, l.details->>'name') AS name,"
            " coalesce(l.details->>'organization', l.details->>'shop') AS organization"
            " FROM account_links l LEFT JOIN users u ON u.id = l.user_id"
            " WHERE l.token_hash = %s AND l.used_at IS NULL AND l.expires_at > now() AND u.disabled_at IS NULL")

    def link(self, token: str) -> dict[str, Any] | None:
        with self.pool.connection() as conn:
            return conn.execute(self.LINK, (token_hash(token),)).fetchone()

    def use_link(self, token: str, password: str) -> dict[str, Any] | None:
        """Sets the password, or creates the shop with its owner and starts the trial. All or nothing, and only once."""
        secret = hash_password(password)
        with self.pool.connection() as conn, conn.transaction():
            link = conn.execute(self.LINK + " FOR UPDATE OF l", (token_hash(token),)).fetchone()
            if link is None:
                return None
            conn.execute("UPDATE account_links SET used_at = now(), details = '{}' WHERE token_hash = %s",
                         (token_hash(token),))
            org = None
            if link["kind"] == "signup":
                new = conn.execute("INSERT INTO users (email, name, password_hash) VALUES (%s, %s, %s)"
                                   " ON CONFLICT (email) DO NOTHING RETURNING id",
                                   (link["email"], link["name"], secret)).fetchone()
                if new is None:  # somebody added this person to a team in the meantime
                    return None
                link["user_id"] = new["id"]
                org = conn.execute("INSERT INTO organizations (name, plan, plan_until) VALUES (%s, 'trial', now() + %s)"
                                   " RETURNING id", (link["organization"], TRIAL)).fetchone()
                assert org is not None
                conn.execute("INSERT INTO stores (organization_id, name, currency) VALUES (%s, %s, 'PLN')",
                             (org["id"], link["organization"]))
                conn.execute("INSERT INTO memberships (user_id, organization_id, role) VALUES (%s, %s, 'owner')",
                             (link["user_id"], org["id"]))
            else:
                conn.execute("UPDATE users SET password_hash = %s WHERE id = %s", (secret, link["user_id"]))
                conn.execute("DELETE FROM panel_openers WHERE user_id = %s", (link["user_id"],))
                conn.execute("UPDATE sessions SET revoked_at = now() WHERE user_id = %s AND revoked_at IS NULL",
                             (link["user_id"],))
        return {"kind": link["kind"], "email": link["email"], "user_id": link["user_id"],
                "organization_id": org["id"] if org else None}

    def attempts(self, name: str, key: str, window: float) -> int:
        with self.pool.connection() as conn:
            row = conn.execute("SELECT count(*) AS n FROM attempts WHERE name = %s AND key_hash = %s"
                               " AND at > clock_timestamp() - make_interval(secs => %s)",
                               (name, token_hash(key), window)).fetchone()
        assert row is not None
        return int(row["n"])

    def add_attempt(self, name: str, key: str, window: float, *, limit: int | None = None) -> bool:
        """Counts one attempt, or refuses when `limit` are there already. Two requests cannot share the last place."""
        hashed = token_hash(key)
        with self.pool.connection() as conn, conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s || encode(%s, 'hex'), 0))", (name, hashed))
            conn.execute("DELETE FROM attempts WHERE name = %s AND at < clock_timestamp() - make_interval(secs => %s)",
                         (name, window))
            if limit is not None:
                row = conn.execute("SELECT count(*) AS n FROM attempts WHERE name = %s AND key_hash = %s",
                                   (name, hashed)).fetchone()
                assert row is not None
                if row["n"] >= limit:
                    return False
            conn.execute("INSERT INTO attempts (name, key_hash) VALUES (%s, %s)", (name, hashed))
        return True

    def forget_attempts(self, name: str, key: str) -> None:
        with self.pool.connection() as conn:
            conn.execute("DELETE FROM attempts WHERE name = %s AND key_hash = %s", (name, token_hash(key)))

    # --- plans -----------------------------------------------------------------------------------------------

    def organization(self, organization_id: int) -> dict[str, Any] | None:
        with self.pool.connection() as conn:
            return conn.execute(
                "SELECT id, name, plan, plan_until, stripe_customer, stripe_subscription, stripe_status,"
                " (SELECT count(*) FROM stores s WHERE s.organization_id = o.id AND s.kind = 'woocommerce') AS shops,"
                " (SELECT count(*) FROM memberships m WHERE m.organization_id = o.id) AS people"
                " FROM organizations o WHERE id = %s", (organization_id,)).fetchone()

    def organizations(self) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute("SELECT id, name, plan, plan_until, stripe_status FROM organizations"
                                " ORDER BY id").fetchall()

    # What belongs to a store, in the order of an export. Everything goes with the store when it is deleted.
    KEPT = ("store_orders", "product_costs", "order_costs", "test_products", "store_rules", "store_expenses",
            "store_campaigns", "store_ideas", "store_numbers", "readiness_reports", "ai_usage",
            "panel_openers")

    def export_organization(self, organization_id: int) -> dict[str, Any] | None:
        """Everything the platform keeps about one customer. No password, key or link is in it."""
        with self.pool.connection() as conn, conn.transaction():
            org = conn.execute("SELECT id, name, created_at, plan, plan_until FROM organizations WHERE id = %s",
                               (organization_id,)).fetchone()
            if org is None:
                return None
            stores = conn.execute("SELECT * FROM stores WHERE organization_id = %s ORDER BY id",
                                  (organization_id,)).fetchall()
            for store in stores:
                for table in self.KEPT:
                    query = SQL("SELECT * FROM {} WHERE store_id = %s").format(Identifier(table))
                    store[table] = conn.execute(query, (store["id"],)).fetchall()
            people = conn.execute("SELECT u.email, u.name, m.role, u.created_at FROM memberships m JOIN users u"
                                  " ON u.id = m.user_id WHERE m.organization_id = %s ORDER BY u.id",
                                  (organization_id,)).fetchall()
            events = conn.execute("SELECT at, action, store_id, details FROM audit_events WHERE organization_id = %s"
                                  " ORDER BY id", (organization_id,)).fetchall()
        return {"organization": org, "people": people, "stores": stores, "events": events}

    def delete_organization(self, organization_id: int) -> list[int]:
        """The customer, its stores with everything in them, and people who work nowhere else. Returns the store ids.
        The append-only history keeps its lines: numbers, actions and names of shops, but no person."""
        with self.pool.connection() as conn, conn.transaction():
            people = [row["user_id"] for row in conn.execute(
                "SELECT user_id FROM memberships m WHERE organization_id = %s AND NOT EXISTS (SELECT 1 FROM memberships"
                " o WHERE o.user_id = m.user_id AND o.organization_id <> m.organization_id)",
                (organization_id,)).fetchall()]
            stores = [row["id"] for row in conn.execute("DELETE FROM stores WHERE organization_id = %s RETURNING id",
                                                        (organization_id,)).fetchall()]
            conn.execute("DELETE FROM organizations WHERE id = %s", (organization_id,))
            conn.execute("DELETE FROM users WHERE id = ANY(%s)", (people,))
        return stores

    def set_plan(self, organization_id: int, plan: str | None, until: datetime | None, *, customer: str | None = None,
                 subscription: str | None = None, status: str | None = None) -> None:
        """Without a Stripe customer or subscription the saved ones stay. Without a status the plan is paid by hand."""
        with self.pool.connection() as conn:
            conn.execute("UPDATE organizations SET plan = %s, plan_until = %s, stripe_status = %s,"
                         " stripe_customer = coalesce(%s, stripe_customer),"
                         " stripe_subscription = coalesce(%s, stripe_subscription) WHERE id = %s",
                         (plan, until, status, customer, subscription, organization_id))

    # --- what a person can see -------------------------------------------------------------------------------

    def memberships(self, user_id: int) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            orgs = conn.execute(
                "SELECT o.id, o.name, o.plan, o.plan_until, o.stripe_status, m.role"
                " FROM memberships m JOIN organizations o ON o.id = m.organization_id"
                " WHERE m.user_id = %s ORDER BY o.name, o.id",
                (user_id,),
            ).fetchall()
            stores = conn.execute(
                "SELECT s.* FROM stores s JOIN memberships m ON m.organization_id = s.organization_id"
                " WHERE m.user_id = %s ORDER BY s.id",  # creation order: the first store is the default
                (user_id,),
            ).fetchall()
        for org in orgs:
            org["stores"] = [store for store in stores if store["organization_id"] == org["id"]]
        return orgs

    def store_for_user(self, user_id: int, store_id: int) -> dict[str, Any] | None:
        """The store and the person's role in its organization, or None when they are not a member."""
        with self.pool.connection() as conn:
            return conn.execute(
                "SELECT s.*, m.role, o.plan, o.plan_until, o.stripe_status FROM stores s"
                " JOIN memberships m USING (organization_id)"
                " JOIN organizations o ON o.id = s.organization_id"
                " WHERE s.id = %s AND m.user_id = %s",
                (store_id, user_id),
            ).fetchone()

    def update_store(self, store_id: int, name: str, domain: str | None) -> None:
        """A permission to read the storefront belongs to one address, so a new address needs a new one."""
        with self.pool.connection() as conn:
            conn.execute(
                "UPDATE stores SET name = %(name)s, domain = %(domain)s,"
                " readiness_authorized_by = CASE WHEN domain IS NOT DISTINCT FROM %(domain)s"
                " THEN readiness_authorized_by END,"
                " readiness_authorized_at = CASE WHEN domain IS NOT DISTINCT FROM %(domain)s"
                " THEN readiness_authorized_at END WHERE id = %(id)s",
                {"name": name, "domain": domain, "id": store_id},
            )

    def delete_test_store(self, store_id: int) -> bool:
        with self.pool.connection() as conn:
            return conn.execute("DELETE FROM stores WHERE id = %s AND kind = 'test'", (store_id,)).rowcount == 1

    # --- test shops ------------------------------------------------------------------------------------------

    def test_products(self, store_id: int) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute("SELECT sku, name, price, cost, stock, lowest FROM test_products WHERE store_id = %s"
                                " ORDER BY created_at, sku", (store_id,)).fetchall()

    def save_test_products(self, store_id: int, products: list[dict[str, Any]]) -> None:
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO test_products (store_id, sku, name, price, cost, stock, lowest, created_at)"
                " VALUES (%(store)s, %(sku)s, %(name)s, %(price)s, %(cost)s, %(stock)s, %(lowest)s, clock_timestamp())"
                " ON CONFLICT (store_id, sku) DO UPDATE SET name = EXCLUDED.name, price = EXCLUDED.price,"
                " cost = EXCLUDED.cost, stock = EXCLUDED.stock, lowest = EXCLUDED.lowest",
                [{**product, "store": store_id} for product in products])

    def delete_test_product(self, store_id: int, sku: str) -> bool:
        with self.pool.connection() as conn:
            return conn.execute("DELETE FROM test_products WHERE store_id = %s AND sku = %s",
                                (store_id, sku)).rowcount == 1

    def place_test_order(self, store_id: int, order: dict[str, Any], sold: dict[str, int]) -> str | None:
        """Takes the pieces from the stock and saves the order, or returns the product that is short."""
        with self.pool.connection() as conn, conn.transaction() as transaction:
            for sku, qty in sorted(sold.items()):
                if not conn.execute("UPDATE test_products SET stock = stock - %s WHERE store_id = %s AND sku = %s"
                                    " AND (stock IS NULL OR stock >= %s)", (qty, store_id, sku, qty)).rowcount:
                    transaction.force_rollback = True
                    return sku
            conn.execute("INSERT INTO store_orders (store_id, order_id, occurred_at, payload) VALUES (%s, %s, %s, %s)",
                         (store_id, order["order_id"], order["occurred_at"], Jsonb(order)))
        return None

    def next_test_order(self, store_id: int) -> tuple[int, int]:
        """The next free order number and the number of saved orders."""
        with self.pool.connection() as conn:
            row = conn.execute(
                "SELECT coalesce(max(substring(order_id FROM '^T-([0-9]{1,9})$')::int), 1000) + 1 AS next,"
                " count(*) AS orders FROM store_orders WHERE store_id = %s", (store_id,)).fetchone()
        assert row is not None
        return row["next"], row["orders"]

    def delete_test_orders(self, store_id: int, since: datetime, until: datetime) -> None:
        with self.pool.connection() as conn:
            conn.execute("DELETE FROM store_orders WHERE store_id = %s AND order_id LIKE 'T-%%'"
                         " AND occurred_at >= %s AND occurred_at < %s", (store_id, since, until))

    # --- other costs, goal and campaigns ---------------------------------------------------------------------

    def expenses(self, store_id: int) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute("SELECT id, name, category, amount, monthly, starts, ends, vat FROM store_expenses"
                                " WHERE store_id = %s AND category NOT IN ('goods', 'income')"
                                " ORDER BY starts DESC, id DESC", (store_id,)).fetchall()

    def bills(self, store_id: int) -> list[dict[str, Any]]:
        """The costs above, and what they leave out: stock from suppliers and money that comes in."""
        with self.pool.connection() as conn:
            return conn.execute("SELECT id, name, category, amount, monthly, starts, ends, vat, due, paid_on, incoming"
                                " FROM store_expenses WHERE store_id = %s ORDER BY starts, id", (store_id,)).fetchall()

    def count_bills(self, store_id: int) -> int:
        with self.pool.connection() as conn:
            row = conn.execute("SELECT count(*) AS n FROM store_expenses WHERE store_id = %s", (store_id,)).fetchone()
        return int(row["n"]) if row else 0

    def add_bill(self, store_id: int, bill: dict[str, Any]) -> int:
        with self.pool.connection() as conn:
            row = conn.execute(
                "INSERT INTO store_expenses (store_id, name, category, amount, monthly, starts, vat, due, paid_on,"
                " incoming) VALUES (%(store)s, %(name)s, %(category)s, %(amount)s, false, %(starts)s, %(vat)s, %(due)s,"
                " %(paid_on)s, %(category)s = 'income') RETURNING id", {"store": store_id, **bill}).fetchone()
        assert row is not None
        return int(row["id"])

    def mark_bill(self, store_id: int, bill_id: int, paid_on: date | None) -> bool:
        with self.pool.connection() as conn:
            return conn.execute("UPDATE store_expenses SET paid_on = %s WHERE store_id = %s AND id = %s"
                                " AND due IS NOT NULL", (paid_on, store_id, bill_id)).rowcount == 1

    def accounting(self, store_id: int) -> dict[str, Any]:
        with self.pool.connection() as conn:
            row = conn.execute("SELECT accounting FROM store_numbers WHERE store_id = %s", (store_id,)).fetchone()
        return (row or {}).get("accounting") or {}

    def save_accounting(self, store_id: int, value: dict[str, Any]) -> None:
        """`updated_at` belongs to the uploaded file, so it stays."""
        with self.pool.connection() as conn:
            conn.execute("INSERT INTO store_numbers (store_id, accounting) VALUES (%s, %s) ON CONFLICT (store_id)"
                         " DO UPDATE SET accounting = EXCLUDED.accounting", (store_id, Jsonb(value)))

    def add_expense(self, store_id: int, expense: dict[str, Any]) -> int:
        with self.pool.connection() as conn:
            row = conn.execute(
                "INSERT INTO store_expenses (store_id, name, category, amount, monthly, starts, vat) VALUES"
                " (%(store)s, %(name)s, %(category)s, %(amount)s, %(monthly)s, %(starts)s, %(vat)s) RETURNING id",
                {"store": store_id, "vat": 0, **expense}).fetchone()
        assert row is not None
        return int(row["id"])

    def stop_expense(self, store_id: int, expense_id: int, last: date) -> bool:
        with self.pool.connection() as conn:
            return conn.execute("UPDATE store_expenses SET ends = greatest(starts, %s) WHERE store_id = %s AND id = %s"
                                " AND monthly", (last, store_id, expense_id)).rowcount == 1

    def delete_expense(self, store_id: int, expense_id: int) -> bool:
        with self.pool.connection() as conn:
            return conn.execute("DELETE FROM store_expenses WHERE store_id = %s AND id = %s",
                                (store_id, expense_id)).rowcount == 1

    def save_goal(self, store_id: int, goal: int | None) -> None:
        with self.pool.connection() as conn:
            conn.execute("UPDATE stores SET profit_goal = %s WHERE id = %s", (goal, store_id))

    def campaigns(self, store_id: int) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute("SELECT id, name, kind, value, ad_spend, starts, ends, result FROM store_campaigns"
                                " WHERE store_id = %s ORDER BY starts DESC, id DESC", (store_id,)).fetchall()

    def add_campaign(self, store_id: int, campaign: dict[str, Any]) -> int:
        with self.pool.connection() as conn:
            row = conn.execute(
                "INSERT INTO store_campaigns (store_id, name, kind, value, ad_spend, starts, ends) VALUES"
                " (%(store)s, %(name)s, %(kind)s, %(value)s, %(ad_spend)s, %(starts)s, %(ends)s) RETURNING id",
                {"store": store_id, **campaign}).fetchone()
        assert row is not None
        return int(row["id"])

    def save_campaign_result(self, campaign_id: int, result: dict[str, Any]) -> None:
        with self.pool.connection() as conn:
            conn.execute("UPDATE store_campaigns SET result = %s WHERE id = %s", (Jsonb(result), campaign_id))

    def delete_campaign(self, store_id: int, campaign_id: int) -> bool:
        with self.pool.connection() as conn:
            return conn.execute("DELETE FROM store_campaigns WHERE store_id = %s AND id = %s",
                                (store_id, campaign_id)).rowcount == 1

    def ideas(self, store_id: int) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute("SELECT id, idea, created_at FROM store_ideas WHERE store_id = %s ORDER BY id DESC",
                                (store_id,)).fetchall()

    def add_idea(self, store_id: int, idea: dict[str, Any]) -> int:
        with self.pool.connection() as conn:
            row = conn.execute("INSERT INTO store_ideas (store_id, idea) VALUES (%s, %s) RETURNING id",
                               (store_id, Jsonb(idea))).fetchone()
        assert row is not None
        return int(row["id"])

    def delete_idea(self, store_id: int, idea_id: int) -> bool:
        with self.pool.connection() as conn:
            return conn.execute("DELETE FROM store_ideas WHERE store_id = %s AND id = %s",
                                (store_id, idea_id)).rowcount == 1

    # --- shop rules and AI usage -----------------------------------------------------------------------------

    def rules(self, store_id: int) -> str:
        with self.pool.connection() as conn:
            row = conn.execute("SELECT body FROM store_rules WHERE store_id = %s", (store_id,)).fetchone()
        return row["body"] if row else ""

    def save_rules(self, store_id: int, body: str) -> None:
        with self.pool.connection() as conn:
            conn.execute("INSERT INTO store_rules (store_id, body) VALUES (%s, %s)"
                         " ON CONFLICT (store_id) DO UPDATE SET body = EXCLUDED.body, updated_at = now()",
                         (store_id, body))

    def ai_key(self, store_id: int) -> dict[str, Any] | None:
        """The key of the store's organization, still encrypted."""
        with self.pool.connection() as conn:
            return conn.execute("SELECT a.provider, a.key_encrypted, a.key_end, a.model, a.base_url, a.json_mode"
                                " FROM organization_ai a"
                                " JOIN stores s USING (organization_id) WHERE s.id = %s", (store_id,)).fetchone()

    def save_ai_key(self, organization_id: int, provider: str, encrypted: bytes, end: str, *, model: str,
                    base_url: str, json_mode: str) -> None:
        with self.pool.connection() as conn:
            conn.execute("INSERT INTO organization_ai (organization_id, provider, key_encrypted, key_end, model,"
                         " base_url, json_mode) VALUES (%s, %s, %s, %s, %s, %s, %s)"
                         " ON CONFLICT (organization_id) DO UPDATE SET"
                         " provider = EXCLUDED.provider, key_encrypted = EXCLUDED.key_encrypted,"
                         " key_end = EXCLUDED.key_end, model = EXCLUDED.model, base_url = EXCLUDED.base_url,"
                         " json_mode = EXCLUDED.json_mode, updated_at = now()",
                         (organization_id, provider, encrypted, end, model, base_url, json_mode))

    def delete_ai_key(self, organization_id: int) -> None:
        with self.pool.connection() as conn:
            conn.execute("DELETE FROM organization_ai WHERE organization_id = %s", (organization_id,))

    def has_plan(self, store_id: int) -> bool:
        with self.pool.connection() as conn:
            return conn.execute("SELECT 1 FROM stores s JOIN organizations o ON o.id = s.organization_id"
                                " WHERE s.id = %s AND o.plan IS NOT NULL", (store_id,)).fetchone() is not None

    def ai_calls(self) -> int:
        with self.pool.connection() as conn:
            row = conn.execute("SELECT coalesce(sum(calls), 0) AS calls FROM ai_usage"
                               " WHERE month = date_trunc('month', now(), 'UTC')::date").fetchone()
        assert row is not None
        return int(row["calls"])

    def reserve_ai_call(self, store_id: int, purpose: str, limit: int) -> bool:
        """Counts the call before it is made, so failed calls count too and two requests cannot share the last one."""
        with self.pool.connection() as conn, conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(%s, 0)", (AI_LOCK,))
            return conn.execute(
                "INSERT INTO ai_usage (month, store_id, purpose, calls)"
                " SELECT date_trunc('month', now(), 'UTC')::date, %s, %s, 1 WHERE (SELECT coalesce(sum(calls), 0)"
                " FROM ai_usage WHERE month = date_trunc('month', now(), 'UTC')::date) < %s"
                " ON CONFLICT (month, store_id, purpose) DO UPDATE SET calls = ai_usage.calls + 1",
                (store_id, purpose, limit)).rowcount == 1

    def _count_ai(self, store_id: int, purpose: str, *, failed: int = 0, sent: int = 0, received: int = 0) -> None:
        with self.pool.connection() as conn:
            conn.execute("UPDATE ai_usage SET failed = failed + %s, input_tokens = input_tokens + %s,"
                         " output_tokens = output_tokens + %s WHERE store_id = %s AND purpose = %s"
                         " AND month = date_trunc('month', now(), 'UTC')::date",
                         (failed, sent, received, store_id, purpose))

    def add_ai_tokens(self, store_id: int, purpose: str, sent: int, received: int) -> None:
        self._count_ai(store_id, purpose, sent=sent, received=received)

    def add_ai_failure(self, store_id: int, purpose: str) -> None:
        self._count_ai(store_id, purpose, failed=1)

    def ai_usage(self, store_id: int) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute("SELECT purpose, calls, failed, input_tokens, output_tokens FROM ai_usage"
                                " WHERE store_id = %s AND month = date_trunc('month', now(), 'UTC')::date"
                                " ORDER BY calls DESC, purpose", (store_id,)).fetchall()

    # --- audit -----------------------------------------------------------------------------------------------

    def record(
        self,
        action: str,
        *,
        user_id: int | None = None,
        organization_id: int | None = None,
        store_id: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                "INSERT INTO audit_events (action, user_id, organization_id, store_id, details)"
                " VALUES (%s, %s, %s, %s, %s)",
                (action, user_id, organization_id, store_id, Jsonb(details or {})),
            )

    def events(self, store_id: int, *, before_id: int | None, limit: int) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute(
                "SELECT e.id, e.at, e.action, e.details, u.email AS actor FROM audit_events e"
                " LEFT JOIN users u ON u.id = e.user_id"
                " WHERE e.store_id = %s AND (%s::bigint IS NULL OR e.id < %s) ORDER BY e.id DESC LIMIT %s",
                (store_id, before_id, before_id, limit),
            ).fetchall()

    # --- store connector -------------------------------------------------------------------------------------

    def create_connector_key(self, store_id: int, user_id: int) -> str:
        """A new key replaces the old one at once. It is shown only here."""
        key = secrets.token_urlsafe(36)
        with self.pool.connection() as conn, conn.transaction():
            self._forget_openers(conn, store_id)
            conn.execute(
                "INSERT INTO connector_keys (store_id, key_hash, created_by) VALUES (%s, %s, %s)"
                " ON CONFLICT (store_id) DO UPDATE SET key_hash = EXCLUDED.key_hash,"
                " created_by = EXCLUDED.created_by, created_at = now(), last_used_at = NULL",
                (store_id, token_hash(key), user_id),
            )
        return key

    def review_store(self) -> dict[str, Any] | None:
        """The store whose orders are reviewed, with one of its owners."""
        with self.pool.connection() as conn:
            return conn.execute(
                "SELECT s.id, s.name, s.organization_id, s.commerceflow_instance AS instance, m.user_id AS owner"
                " FROM stores s"
                " JOIN memberships m ON m.organization_id = s.organization_id AND m.role = 'owner'"
                " JOIN users u ON u.id = m.user_id AND u.disabled_at IS NULL"
                " WHERE s.commerceflow_instance IS NOT NULL AND s.currency = 'PLN' ORDER BY s.id, m.user_id LIMIT 1",
            ).fetchone()

    def revoke_connector_key(self, store_id: int) -> None:
        with self.pool.connection() as conn, conn.transaction():
            self._forget_openers(conn, store_id)
            conn.execute("DELETE FROM connector_keys WHERE store_id = %s", (store_id,))

    @staticmethod
    def _forget_openers(conn: Any, store_id: int) -> None:
        """Whoever has the key can ask for links, so a new key or none starts without anybody remembered."""
        conn.execute("DELETE FROM panel_openers WHERE store_id = %s", (store_id,))
        conn.execute("DELETE FROM panel_links WHERE store_id = %s", (store_id,))

    def connector_user(self, store_id: int, key: str) -> int | None:
        """The person who created this store's key, or None. The caller still checks that person's role."""
        if not key or len(key) > 200:
            return None
        with self.pool.connection() as conn:
            row = conn.execute(
                "UPDATE connector_keys k SET last_used_at = now() FROM users u"
                " WHERE k.store_id = %s AND k.key_hash = %s AND u.id = k.created_by AND u.disabled_at IS NULL"
                " RETURNING k.created_by",
                (store_id, token_hash(key)),
            ).fetchone()
        return None if row is None else int(row["created_by"])

    def connector_status(self, store_id: int) -> dict[str, Any]:
        with self.pool.connection() as conn:
            key = conn.execute(
                "SELECT created_at, last_used_at FROM connector_keys WHERE store_id = %s", (store_id,)
            ).fetchone()
            orders = conn.execute(
                "SELECT count(*) AS orders, min(occurred_at) AS first_order, max(occurred_at) AS last_order,"
                " max(received_at) AS last_received FROM store_orders WHERE store_id = %s",
                (store_id,),
            ).fetchone()
        assert orders is not None
        return {"key_created_at": key["created_at"] if key else None,
                "last_used_at": key["last_used_at"] if key else None, **orders}

    def save_orders(self, store_id: int, orders: list[dict[str, Any]], removed: list[str], keep_from: datetime) -> None:
        """All or nothing. An order sent again replaces the earlier copy, so refunds and edits arrive the same way."""
        with self.pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO store_orders (store_id, order_id, occurred_at, payload) VALUES (%s, %s, %s, %s)"
                " ON CONFLICT (store_id, order_id) DO UPDATE SET occurred_at = EXCLUDED.occurred_at,"
                " payload = EXCLUDED.payload, received_at = now()",
                [(store_id, order["order_id"], order["occurred_at"], Jsonb(order)) for order in orders],
            )
            cur.execute("DELETE FROM store_orders WHERE store_id = %s AND (order_id = ANY(%s) OR occurred_at < %s)",
                        (store_id, removed, keep_from))

    def recent_orders(self, store_id: int, since: datetime, limit: int) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            rows = conn.execute(
                "SELECT payload FROM store_orders WHERE store_id = %s AND occurred_at >= %s"
                " ORDER BY occurred_at DESC, order_id LIMIT %s",
                (store_id, since, limit),
            ).fetchall()
        return [row["payload"] for row in rows]

    def order_count(self, store_id: int) -> int:
        with self.pool.connection() as conn:
            row = conn.execute("SELECT count(*) AS n FROM store_orders WHERE store_id = %s", (store_id,)).fetchone()
        return int(row["n"]) if row else 0

    def store_numbers(self, store_id: int) -> dict[str, Any]:
        """The uploaded file and the simulation of a store, both None when the owner saved nothing."""
        with self.pool.connection() as conn:
            return conn.execute("SELECT file, simulation, updated_at FROM store_numbers WHERE store_id = %s",
                                (store_id,)).fetchone() or {}

    def save_store_numbers(self, store_id: int, part: Literal["file", "simulation"],
                           value: dict[str, Any] | None) -> None:
        column = Identifier(part)
        with self.pool.connection() as conn:
            conn.execute(SQL("INSERT INTO store_numbers (store_id, {0}) VALUES (%s, %s) ON CONFLICT (store_id)"
                             " DO UPDATE SET {0} = EXCLUDED.{0}, updated_at = now()").format(column),
                         (store_id, Jsonb(value) if value is not None else None))

    def delete_orders(self, store_id: int) -> int:
        with self.pool.connection() as conn:
            return conn.execute("DELETE FROM store_orders WHERE store_id = %s", (store_id,)).rowcount

    # --- costs ---------------------------------------------------------------------------------------------------

    def cost_history(self, store_id: int) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute(
                "SELECT sku, label, unit_cost, valid_from FROM product_costs WHERE store_id = %s"
                " ORDER BY sku, valid_from",
                (store_id,),
            ).fetchall()

    def order_costs(self, store_id: int) -> dict[str, Any]:
        with self.pool.connection() as conn:
            row = conn.execute(
                "SELECT carrier, packaging, payment_bps FROM order_costs WHERE store_id = %s", (store_id,)
            ).fetchone()
        return row or {"carrier": 0, "packaging": 0, "payment_bps": 0}

    def save_costs(self, store_id: int, user_id: int, *, order_costs: dict[str, int] | None,
                   products: dict[str, int | None], labels: dict[str, str], correct_past: bool) -> int:
        """The first cost of a product covers all earlier sales. A later change starts today, except that a cost
        entered today is simply replaced. Returns the number of changed products."""
        changed = 0
        with self.pool.connection() as conn, conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(%s, %s)", (MIGRATION_LOCK, store_id % 2**31))
            if order_costs is not None:
                conn.execute(
                    "INSERT INTO order_costs (store_id, carrier, packaging, payment_bps) VALUES (%s, %s, %s, %s)"
                    " ON CONFLICT (store_id) DO UPDATE SET carrier = EXCLUDED.carrier,"
                    " packaging = EXCLUDED.packaging, payment_bps = EXCLUDED.payment_bps",
                    (store_id, order_costs["carrier"], order_costs["packaging"], order_costs["payment_bps"]),
                )
            latest = {row["sku"]: row for row in conn.execute(
                "SELECT DISTINCT ON (sku) sku, unit_cost, label, valid_from,"
                " updated_at >= date_trunc('day', now(), 'UTC') AS entered_today FROM product_costs"
                " WHERE store_id = %s AND sku = ANY(%s) ORDER BY sku, valid_from DESC",
                (store_id, list(products)),
            )}
            for sku, cost in products.items():
                old = latest.get(sku)
                if cost is None or correct_past:
                    conn.execute("DELETE FROM product_costs WHERE store_id = %s AND sku = %s", (store_id, sku))
                elif old and old["unit_cost"] == cost:
                    continue
                changed += cost is not None or old is not None
                if cost is not None:
                    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
                    start = datetime(2000, 1, 1, tzinfo=UTC)
                    if old and not correct_past:
                        start = old["valid_from"] if old["entered_today"] else today
                    conn.execute(
                        "INSERT INTO product_costs (store_id, sku, valid_from, unit_cost, label, updated_by)"
                        " VALUES (%s, %s, %s, %s, %s, %s)"
                        " ON CONFLICT (store_id, sku, valid_from) DO UPDATE SET unit_cost = EXCLUDED.unit_cost,"
                        " label = EXCLUDED.label, updated_by = EXCLUDED.updated_by, updated_at = now()",
                        (store_id, sku, start, cost, labels.get(sku) or (old["label"] if old else ""), user_id),
                    )
        return changed

    # --- readiness -------------------------------------------------------------------------------------------

    def authorize_readiness(self, store_id: int, domain: str, authorized_by: str) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                "UPDATE stores SET domain = %s, readiness_authorized_by = %s, readiness_authorized_at = now()"
                " WHERE id = %s",
                (domain, authorized_by, store_id),
            )

    def revoke_readiness(self, store_id: int) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                "UPDATE stores SET readiness_authorized_by = NULL, readiness_authorized_at = NULL WHERE id = %s",
                (store_id,),
            )

    def add_report(
        self, store_id: int, host: str, checks: dict[str, str], html: str, *, user_id: int | None, sample: bool
    ) -> int:
        with self.pool.connection() as conn:
            row = conn.execute(
                "INSERT INTO readiness_reports (store_id, host, checks, html, sample, created_by)"
                " VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (store_id, host, Jsonb(checks), html, sample, user_id),
            ).fetchone()
        assert row is not None
        return int(row["id"])

    def reports(self, store_id: int, limit: int = 20) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute(
                "SELECT r.id, r.host, r.checks, r.sample, r.created_at, u.email AS created_by"
                " FROM readiness_reports r LEFT JOIN users u ON u.id = r.created_by"
                " WHERE r.store_id = %s ORDER BY r.id DESC LIMIT %s",
                (store_id, limit),
            ).fetchall()

    def report_html(self, store_id: int, report_id: int) -> str | None:
        with self.pool.connection() as conn:
            row = conn.execute(
                "SELECT html FROM readiness_reports WHERE store_id = %s AND id = %s", (store_id, report_id)
            ).fetchone()
        return None if row is None else str(row["html"])

    def last_scan_at(self, store_id: int) -> datetime | None:
        with self.pool.connection() as conn:
            row = conn.execute(
                "SELECT max(created_at) AS at FROM readiness_reports WHERE store_id = %s AND NOT sample", (store_id,)
            ).fetchone()
        return None if row is None else row["at"]
