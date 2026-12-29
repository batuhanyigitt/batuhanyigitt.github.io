"""Run the whole platform on this machine without Docker: `make dev` (Ctrl+C stops everything).

Needs Python 3.12+ with `make setup` done, Node.js 20+, and a PostgreSQL 16 server with pgvector 0.8 whose
administrator password is POSTGRES_PASSWORD in .env (POSTGRES_HOST / POSTGRES_PORT default to 127.0.0.1:5432).
Logs go to .platform/logs/<service>.log.
"""

from __future__ import annotations

import argparse
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".platform"
PY = ROOT / ".venv" / "bin" / "python"


def load_env() -> dict[str, str]:
    env = dict(os.environ)
    path = ROOT / ".env"
    if not path.exists():
        sys.exit("no .env: run `make env` first")
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            env.setdefault(key.strip(), value.strip())
    return env


def db_url(env: dict[str, str], user: str, password_var: str, database: str) -> str:
    host, port = env.get("POSTGRES_HOST", "127.0.0.1"), env.get("POSTGRES_PORT", "5432")
    return f"postgresql://{user}:{quote(env[password_var], safe='')}@{host}:{port}/{database}"


def services(env: dict[str, str], console_cmd: list[str]) -> dict[str, tuple[list[str], Path, dict[str, str]]]:
    commerceflow = {
        "DATABASE_URL": db_url(env, "commerceflow", "COMMERCEFLOW_DB_PASSWORD", "commerceflow"),
        "MIGRATIONS_DIR": str(ROOT / "commerceflow-ai" / "migrations"),
        "EVAL_RESULTS_DIR": str(ROOT / "commerceflow-ai" / "evals" / "results"),
        "LLM_PROVIDER": env.get("LLM_PROVIDER", "baseline"),
    }
    return {
        "commerceflow-api": ([str(PY), "-m", "uvicorn", "commerceflow.api.app:app", "--host", "127.0.0.1",
                              "--port", "8001"], ROOT / "commerceflow-ai", commerceflow),
        "commerceflow-worker": ([str(PY), "-m", "commerceflow.cli", "worker"], ROOT / "commerceflow-ai",
                                {**commerceflow, "KNOWLEDGECORE_URL": "http://127.0.0.1:8002",
                                 "KNOWLEDGECORE_TOKEN_FILE": str(STATE / "kc-token")}),
        "knowledgecore-api": ([str(PY), "-m", "uvicorn", "knowledgecore.api:app", "--host", "127.0.0.1",
                               "--port", "8002"], ROOT / "knowledgecore-ai",
                              {"KC_READER_DATABASE_URL": db_url(env, "kc_app", "KC_READER_DB_PASSWORD", "knowledgecore")}),
        "gateway": ([str(PY), "-m", "uvicorn", "--factory", "agentready_gateway.app:app", "--host", "127.0.0.1",
                     "--port", "8000"], ROOT,
                    {"GATEWAY_DATABASE_URL": db_url(env, "gateway", "GATEWAY_DB_PASSWORD", "platform"),
                     "COMMERCEFLOW_API_URL": "http://127.0.0.1:8001",
                     "COMMERCEFLOW_DASHBOARD_KEY": env["DASHBOARD_API_KEY"],
                     "KNOWLEDGECORE_API_URL": "http://127.0.0.1:8002"}),
        "console": (console_cmd, ROOT / "console",
                    {"GATEWAY_URL": "http://127.0.0.1:8000", "PORT": "3000", "HOSTNAME": "127.0.0.1"}),
    }


def wait(url: str, seconds: float = 60) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status < 500:
                    return True
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(0.5)
    return False


PORTS = {"gateway": 8000, "commerceflow-api": 8001, "knowledgecore-api": 8002, "console": 3000}


def busy_ports() -> list[str]:
    taken = []
    for name, port in PORTS.items():
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                taken.append(f"{name} ({port})")
    return taken


def stop(signum: int, _frame: object) -> None:
    raise KeyboardInterrupt  # SIGTERM stops everything the same way as Ctrl+C


def main() -> int:
    # Line by line even into a file or a CI log, so progress and errors show up as they happen.
    sys.stdout.reconfigure(line_buffering=True)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    taken = busy_ports()
    if taken:
        print(f"ports already in use: {', '.join(taken)}. Stop the other copy first.", file=sys.stderr)
        return 1
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true", help="seed the demo and send synthetic orders and tickets")
    parser.add_argument("--console-dev", action="store_true", help="next dev instead of the production build")
    args = parser.parse_args()
    env = load_env()
    os.environ.update({key: value for key, value in env.items() if key not in os.environ})
    STATE.mkdir(exist_ok=True)
    (STATE / "logs").mkdir(exist_ok=True)

    init = [str(PY), str(ROOT / "deploy" / "platform_init.py"), "--worker-token", str(STATE / "kc-token")]
    if args.demo:
        init += ["--seed-demo", str(STATE / "demo-credentials.json")]
    subprocess.run(init, cwd=ROOT, check=True)

    if args.console_dev:
        console = ["npx", "next", "dev", "--hostname", "127.0.0.1", "--port", "3000"]
    else:
        if not (ROOT / "console" / ".next" / "BUILD_ID").exists():
            subprocess.run(["npm", "run", "build"], cwd=ROOT / "console", check=True)
        console = ["npx", "next", "start", "--hostname", "127.0.0.1", "--port", "3000"]

    running: dict[str, subprocess.Popen[bytes]] = {}
    try:
        for name, (command, cwd, extra) in services(env, console).items():
            log = (STATE / "logs" / f"{name}.log").open("ab")
            running[name] = subprocess.Popen(command, cwd=cwd, env={**os.environ, **extra}, stdout=log,
                                             stderr=subprocess.STDOUT, start_new_session=True)
        checks = {"commerceflow-api": "http://127.0.0.1:8001/health/ready", "knowledgecore-api": "http://127.0.0.1:8002/health",
                  "gateway": "http://127.0.0.1:8000/health", "console": "http://127.0.0.1:3000/login"}
        for name, url in checks.items():
            if not wait(url):
                print(f"{name} did not start; see .platform/logs/{name}.log", file=sys.stderr)
                return 1
        if args.demo:
            demo_env = {**os.environ}
            scripts = ROOT / "commerceflow-ai" / "scripts"
            subprocess.run([str(PY), str(scripts / "send_test_webhook.py"), "--all", "--url",
                            "http://127.0.0.1:8001/webhooks/woocommerce"], env=demo_env, check=True,
                           stdout=subprocess.DEVNULL)
            subprocess.run([str(PY), str(scripts / "send_test_tickets.py"), "--url", "http://127.0.0.1:8001/tickets"],
                           env=demo_env, check=True, stdout=subprocess.DEVNULL)
            subprocess.run([str(PY), "-m", "agentready_gateway.cli", "example-messages"],
                           env={**demo_env, **services(env, console)["gateway"][2]}, check=True)
            print(f"demo data sent; sign-in details are in {STATE / 'demo-credentials.json'}")
        print("AgentReady is running: http://127.0.0.1:3000  (Ctrl+C stops everything)")
        (STATE / "dev.pids").write_text("\n".join(str(p.pid) for p in running.values()), encoding="utf-8")
        while all(process.poll() is None for process in running.values()):
            time.sleep(1)
        stopped = [name for name, process in running.items() if process.poll() is not None]
        print(f"stopped unexpectedly: {', '.join(stopped)}; see .platform/logs/", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        for process in running.values():
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
        for process in running.values():
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)


if __name__ == "__main__":
    sys.exit(main())
