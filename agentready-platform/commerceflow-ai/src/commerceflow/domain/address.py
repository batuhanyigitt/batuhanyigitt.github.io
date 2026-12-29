"""Can a parcel reach this address, and does the name look typed by a person? No network, no AI.

Postcodes and towns come from GeoNames (https://www.geonames.org, CC BY 4.0), see `scripts/build_places.py`. A finding
is a reason to look, not a proof: a new street or a rare name may be real, so the order waits for a person instead of
being refused. The reasons never repeat what the customer typed.
"""

from __future__ import annotations

import gzip
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from commerceflow.domain.models import DeliveryAddress

PLACES = Path(__file__).parent / "places"
COUNTRIES = frozenset({"PL", "DE", "CZ", "SK", "AT"})  # countries with a list of postcodes and towns
FORMATS = {
    "PL": r"\d{2}-\d{3}", "DE": r"\d{5}", "CZ": r"\d{3} \d{2}", "SK": r"\d{3} \d{2}", "AT": r"\d{4}",
    "NL": r"\d{4} ?[A-Z]{2}",
    "FR": r"\d{5}", "IT": r"\d{5}", "ES": r"\d{5}", "BE": r"\d{4}", "DK": r"\d{4}", "SE": r"\d{3} ?\d{2}",
    "HU": r"\d{4}",
    "LT": r"(LT-)?\d{5}", "TR": r"\d{5}", "RO": r"\d{6}", "PT": r"\d{4}-\d{3}", "FI": r"\d{5}",
}
HOUSE_NUMBER = frozenset({"PL", "DE", "CZ", "SK", "AT", "NL", "IT", "ES", "HU", "LT"})
IN_ENGLISH = {
    "PL": {"warsaw": "warszawa", "cracow": "krakow", "danzig": "gdansk"}, "AT": {"vienna": "wien"},
    "CZ": {"prague": "praha"},
    "DE": {"munich": "munchen", "cologne": "koln", "nuremberg": "nurnberg", "hanover": "hannover"},
}
LETTERS = str.maketrans({"ł": "l", "Ł": "l", "ß": "ss", "ø": "o", "Ø": "o", "đ": "d", "Đ": "d", "ı": "i", "æ": "ae",
                         "œ": "oe"})
KEY_ROWS = ("asdfghjkl", "zxcvbnm", "qwertyuiop", "qwertzuiop")
KEY_WORDS = frozenset({"asd", "sdf", "dfg", "fgh", "qwe", "zxc", "xyz", "abc", "aaa", "xxx", "test", "teste", "deneme",
                       "qwert"})
ALPHABET = "abcdefghijklmnopqrstuvwxyz"
REAL = frozenset({"konstytucji", "dywizjonu"})  # common street words that fit no language in the table
# How well a word fits the language it fits best, as an average log2 chance of its next letter. Of 6,900 real names that
# the table had not seen, 0.12% were below this line; of words typed at random with seven letters, 90% were.
RARE = -4.6


def plain(text: str) -> str:
    """Lower case, without accents and punctuation."""
    text = unicodedata.normalize("NFKD", text.translate(LETTERS).lower())
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


@lru_cache(maxsize=1)
def _languages() -> list[list[float]]:
    """For each language: the chance of a letter (or the end) after another letter (or the start)."""
    return json.loads((PLACES / "letters.json").read_text(encoding="ascii"))


def _fits(word: str) -> float:
    path = [0, *(ALPHABET.index(letter) + 1 for letter in word)]
    steps = [27 * here + after for here, after in zip(path, [*(at - 1 for at in path[1:]), 26], strict=True)]
    return max(sum(table[step] for step in steps) / len(steps) for table in _languages())


