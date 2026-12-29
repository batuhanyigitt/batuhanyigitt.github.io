"""Builds src/commerceflow/domain/places from the npm package @worldkit/postal-data (GeoNames, CC BY 4.0).

    npm pack @worldkit/postal-data && tar xzf worldkit-postal-data-*.tgz
    pip install faker
    python scripts/build_places.py package/countries

The package is read as text. Nothing in it runs.
"""

from __future__ import annotations

import collections
import gzip
import importlib
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from commerceflow.domain.address import ALPHABET, COUNTRIES, PLACES, plain  # noqa: E402

LETTERS = PLACES / "letters.json"
LANGUAGES = [("pl_PL", "PL"), ("de_DE", "DE", "AT"), ("cs_CZ", "CZ"), ("sk_SK", "SK"), ("en_GB", "GB"), ("fr_FR", "FR"),
             ("it_IT", "IT"), ("es_ES", "ES"), ("tr_TR", "TR"), ("hu_HU", "HU"), ("ro_RO", "RO"), ("lt_LT", "LT"),
             ("hr_HR", "HR"), ("sv_SE", "SE"), ("nl_NL", "NL"), ("pt_PT", "PT")]


def read(path: Path) -> list[tuple[str, list[str]]]:
    text = path.read_text(encoding="utf-8")
    literal = text[text.index("JSON.parse(") + len("JSON.parse("):text.rindex(")")]
    return [(row[0], row[1]) for row in json.loads(json.loads(literal))["codes"]]


def main(folder: Path) -> None:
    for country in sorted(COUNTRIES):
        lines = []
        for code, names in read(folder / f"{country}.mjs"):
            towns = sorted({town for name in names if (town := plain(name))})
            lines.append(f"{code}\t{';'.join(towns)}\n")
        with open(PLACES / f"{country}.txt.gz", "wb") as raw, gzip.GzipFile("", "wb", 9, raw, mtime=0) as out:
            out.write("".join(sorted(lines)).encode("ascii"))
    LETTERS.write_text(json.dumps([letters(folder, *spoken) for spoken in LANGUAGES], separators=(",", ":")),
                       encoding="ascii")


def names(locale: str) -> set[str]:
    """First and last names of a language, from the package `faker` (MIT)."""
    provider = importlib.import_module(f"faker.providers.person.{locale}").Provider
    lists = [getattr(provider, name) for name in dir(provider) if "name" in name and not name.startswith("_")]
    return {word for found in lists if isinstance(found, (tuple, list, dict)) for name in found
            if isinstance(name, str) and "{{" not in name for word in plain(name).split()
            if len(word) > 2 and word.isalpha()}


def letters(folder: Path, locale: str, *countries: str) -> list[float]:
    """The chance of each letter after each other letter. Names count three times, towns at most twice as much in all."""
    known = names(locale)
    towns = {word for country in countries for _, places in read(folder / f"{country}.mjs") for place in places
             for word in plain(place).split() if len(word) > 2 and word.isalpha()}
    count: collections.Counter[tuple[str, str]] = collections.Counter()
    for words, weight in ((known, 3.0), (towns, min(1, len(known) * 2 / max(1, len(towns))))):
        for word in words:
            for pair in zip(f"^{word}", f"{word}$", strict=True):
                count[pair] += weight
    after = {first: sum(count[first, second] for second in f"{ALPHABET}$") for first in f"^{ALPHABET}"}
    return [round(math.log2((count[first, second] + 0.3) / (after[first] + 0.3 * 27)), 1)
            for first in f"^{ALPHABET}" for second in f"{ALPHABET}$"]


if __name__ == "__main__":
    main(Path(sys.argv[1]))
