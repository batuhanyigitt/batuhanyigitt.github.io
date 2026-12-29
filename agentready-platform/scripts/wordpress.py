"""make wordpress: a WooCommerce example shop on this computer, connected to the running platform.

The shop gets the same plugin zip that a customer downloads. Running this again keeps the shop's products and orders,
and gives it a new key. Standard library only.
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / ".env"
FILES = "compose.yaml:deploy/wordpress.yaml"  # in .env, so that `make up`, `make demo` and `make down` know the shop too
OURS = ("WOO_BASE_URL", "WOO_NOTES_USER", "WOO_NOTES_PASSWORD")
INSIDE = "http://wordpress"


def settings() -> dict[str, str]:
    lines = ENV.read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))


def save(changes: dict[str, str | None]) -> None:
    """Changes only these lines of .env. None removes a line."""
    left, out = dict(changes), []
    for line in ENV.read_text(encoding="utf-8").splitlines():
        name = line.split("=", 1)[0]
        if name not in changes or "=" not in line:
            out.append(line)
        elif name in left and (value := left.pop(name)) is not None:
            out.append(f"{name}={value}")
    out += [f"{name}={value}" for name, value in left.items() if value is not None]
    fd = os.open(ENV, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write("\n".join(out) + "\n")


def compose(*args: str, data: bytes | None = None, quiet: bool = True) -> bytes:
    """Compose reads the files and the settings from .env."""
    env = {name: value for name, value in os.environ.items() if not name.startswith(("COMPOSE_", "SHOP_", "WOO_"))}
    env["COMPOSE_IGNORE_ORPHANS"] = "1"  # containers of an older version are not a problem
    done = subprocess.run(["docker", "compose", *args], cwd=ROOT, input=data, env=env, check=False,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE if quiet else None)
    if done.returncode:
        sys.stderr.write((done.stderr or b"").decode(errors="replace")[-3000:])
        sys.stderr.write(done.stdout.decode(errors="replace")[-2000:])
        raise SystemExit(f"\nNOT FINISHED: the shop is not ready yet, so its pages are still empty.\n"
                         f"Stopped at: docker compose {' '.join(args[:6])}\nCopy these lines and send them to us.")
    return done.stdout


def shop(*command: str, data: bytes | None = None) -> bytes:
    return compose("exec", "-T", "-u", "www-data", "wordpress", *command, data=data)


def step(name: str) -> dict:
    """One step of setup.php. WordPress plugins may print notices, so only the marked line counts."""
    lines = shop("wp", "eval-file", "/opt/shop/setup.php", name).decode(errors="replace").splitlines()
    found = [line.removeprefix("RESULT ") for line in lines if line.startswith("RESULT ")]
    if not found:
        raise SystemExit(f"The shop did not finish the step '{name}':\n" + "\n".join(lines[-15:]))
    return json.loads(found[-1])


def say(text: str) -> None:
    print(text, flush=True)


def stop() -> int:
    """The shop's products and orders stay in Docker for the next `make wordpress`."""
    values = settings()
    if values.get("COMPOSE_FILE") != FILES:
        say("The example shop is not running.")
        return 0
    compose("rm", "-sf", "wordpress", "shop-api", "shop-db")
    ours = OURS if values.get("WOO_BASE_URL") == INSIDE else ()
    save({"COMPOSE_FILE": None, **dict.fromkeys(ours)})
    compose("up", "-d", "--wait", "commerceflow-api", "commerceflow-worker")
    say("The example shop is off. Its products and orders are kept: make wordpress starts it again.")
    return 0


