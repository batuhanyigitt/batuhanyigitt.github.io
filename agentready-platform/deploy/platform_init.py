"""Prepare every database the platform needs, then the modules' schemas and data. Safe to run on every start.

1. As the PostgreSQL administrator: one login and one database per module, plus the KnowledgeCore reader login.
2. CommerceFlow and KnowledgeCore migrations, the KnowledgeCore corpus, the gateway's migrations.
3. A customer-clearance KnowledgeCore token for CommerceFlow's worker, written to a file only it reads.
4. Optionally the demo: one agency, three synthetic stores, three people with generated passwords.

Every secret comes from the environment. Nothing here prints a password, except the demo seed when asked.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parent.parent
ROLES = {
    # login: (password variable, extra attributes)
    "commerceflow": ("COMMERCEFLOW_DB_PASSWORD", sql.SQL("")),
    "knowledgecore": ("KNOWLEDGECORE_DB_PASSWORD", sql.SQL("CREATEROLE")),  # its migration creates kc_reader
    "kc_app": ("KC_READER_DB_PASSWORD", sql.SQL("")),
    "gateway": ("GATEWAY_DB_PASSWORD", sql.SQL("")),
}
DATABASES = {"commerceflow": "commerceflow", "knowledgecore": "knowledgecore", "platform": "gateway"}


def need(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        sys.exit(f"missing {name}: run `make env` first")
    return value


def url(user: str, password: str, database: str) -> str:
    host = os.environ.get("POSTGRES_HOST", "127.0.0.1")
    port = os.environ.get("POSTGRES_PORT", "5432")
    return f"postgresql://{quote(user)}:{quote(password, safe='')}@{host}:{port}/{database}"


def urls() -> dict[str, str]:
    return {
        "commerceflow": url("commerceflow", need("COMMERCEFLOW_DB_PASSWORD"), "commerceflow"),
        "knowledgecore": url("knowledgecore", need("KNOWLEDGECORE_DB_PASSWORD"), "knowledgecore"),
        "kc_reader": url("kc_app", need("KC_READER_DB_PASSWORD"), "knowledgecore"),
        "platform": url("gateway", need("GATEWAY_DB_PASSWORD"), "platform"),
    }


def bootstrap() -> None:
    admin_user = os.environ.get("POSTGRES_USER", "postgres")
    admin = url(admin_user, need("POSTGRES_PASSWORD"), os.environ.get("POSTGRES_DB", "postgres"))
    with psycopg.connect(admin, autocommit=True) as conn:
        for role, (variable, extra) in ROLES.items():
            exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
            verb = sql.SQL("ALTER") if exists else sql.SQL("CREATE")
            conn.execute(sql.SQL("{} ROLE {} LOGIN {} PASSWORD {}").format(
                verb, sql.Identifier(role), extra, sql.Literal(need(variable))))
        for database, owner in DATABASES.items():
            if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (database,)).fetchone():
                conn.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(
                    sql.Identifier(database), sql.Identifier(owner)))
        # KnowledgeCore's row-level security group, with the attributes its migration 0003 checks. The reader
        # login may only switch to it; it owns nothing and cannot bypass the policies.
        if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname = 'kc_reader'").fetchone():
            conn.execute("CREATE ROLE kc_reader NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS")
        conn.execute("GRANT kc_reader TO kc_app")
    with psycopg.connect(admin.rsplit("/", 1)[0] + "/knowledgecore", autocommit=True) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
    print("databases ready: commerceflow, knowledgecore, platform")


def run(args: list[str], cwd: Path, env: dict[str, str]) -> None:
    subprocess.run([sys.executable, *args], cwd=cwd, env={**os.environ, **env}, check=True)


def migrate_modules(links: dict[str, str]) -> None:
    run(["-m", "commerceflow.cli", "migrate"], ROOT / "commerceflow-ai",
        {"DATABASE_URL": links["commerceflow"], "MIGRATIONS_DIR": str(ROOT / "commerceflow-ai" / "migrations")})
    kc = {"KC_DATABASE_URL": links["knowledgecore"]}
    run(["-m", "knowledgecore.cli", "db", "migrate"], ROOT / "knowledgecore-ai", kc)
    run(["-m", "knowledgecore.cli", "ingest"], ROOT / "knowledgecore-ai", kc)
    run(["-m", "agentready_gateway.cli", "migrate"], ROOT, {"GATEWAY_DATABASE_URL": links["platform"]})


def write_private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        out.write(text)
    tmp.replace(path)


def mint_worker_token(links: dict[str, str], path: Path) -> None:
    """For the shop whose tickets the worker answers. It opens public documents only, and every start renews it."""
    with psycopg.connect(links["platform"]) as conn:
        row = conn.execute("SELECT knowledge_tenant FROM stores WHERE commerceflow_instance = 'default'").fetchone()
    tenant = (row[0] or "none") if row else "oakline"  # before the demo seed there is no store yet
    result = subprocess.run(
        [sys.executable, "-m", "agentready_gateway.cli", "mint-token", "--tenant", tenant, "--days", "365"],
        cwd=ROOT, env={**os.environ, "GATEWAY_DATABASE_URL": links["platform"]}, check=True, capture_output=True,
        text=True,
    )
    write_private(path, result.stdout.strip())
    print(f"CommerceFlow worker token written to {path}")


def seed_demo(links: dict[str, str], credentials: Path) -> None:
    if credentials.exists():
        print(f"demo already seeded (see {credentials})")
        return
    run(["-m", "agentready_gateway.cli", "seed-demo", "--credentials-file", str(credentials)], ROOT,
        {"GATEWAY_DATABASE_URL": links["platform"]})


def main() -> int:
    # Line by line even into a file or a CI log, so progress and errors show up as they happen.
    sys.stdout.reconfigure(line_buffering=True)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skip-bootstrap", action="store_true", help="the databases and logins already exist")
    parser.add_argument("--worker-token", type=Path, help="write CommerceFlow's KnowledgeCore token here")
    parser.add_argument("--seed-demo", type=Path, metavar="CREDENTIALS_FILE",
                        help="seed the demo once and write the generated sign-in details here (mode 600)")
    args = parser.parse_args()
    if not args.skip_bootstrap:
        bootstrap()
    links = urls()
    migrate_modules(links)
    if args.worker_token:
        mint_worker_token(links, args.worker_token)
    if args.seed_demo:
        seed_demo(links, args.seed_demo)
    return 0


if __name__ == "__main__":
    sys.exit(main())
