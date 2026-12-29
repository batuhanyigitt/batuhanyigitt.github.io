"""Bounded, unauthenticated storefront GET requests."""
import asyncio
import ssl
from urllib.parse import urljoin

import h11

from .policy import Blocked, destination

MAX_BYTES = 2_000_000
TIMEOUT = 20
REDIRECTS = {301, 302, 303, 307, 308}


async def _request(host, ip, path):
    conn = h11.Connection(h11.CLIENT)
    request = h11.Request(method="GET", target=path.encode("ascii"),
                          headers=[("Host", host), ("Connection", "close")])
    reader, writer = await asyncio.open_connection(
        ip, 443, ssl=ssl.create_default_context(), server_hostname=host
    )
    try:
        writer.write(conn.send(request) + conn.send(h11.EndOfMessage()))
        await writer.drain()
        body = bytearray()
        while True:
            event = conn.next_event()
            if event is h11.NEED_DATA:
                conn.receive_data(await reader.read(16384))
            elif isinstance(event, h11.Response):
                status = event.status_code
                if status in REDIRECTS:
                    locations = [v for k, v in event.headers if k == b"location"]
                    if len(locations) != 1 or not locations[0]:
                        raise Blocked("Expected one redirect target")
                    return status, locations[0].decode("ascii"), b""
            elif isinstance(event, h11.Data):
                if len(body) + len(event.data) > MAX_BYTES:
                    raise Blocked("Response too large")
                body.extend(event.data)
            elif isinstance(event, h11.EndOfMessage):
                return status, None, bytes(body)
            elif not isinstance(event, h11.InformationalResponse):
                raise Blocked("Unexpected HTTP state")
    finally:
        writer.transport.abort()


async def fetch(url: str, *, follow_redirects: bool = True) -> tuple[int, bytes]:
    """Return HTTP status and raw body within one deadline across all hops."""
    async with asyncio.timeout(TIMEOUT):
        for hop in range(6):
            status, location, body = await _request(*await destination(url))
            if location is None or not follow_redirects:
                return status, body
            if hop == 5:
                raise Blocked("Too many redirects")
            url = urljoin(url, location)


async def read_public(url: str) -> tuple[str, bytes]:
    """Read one authorized URL without following redirects or exposing errors."""
    try:
        status, body = await fetch(url, follow_redirects=False)
    except TimeoutError:
        return "timeout", b""
    except (OSError, h11.ProtocolError):
        return "network_error", b""
    except ValueError:
        return "blocked_or_invalid_url", b""
    return ("ok", body) if status == 200 else (f"http_{status}", b"")
