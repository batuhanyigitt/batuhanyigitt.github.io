"""Load a real shop's documents: `make store-docs STORE=4` reads stores/4/public, support and internal."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import psycopg
from platform_init import ROOT, mint_worker_token, run, urls


def main() -> int:
    sys.stdout.reconfigure(line_buffering=True)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=int, help="the store number that make new-store printed")
    parser.add_argument("--folder", type=Path, default=Path("/stores"))
    parser.add_argument("--worker-token", type=Path, default=Path("/run/platform/kc-token"))
    args = parser.parse_args()
    links = urls()
    with psycopg.connect(links["platform"]) as conn:
        row = conn.execute("SELECT name, knowledge_tenant, commerceflow_instance FROM stores WHERE id = %s",
                           (args.store,)).fetchone()
    if row is None:
        print(f"There is no store number {args.store}.", file=sys.stderr)
        return 1
    name, tenant, instance = row[0], row[1] or f"store-{args.store}", row[2]
    folder = args.folder / str(args.store)
    if not folder.is_dir():
        print(f"Create the folder stores/{args.store}/public and put the shop's policies (PDF or text) there.",
              file=sys.stderr)
        return 1
    try:
        run(["-m", "knowledgecore.cli", "ingest-folder", str(folder), "--tenant", tenant, "--name", name],
            ROOT / "knowledgecore-ai", {"KC_DATABASE_URL": links["knowledgecore"]})
    except subprocess.CalledProcessError:
        return 1  # the reason is already on the screen
    with psycopg.connect(links["platform"]) as conn:
        conn.execute("UPDATE stores SET knowledge_tenant = %s WHERE id = %s", (tenant, args.store))
    if instance == "default":
        mint_worker_token(links, args.worker_token)
    print(f"{name}: the documents are ready. Open the knowledge base and ask a question.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
