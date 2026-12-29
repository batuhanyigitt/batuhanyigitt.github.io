"""Turn AI on or off: `make ai-key`. Asks for a provider and its API key and writes both to .env.

Standard library only. The key is typed hidden, is never printed, and stays in .env (readable by you only).
"""

from __future__ import annotations

import getpass
import os
import re
import sys
from pathlib import Path

ENV = Path(os.environ.get("AR_ENV_FILE") or Path(__file__).resolve().parent.parent / ".env")
# The smallest current model of each provider. USD per million tokens in and out, checked on 23 December 2026.
PROVIDERS = {
    "1": {"LLM_PROVIDER": "openai", "LLM_MODEL": "gpt-6-luna", "key": "OPENAI_API_KEY", "price": ("0.10", "0.50"),
          "page": "https://platform.openai.com/api-keys"},
    "2": {"LLM_PROVIDER": "anthropic", "LLM_MODEL": "claude-haiku-5-5", "key": "ANTHROPIC_API_KEY",
          "price": ("0.10", "0.50"), "page": "https://platform.claude.com"},
    # These offer the same API as OpenAI. Their prices are not known here, so the cost is not calculated.
    "3": {"LLM_PROVIDER": "openai", "LLM_MODEL": "gemini-3.8-flash", "key": "OPENAI_API_KEY", "price": ("", ""),
          "OPENAI_BASE_URL": "https://generativelanguage.googleapis.com/v1beta/openai",
          "page": "https://aistudio.google.com/apikey"},
    "4": {"LLM_PROVIDER": "openai", "LLM_MODEL": "route-llm", "key": "OPENAI_API_KEY", "price": ("", ""),
          "OPENAI_BASE_URL": "https://routellm.abacus.ai/v1", "page": "https://routellm-apis.abacus.ai"},
}
OFF = "6"


def write(changes: dict[str, str]) -> None:
    lines = ENV.read_text(encoding="utf-8").splitlines() if ENV.exists() else []
    left = dict(changes)
    out = []
    for line in lines:
        name = line.split("=", 1)[0]
        out.append(f"{name}={left.pop(name)}" if "=" in line and name in left else line)
    out += [f"{name}={value}" for name, value in left.items()]
    temporary = ENV.with_name(ENV.name + ".new")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write("\n".join(out) + "\n")
    os.replace(temporary, ENV)


def another() -> dict | None:
    address = input("Address of the API, for example https://api.example.com/v1: ").strip().rstrip("/")
    model = input("Name of the model: ").strip()
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?(/[A-Za-z0-9._~/-]*)?", address) or not re.fullmatch(
            r"[\x21-\x7e]{1,200}", model) or any(mark in model for mark in "\"'$#\\"):
        print("The address must start with https:// and the model name must have no spaces.", file=sys.stderr)
        return None
    return {"LLM_PROVIDER": "openai", "LLM_MODEL": model, "OPENAI_BASE_URL": address, "key": "OPENAI_API_KEY",
            "price": ("", ""), "page": "the page of your provider"}


def ask() -> int:
    print("AI for reports, support drafts and answers from documents.\n")
    print("  1  OpenAI     (gpt-6-luna)\n  2  Anthropic  (claude-haiku-5-5)\n  3  Gemini     (gemini-3.8-flash)\n"
          "  4  ChatLLM    (route-llm)\n  5  Another provider with the same API as OpenAI\n  6  Turn AI off\n")
    choice = input("Write a number from 1 to 6 and press Enter: ").strip()
    if choice == OFF:
        write({"LLM_PROVIDER": "baseline"})
        print("AI is off. Every page still works with calculated answers.")
        return 0
    provider = another() if choice == "5" else PROVIDERS.get(choice)
    if provider is None:
        print("Nothing was changed. Run the command again and write a number from 1 to 6.", file=sys.stderr)
        return 1
    print(f"\nCreate a key at {provider['page']} and set a monthly spending limit there.")
    label = "Paste the key and press Enter (you will not see it): "
    key = (getpass.getpass(label) if sys.stdin.isatty() else input(label)).strip()
    if len(key) < 8 or not key.isascii() or not key.isprintable() or any(mark in key for mark in " \"'$#\\"):
        print("This does not look like an API key. Nothing was changed.", file=sys.stderr)
        return 1
    write({"LLM_PROVIDER": provider["LLM_PROVIDER"], "LLM_MODEL": provider["LLM_MODEL"], "LLM_EFFORT": "low",
           "OPENAI_BASE_URL": provider.get("OPENAI_BASE_URL", ""), provider["key"]: key, "LLM_PRICE_IN_PER_MTOK": provider["price"][0],
           "LLM_PRICE_OUT_PER_MTOK": provider["price"][1]})
    print("\nSaved in .env. Restarting the platform with it.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(ask())
    except (EOFError, KeyboardInterrupt):
        print("\nStopped. Nothing was changed.", file=sys.stderr)
        sys.exit(1)