def start() -> int:
    values = settings()
    if values.get("WOO_BASE_URL", "") not in ("", INSIDE):
        raise SystemExit("A real shop is set in .env (WOO_BASE_URL). The example shop would replace it, so nothing was done.")
    with socket.socket() as port:
        if values.get("COMPOSE_FILE") != FILES and port.connect_ex(("127.0.0.1", 8090)) == 0:
            raise SystemExit("Another program already uses http://localhost:8090. Stop it, then run make wordpress again.")
    say("1/5  Asking the panel for a shop key")
    made = json.loads(compose("exec", "-T", "gateway", "python", "-m", "agentready_gateway.cli", "shop-key"))
    save({
        "COMPOSE_FILE": FILES, "SHOP_STORE_ID": str(made["store"]), "SHOP_STORE_KEY": made["key"],
        "SHOP_DB_PASSWORD": values.get("SHOP_DB_PASSWORD") or secrets.token_hex(24),
        "SHOP_ADMIN_PASSWORD": values.get("SHOP_ADMIN_PASSWORD") or secrets.token_hex(8),
    })
    say("2/5  Starting WordPress (the first time takes a few minutes)")
    compose("up", "-d", "--build", "--wait", "wordpress", quiet=False)
    say("3/5  Installing WooCommerce and the AgentReady plugin")
    shop("shop-install")
    step("settings")
    package = compose("exec", "-T", "gateway", "python", "-c",
                      "import sys; from agentready_gateway import package; sys.stdout.buffer.write(package.plugin()[1])")
    shop("sh", "-c", "cat > /tmp/agentready-connector.zip", data=package)
    shop("wp", "plugin", "install", "/tmp/agentready-connector.zip", "--force", "--activate")
    say("4/5  Adding products and orders, and sending them to the panel")
    step("products")
    sent = step("connect")
    if not sent["products_sent"] or sent["problem"]:
        raise SystemExit(f"The shop runs, but the panel did not take its data (code {sent['problem'] or 'none'}).")
    say("5/5  Connecting the order reviews")
    # The orders of `make demo` are in no shop. Beside the real ones they would only confuse.
    compose("exec", "-T", "commerceflow-api", "python", "-m", "commerceflow.cli", "drop-demo-orders")
    save({"WOO_BASE_URL": INSIDE, "WOO_NOTES_USER": "commerceflow-notes", "WOO_NOTES_PASSWORD": sent["password"]})
    compose("up", "-d", "--wait", "commerceflow-api", "commerceflow-worker")
    step("webhooks")
    step("live")
    # Orders rejected in an older version stayed "On hold" in the shop. Now a rejection cancels the order there too.
    compose("exec", "-T", "commerceflow-api", "python", "-m", "commerceflow.cli", "review-notes", "--cancel-rejected")
    compose("exec", "-T", "gateway", "python", "-m", "agentready_gateway.cli", "example-messages")
    people = json.loads(compose("run", "--rm", "-T", "--no-deps", "--entrypoint", "cat", "init",
                                "/run/platform/demo-credentials.json"))
    owner = next(person for person in people if person["role"] == "owner")
    say(f"""
Ready. Your WordPress shop is connected to "{made['name']}" in the panel.

  Shop            http://localhost:8090
  WordPress       http://localhost:8090/wp-admin
                  user: admin   password: {settings()['SHOP_ADMIN_PASSWORD']}
  Panel           http://localhost:3000   (choose the store "{made['name']}")
                  user: {owner['email']}   password: {owner['password']}

Try this:
  1. Be a customer. Buy coffee in the shop and pay with "Cash on delivery".
  2. Be the seller. Open Orders in the panel and click the order: address, products, checks.
  3. Buy again with an invented address. The order waits in "Waiting for you", and is "On hold" in
     WooCommerce too. Approve it in the panel, and in WordPress it goes back to "Processing". Reject it, and it
     becomes "Cancelled". It works the other way round too: change it in WordPress and look at the panel.
  4. Open Messages and answer a customer.
  5. In WordPress open Test orders: 100 orders of today, or up to a year of past sales.
  6. In the panel open Store simulation: what the next 3 to 12 months can bring.

Stop the shop: make wordpress-stop""")
    return 0


if __name__ == "__main__":
    sys.exit(stop() if sys.argv[1:] == ["stop"] else start())
