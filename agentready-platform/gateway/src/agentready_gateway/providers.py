"""Which hosted models an owner can use, and a safe way to reach an address that an owner typed.

Almost every provider speaks the same language as OpenAI, so a new one is one line here. "other" takes any address.
"""
from __future__ import annotations

import ipaddress
import re
import socket
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx
from commerceflow.http import HttpResponse, HttpTransport, HttpxTransport, TransportError, TransportTimeout

MAX_ANSWER = 2_000_000  # bytes
MAX_MODELS = 400


@dataclass(frozen=True)
class Preset:
    base_url: str
    model: str = ""  # empty: the owner chooses from the provider's own list


# Addresses and default models from the providers' documentation, checked on 24 December 2026.
PRESETS: dict[str, Preset] = {
    "openai": Preset("https://api.openai.com/v1", "gpt-6-luna"),
    "anthropic": Preset("https://api.anthropic.com/v1", "claude-haiku-5-5"),
    "gemini": Preset("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.8-flash"),
    "chatllm": Preset("https://routellm.abacus.ai/v1", "route-llm"),
    "openrouter": Preset("https://openrouter.ai/api/v1", "openrouter/auto"),
    "mistral": Preset("https://api.mistral.ai/v1", "mistral-small-latest"),
    "deepseek": Preset("https://api.deepseek.com/v1"),
    "groq": Preset("https://api.groq.com/openai/v1"),
    "xai": Preset("https://api.x.ai/v1"),
    "other": Preset(""),
}


@dataclass(frozen=True)
class Connection:
    """Everything needed for a call. The key is only here while a call is made."""
    provider: str
    key: str
    model: str
    base_url: str
    json_mode: str = "auto"


def good_key(key: str) -> bool:
    """Every provider has its own form of key. Only what cannot be a key at all is refused."""
    return bool(re.fullmatch(r"[\x21-\x7e]{8,500}", key))


def good_address(url: str) -> str | None:
    """https://host/path without a user, a port other than 443, a query or an IP address."""
    if not re.fullmatch(r"https://[A-Za-z0-9.-]{4,253}(:443)?(/[A-Za-z0-9._~/-]{0,200})?", url):
        return None
    host = urlsplit(url).hostname or ""
    if "." not in host or re.fullmatch(r"[0-9.]+", host) or host.endswith((".local", ".internal", ".localhost")):
        return None
    return url.rstrip("/")


class PublicTransport:
    """Reaches only public addresses. The name is looked up once and the connection goes to exactly that address, so a
    name that changes its answer between the check and the call cannot lead into the server's own network."""

    def request(self, method: str, url: str, *, params: dict[str, Any] | None = None,
                headers: dict[str, str] | None = None, json: Any = None, auth: tuple[str, str] | None = None,
                timeout: float = 10.0) -> HttpResponse:
        host = urlsplit(url).hostname or ""
        try:
            found = {str(record[4][0]) for record in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
        except OSError as exc:
            raise TransportError("the address was not found") from exc
        addresses = [ipaddress.ip_address(item) for item in sorted(found)]
        if not addresses or any(not ip.is_global or ip.is_multicast or getattr(ip, "ipv4_mapped", None)
                                for ip in addresses):
            raise TransportError("the address is not public")
        chosen = next((ip for ip in addresses if ip.version == 4), addresses[0])
        target = httpx.URL(url).copy_with(host=str(chosen))
        try:
            with (httpx.Client(follow_redirects=False, trust_env=False) as client,
                  client.stream(method, target, params=params, json=json, auth=auth, timeout=timeout,
                                headers={**(headers or {}), "Host": host},
                                extensions={"sni_hostname": host}) as answer):
                body = b""
                for part in answer.iter_bytes():
                    body += part
                    if len(body) > MAX_ANSWER:
                        raise TransportError("the answer is too long")
                return HttpResponse(status=answer.status_code, body=body,
                                    headers={name.lower(): value for name, value in answer.headers.items()})
        except httpx.TimeoutException as exc:
            raise TransportTimeout(str(exc)) from exc
        except httpx.TransportError as exc:
            raise TransportError(str(exc)) from exc


def transport_for(provider: str) -> HttpTransport:
    return PublicTransport() if provider == "other" else HttpxTransport()


def model_list(connection: Connection, transport: HttpTransport | None = None) -> list[str]:
    """The models this key may use, or an empty list when the provider does not say."""
    headers = ({"x-api-key": connection.key, "anthropic-version": "2026-10-21"} if connection.provider == "anthropic"
               else {"Authorization": f"Bearer {connection.key}"})
    try:
        answer = (transport or transport_for(connection.provider)).request(
            "GET", f"{connection.base_url}/models", headers=headers, timeout=15)
        rows = answer.json().get("data") if answer.status == 200 else None
    except (TransportError, ValueError, AttributeError):
        return []
    names = {str(row["id"]).removeprefix("models/") for row in rows or [] if isinstance(row, dict) and row.get("id")}
    # Models that do not write text only make the list longer.
    skip = re.compile(r"embed|whisper|tts|audio|image|dall|moderation|realtime|transcri|veo|imagen|rerank|speech", re.I)
    return sorted(name for name in names if len(name) <= 200 and not skip.search(name))[:MAX_MODELS]
