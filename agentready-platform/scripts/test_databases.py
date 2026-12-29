"""Run every module's PostgreSQL suite against throwaway *_test databases on one server.

TEST_DATABASE_ADMIN_URL must point at a PostgreSQL 16 server with pgvector 0.8 as a superuser, for example
postgresql://postgres:secret@127.0.0.1:5432/postgres. Each suite only ever touches its own *_test database.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parent.parent
SUITES = (
    # folder, database, variable the suite reads, pytest marker
    ("commerceflow-ai", "commerceflow_test", "TEST_DATABASE_URL", "db"),
    ("knowledgecore-ai", "knowledgecore_test", "KC_TEST_DATABASE_URL", "db"),
    ("gateway", "gateway_test", "GATEWAY_TEST_DATABASE_URL", "db"),
)


def main() -> int:
    admin = os.environ.get("TEST_DATABASE_ADMIN_URL", "")
    if not admin:
        print("set TEST_DATABASE_ADMIN_URL to a superuser URL of a PostgreSQL 16 + pgvector server", file=sys.stderr)
        return 2
    base = admin.rsplit("/", 1)[0]
    with psycopg.connect(admin, autocommit=True) as conn:
        for _, database, _, _ in SUITES:
            # The audit log cannot be emptied, so a second run needs a new database.
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(database)))
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
    failed = []
    for folder, database, variable, marker in SUITES:
        print(f"--- {folder}: {database}", flush=True)
        result = subprocess.run([sys.executable, "-m", "pytest", "-m", marker, "-p", "no:warnings"],
                                cwd=ROOT / folder, env={**os.environ, variable: f"{base}/{database}"}, check=False)
        if result.returncode != 0:
            failed.append(folder)
    print("database suites failed: " + ", ".join(failed) if failed else "all database suites passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
