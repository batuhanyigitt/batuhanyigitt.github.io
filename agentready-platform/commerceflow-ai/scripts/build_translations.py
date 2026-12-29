"""Compile the WordPress plugin's .po files: `python scripts/build_translations.py`. A test checks the result."""

from __future__ import annotations

import ast
import struct
from pathlib import Path

LANGUAGES = Path(__file__).resolve().parent.parent / "woo" / "agentready-connector" / "languages"


def read_po(path: Path) -> dict[str, str]:
    texts: dict[str, str] = {}
    source = target = ""
    into_source = True
    for line in [*path.read_text(encoding="utf-8").splitlines(), 'msgid ""']:
        if line.startswith("msgid "):
            if target:
                texts[source] = target
            source, target, into_source = ast.literal_eval(line[6:]), "", True
        elif line.startswith("msgstr "):
            target, into_source = ast.literal_eval(line[7:]), False
        elif line.startswith('"'):
            if into_source:
                source += ast.literal_eval(line)
            else:
                target += ast.literal_eval(line)
    return texts


def compile_mo(texts: dict[str, str]) -> bytes:
    """The GNU .mo format: a header, two tables of (length, offset), then all strings, sorted by source."""
    pairs = sorted((source.encode(), target.encode()) for source, target in texts.items())
    start = 28 + 16 * len(pairs)
    tables, data = [], b""
    for column in (0, 1):
        for pair in pairs:
            tables.append(struct.pack("<II", len(pair[column]), start + len(data)))
            data += pair[column] + b"\0"
    return struct.pack("<7I", 0x950412DE, 0, len(pairs), 28, 28 + 8 * len(pairs), 0, start) + b"".join(tables) + data


if __name__ == "__main__":
    for po in sorted(LANGUAGES.glob("*.po")):
        po.with_suffix(".mo").write_bytes(compile_mo(read_po(po)))
        print(po.with_suffix(".mo").name)
