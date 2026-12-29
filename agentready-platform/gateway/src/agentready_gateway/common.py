"""What every group of endpoints shares: errors, sign-in, and access to one store."""

from __future__ import annotations

import hmac
import os
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Depends, Path, Request
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import plans
from .db import Platform
from .plans import Problem

MAX_ID = 2**63 - 1
StoreId = Annotated[int, Path(gt=0, le=MAX_ID)]


class Throttle:
    """At most `limit` events per key in `window` seconds, per process."""

    MAX_KEYS = 20_000

    def __init__(self, limit: int = 5, window: float = 900.0) -> None:
        self.limit, self.window = limit, window
        self.failures: dict[str, deque[float]] = defaultdict(deque)
        self.lock = threading.Lock()

    def _tidy(self, now: float) -> None:
        """Whoever sends the keys must not fill the memory with them."""
        if len(self.failures) > self.MAX_KEYS:
            for key in [key for key, times in self.failures.items() if not times or now - times[-1] > self.window]:
                del self.failures[key]
            while len(self.failures) > self.MAX_KEYS:
                del self.failures[next(iter(self.failures))]

    def blocked(self, key: str) -> bool:
        now = time.monotonic()
        with self.lock:
            entries = self.failures.get(key)
            if entries is None:
                return False
            while entries and now - entries[0] > self.window:
                entries.popleft()
            return len(entries) >= self.limit

    def acquire(self, key: str) -> bool:
        """Reserve one slot atomically for a request, regardless of its outcome."""
        with self.lock:
            now = time.monotonic()
            entries = self.failures[key]
            while entries and now - entries[0] >= self.window:
                entries.popleft()
            if len(entries) >= self.limit:
                return False
            entries.append(now)
            self._tidy(now)
            return True

    def fail(self, key: str) -> None:
        with self.lock:
            now = time.monotonic()
            self.failures[key].append(now)
            self._tidy(now)

    def reset(self, key: str) -> None:
        with self.lock:
            self.failures.pop(key, None)


class SharedThrottle:
    """The same promise as Throttle for every gateway process together: the attempts are in the database."""

    def __init__(self, platform: Callable[[], Platform], name: str, limit: int = 5, window: float = 900.0) -> None:
        self.platform, self.name, self.limit, self.window = platform, name, limit, window

    def blocked(self, key: str) -> bool:
        return self.platform().attempts(self.name, key, self.window) >= self.limit

    def acquire(self, key: str) -> bool:
        return self.platform().add_attempt(self.name, key, self.window, limit=self.limit)

    def fail(self, key: str) -> None:
        self.platform().add_attempt(self.name, key, self.window)

    def reset(self, key: str) -> None:
        self.platform().forget_attempts(self.name, key)


class BodyLimit:
    """Refuses a body over `limit` bytes before it is read into memory, with or without a Content-Length."""

    def __init__(self, app: ASGIApp, limit: int = 6_000_000) -> None:
        self.app, self.limit = app, limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        declared = dict(scope["headers"]).get(b"content-length", b"0")
        too_large = declared.isdigit() and int(declared) > self.limit
        chunks: list[bytes] = []
        size, more = 0, not too_large
        while more:
            message = await receive()
            if message["type"] != "http.request":
                return None
            chunks.append(message.get("body", b""))
            size += len(chunks[-1])
            too_large = size > self.limit
            more = message.get("more_body", False) and not too_large
        if too_large:
            problem = Problem(413, "too_large", "This is too large to send.")
            refusal = JSONResponse({"code": problem.code, "message": problem.message}, status_code=problem.status)
            return await refusal(scope, receive, send)
        body, sent = b"".join(chunks), False

        async def replay() -> Message:
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay, send)


def db(request: Request) -> Platform:
    platform: Platform = request.app.state.platform
    return platform


def client_place(request: Request) -> str:
    """The console tells where the person is. Nobody else can reach this address in the Docker network."""
    return request.headers.get("x-client-address", "")[:64] or (request.client.host if request.client else "")


def session_token(request: Request) -> str:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise Problem(401, "unauthorized", "Sign in first.")
    return token.strip()


def current_user(request: Request, token: Annotated[str, Depends(session_token)]) -> dict[str, Any]:
    user = db(request).session_user(token)
    if user is None:
        raise Problem(401, "unauthorized", "Your session has ended. Sign in again.")
    return user


User = Annotated[dict[str, Any], Depends(current_user)]


def store_of(request: Request, user: dict[str, Any], store_id: int, roles: tuple[str, ...]) -> dict[str, Any]:
    store = db(request).store_for_user(user["id"], store_id)
    if store is None:  # not a member: indistinguishable from a store that does not exist
        raise Problem(404, "not_found", "Store not found.")
    if store["role"] not in roles:
        raise Problem(403, "forbidden", "Your role cannot do this in this store.")
    # After the plan has ended people can still read and delete, but add nothing new.
    if request.method not in ("GET", "HEAD", "DELETE"):
        plans.require_active(store)
    return store


def catalog_owner(store_id: StoreId, request: Request) -> dict:
    """The WordPress connector signs in with its store's key. Everyone else needs a session."""
    supplied = request.headers.get("x-agentready-catalog")
    if supplied is None:
        return current_user(request, session_token(request))
    # Older single-store set-up from the environment. New stores use a key created in the console.
    owner = os.getenv("AR_CATALOG_OWNER_ID", "")
    secret = os.getenv("AR_CATALOG_KEY", "")
    if (os.getenv("AR_CATALOG_STORE_ID") == str(store_id) and owner.isascii()
            and owner.isdecimal() and len(owner) <= 19 and 0 < int(owner) <= MAX_ID
            and len(secret.strip()) >= 32 and hmac.compare_digest(secret.encode(), supplied.encode())):
        return {"id": int(owner)}
    user_id = db(request).connector_user(store_id, supplied)
    if user_id is None:
        raise Problem(401, "unauthorized", "Invalid catalog credentials.")
    return {"id": user_id}


Connector = Annotated[dict[str, Any], Depends(catalog_owner)]