@lru_cache(maxsize=8)
def _places(country: str) -> tuple[dict[str, frozenset[str]], dict[str, frozenset[str]]]:
    """Towns of each postcode, and the postal regions (first two digits) of each town."""
    codes: dict[str, frozenset[str]] = {}
    regions: dict[str, set[str]] = {}
    with gzip.open(PLACES / f"{country}.txt.gz", "rt", encoding="ascii") as lines:
        for line in lines:
            code, towns = line.rstrip("\n").split("\t")
            codes[code] = frozenset(towns.split(";"))
            for town in codes[code]:
                regions.setdefault(town, set()).add(code[:2])
                regions.setdefault(town.split(" ")[0], set()).add(code[:2])
    return codes, {town: frozenset(found) for town, found in regions.items()}


def looks_random(word: str) -> bool:
    """A word like "asdf", "dfgdfg" or "xkjhs". Short words and numbers are never random."""
    word = plain(word).replace(" ", "")
    if not word.isalpha():
        return False
    if word in KEY_WORDS:
        return True
    if len(word) < 4:
        return False
    if word in REAL or re.fullmatch(r"[ivx]+|m[uv]dr|judr|phdr|rndr", word):  # Roman numbers and Czech titles
        return False
    if re.search(r"(.)\1\1|(..)\2\2", word):
        return True
    length = 5 if any(run in word for run in ("wert", "erty", "tyui", "uiop", "poiu")) else 4
    for row in KEY_ROWS:
        for line in (row, row[::-1]):
            if any(line[at:at + length] in word for at in range(len(line) - length + 1)):
                return True
    return not re.search(r"[aeiouy]", word) or _fits(word) < RARE


def _one_letter_off(town: str, known: dict[str, frozenset[str]]) -> frozenset[str]:
    """Regions of towns that differ by one typing mistake."""
    if len(town) < 5:
        return frozenset()
    found: set[str] = set()
    for at in range(len(town) + 1):
        head, tail = town[:at], town[at:]
        tries = [head + tail[1:], *(head + letter + rest for letter in ALPHABET for rest in (tail, tail[1:]))]
        if len(tail) > 1:
            tries.append(head + tail[1] + tail[0] + tail[2:])
        for guess in tries:
            found |= known.get(guess, frozenset())
    return frozenset(found)


def _town(country: str, code: str, city: str) -> str | None:
    regions = _places(country)[1]
    name = IN_ENGLISH.get(country, {}).get(city, city)
    if country in ("DE", "AT"):
        name = re.sub(r"(a|o|u)e", r"\1", name) if name not in regions else name
    here = regions.get(name) or regions.get(name.split(" ")[0]) or _one_letter_off(name, regions)
    if not here:
        return "town_unknown"
    return None if code[:2] in here else "town_postcode"


def check_address(address: DeliveryAddress) -> list[str]:
    """Reasons to look at the address, in the order a person would check them."""
    country, street, city = address.country.upper(), plain(address.street), plain(address.city)
    if not street or not city or (not address.postcode.strip() and country in FORMATS):
        return ["address_missing"]
    found = []
    code = address.postcode.strip().upper()
    if country in ("PL",) and re.fullmatch(r"\d{5}", code):
        code = f"{code[:2]}-{code[2:]}"
    if country in ("CZ", "SK") and re.fullmatch(r"\d{5}", code):
        code = f"{code[:3]} {code[3:]}"
    if country in FORMATS and not re.fullmatch(FORMATS[country], code):
        found.append("postcode_format")
    if country in COUNTRIES:
        town = _town(country, code, city)
        # A post office or a large company has its own postcode, which is on no list: the region of the town is enough.
        if not found and town and code not in _places(country)[0]:
            found.append("postcode_unknown")
    else:
        town = "town_unknown" if any(map(looks_random, city.split())) else None
    if town == "town_unknown" or (town and not found):
        found.append(town)
    if country in HOUSE_NUMBER and not re.search(r"\d", street):
        found.append("no_house_number")
    if not re.search(r"[a-z]{2}", street) or any(looks_random(word) for word in street.split()):
        found.append("street_random")
    return found


def check_name(name: str) -> list[str]:
    words = plain(name).split()
    if len("".join(words)) < 3 or re.search(r"\d", name) or any(looks_random(word) for word in words):
        return ["name_random"]
    return []
