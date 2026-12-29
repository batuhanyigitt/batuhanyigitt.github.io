"""Resolve once per hop and return a numeric connection target."""
import asyncio
import re
import socket
from ipaddress import IPv4Address
from urllib.parse import urlsplit


class Blocked(ValueError):
    """The destination violates the storefront policy."""


async def destination(url):
    if not url.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise Blocked("Expected an ASCII URL without whitespace")
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme != "https" or parts.netloc.lower() not in (host, host + ":443"):
        raise Blocked("Only HTTPS on port 443 without credentials is supported")
    labels = host.split(".")
    if len(host) > 253 or not re.fullmatch("[a-z]{2,63}", labels[-1]) or len(labels) < 2:
        raise Blocked("Expected a fully qualified DNS name")
    if labels[-1] in {"localhost", "local", "internal", "home", "lan", "onion"}:
        raise Blocked("Local name")
    if any(not re.fullmatch("[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", s) for s in labels):
        raise Blocked("Invalid DNS label")
    records = await asyncio.get_running_loop().getaddrinfo(
        host + ".", 443, family=socket.AF_INET, type=socket.SOCK_STREAM
    )
    ips = [IPv4Address(row[4][0]) for row in records]
    if not ips or any(not ip.is_global or ip.is_multicast or ip.is_reserved
                      or str(ip) == "168.63.129.16" for ip in ips):
        raise Blocked("Non-public destination")
    path = (parts.path or "/") + ("?" + parts.query if parts.query else "")
    return host, str(ips[0]), path
