"""Server-to-server calls to the module APIs. Their credentials never leave this process."""

from __future__ import annotations

import time
from typing import Any

import httpx
import jwt

from .config import CommerceFlowInstance


class UpstreamError(Exception):
    """A module answered with an error, or could not be reached. Carries a safe status and code only."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def _unavailable(name: str) -> UpstreamError:
    return UpstreamError(503, "upstream_unavailable", f"{name} is not reachable right now.")


class CommerceFlow:
    """The CommerceFlow dashboard API for one deployment."""

    def __init__(self, instance: CommerceFlowInstance, *, timeout: float = 10.0,
                 transport: httpx.BaseTransport | None = None) -> None:
        self.http = httpx.Client(
            base_url=instance.url, timeout=timeout, transport=transport, follow_redirects=False, trust_env=False,
            headers={"Authorization": f"Bearer {instance.dashboard_key}"},
        )

    def close(self) -> None:
        self.http.close()

    def request(self, method: str, path: str, *, params: dict[str, Any] | None = None,
                json: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> Any:
        clean = {key: value for key, value in (params or {}).items() if value is not None}
        try:
            response = self.http.request(method, path, params=clean, json=json, headers=headers)
        except httpx.HTTPError as exc:
            raise _unavailable("CommerceFlow") from exc
        if response.status_code == 404:
            raise UpstreamError(404, "not_found", "Not found.")
        if response.status_code == 409:
            raise UpstreamError(409, "conflict", "This review is no longer pending. Refresh for the latest status.")
        if response.status_code == 422:
            raise UpstreamError(422, "invalid_request", "Check the decision and the reason.")
        if response.status_code >= 400:
            raise _unavailable("CommerceFlow")
        try:
            return response.json()
        except ValueError as exc:
            raise _unavailable("CommerceFlow") from exc


class KnowledgeCore:
    """Short-lived tokens bound to one store's tenant and the caller's clearance."""

    ISSUER = "knowledgecore"
    AUDIENCE = "knowledgecore-api"

    def __init__(self, url: str, secret: str, *, timeout: float = 120.0,
                 transport: httpx.BaseTransport | None = None) -> None:
        if len(secret.encode()) < 32:
            raise ValueError("KC_JWT_SECRET must contain at least 32 bytes")
        self.secret = secret
        self.http = httpx.Client(base_url=url, timeout=timeout, transport=transport, follow_redirects=False,
                                 trust_env=False)

    def close(self) -> None:
        self.http.close()

    def token(self, subject: str, tenant: str, role: str, *, lifetime_s: int = 120) -> str:
        now = int(time.time())
        claims = {"iss": self.ISSUER, "aud": self.AUDIENCE, "sub": subject, "tenant": tenant, "role": role,
                  "iat": now, "exp": now + lifetime_s}
        return jwt.encode(claims, self.secret, algorithm="HS256")

    def health(self) -> dict[str, Any] | None:
        try:
            response = self.http.get("/health", timeout=3)
            return response.json() if response.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            return None

    def ask(self, subject: str, tenant: str, role: str, question: str, language: str) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self.token(subject, tenant, role)}"}
        body = {"question": question, "language": language, "include_sources": True}
        try:
            response = self.http.post("/ask", json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise _unavailable("KnowledgeCore") from exc
        if response.status_code == 422:
            raise UpstreamError(422, "invalid_request", "Check the question and the language.")
        if response.status_code != 200:
            raise _unavailable("KnowledgeCore")
        try:
            data = response.json()
        except ValueError as exc:
            raise _unavailable("KnowledgeCore") from exc
        if not isinstance(data, dict) or data.get("status") not in ("answered", "insufficient_evidence"):
            raise _unavailable("KnowledgeCore")
        return data

    def passages(self, subject: str, tenant: str, role: str, question: str) -> tuple[dict[str, str], bool]:
        """What this role may read for the question, and whether that is everything."""
        headers = {"Authorization": f"Bearer {self.token(subject, tenant, role)}"}
        try:
            response = self.http.post("/passages", json={"question": question}, headers=headers)
            data = response.json() if response.status_code == 200 else None
        except (httpx.HTTPError, ValueError) as exc:
            raise _unavailable("KnowledgeCore") from exc
        if not isinstance(data, dict) or not isinstance(data.get("passages"), dict):
            raise _unavailable("KnowledgeCore")
        return data["passages"], data.get("complete") is True
