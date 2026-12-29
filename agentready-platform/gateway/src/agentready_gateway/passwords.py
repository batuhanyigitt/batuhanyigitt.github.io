"""Password hashing with scrypt from the standard library. No plaintext is ever stored or logged."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
from concurrent.futures import ThreadPoolExecutor

N, R, P = 2**15, 8, 1
MAXMEM = 64 * 1024 * 1024
MIN_LENGTH = 12


class WeakPassword(ValueError):
    pass


class Busy(RuntimeError):
    """Too many passwords are being checked at this moment."""


# One check needs 32 MB. Without a limit, a flood of sign-ins takes all memory of the server.
# The checks run in four threads of their own, because each thread that ran one keeps its memory.
_SLOTS = threading.BoundedSemaphore(4)
_THREADS = ThreadPoolExecutor(4, thread_name_prefix="password")
WAIT_S = 2.0


def _scrypt(password: str, *, salt: bytes, n: int, r: int, p: int, dklen: int) -> bytes:
    if not _SLOTS.acquire(timeout=WAIT_S):
        raise Busy
    try:
        return _THREADS.submit(hashlib.scrypt, password.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=MAXMEM,
                               dklen=dklen).result()
    finally:
        _SLOTS.release()


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def check_strength(password: str) -> None:
    if len(password) < MIN_LENGTH or len(password) > 256:
        raise WeakPassword(f"use {MIN_LENGTH} to 256 characters")
    if len(set(password)) < 5:
        raise WeakPassword("use more different characters")


def hash_password(password: str) -> str:
    check_strength(password)
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt=salt, n=N, r=R, p=P, dklen=32)
    return f"scrypt${N}${R}${P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(digest)
        actual = _scrypt(password, salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


# Spent on unknown e-mail addresses too, so a wrong address takes as long as a wrong password.
DUMMY_HASH = hash_password(secrets.token_urlsafe(24))


def generate_password() -> str:
    return secrets.token_urlsafe(18)
