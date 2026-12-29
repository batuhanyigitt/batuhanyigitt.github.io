"""What a customer installs: the WordPress plugin as one zip. Nothing else of this product leaves the server."""

from __future__ import annotations

import io
import re
import zipfile
from functools import cache
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[3] / "commerceflow-ai" / "woo" / "agentready-connector"
# Only these can be in the zip, whatever else lies in the folder.
ALLOWED = re.compile(r"agentready-connector\.php|uninstall\.php|LICENSE\.txt|readme\.txt"
                     r"|languages/agentready-connector-[a-z]{2}_[A-Z]{2}\.(mo|po)")


def files(source: Path = SOURCE) -> dict[str, bytes]:
    found = {path.relative_to(source).as_posix(): path for path in sorted(source.rglob("*")) if path.is_file()}
    return {name: path.read_bytes() for name, path in found.items() if ALLOWED.fullmatch(name)}


@cache
def plugin() -> tuple[str, bytes] | None:
    """The version and the zip, the same bytes for the same files. None when this installation has no plugin."""
    content = files()
    main = content.get("agentready-connector.php")
    version = re.search(rb"^ \* Version: ([0-9.]+)$", main, re.M) if main else None
    if not version:
        return None
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as package:
        for name, body in content.items():
            package.writestr(zipfile.ZipInfo(f"agentready-connector/{name}", (2026, 1, 1, 0, 0, 0)), body,
                             zipfile.ZIP_DEFLATED)
    return version[1].decode(), out.getvalue()
