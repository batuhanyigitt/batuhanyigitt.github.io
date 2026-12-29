"""The WordPress plugin speaks Polish: every text is translated and the compiled file is current."""

from __future__ import annotations

import gettext
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "woo" / "agentready-connector"
sys.path.insert(0, str(ROOT / "scripts"))

from build_translations import compile_mo, read_po  # noqa: E402

PO = PLUGIN / "languages" / "agentready-connector-pl_PL.po"
SOURCE = (PLUGIN / "agentready-connector.php").read_text(encoding="utf-8")
TEXTS = set(re.findall(r"(?:__|_e)\( '((?:[^'\\]|\\.)*)', 'agentready-connector'", SOURCE))
PLACEHOLDER = re.compile(r"%(?:\d\$)?[sd]")


def test_every_plugin_text_has_a_polish_text():
    description = re.search(r"\* Description: (.+)", SOURCE)[1]
    assert len(TEXTS) > 50
    assert TEXTS | {description} == set(read_po(PO)) - {""}


@pytest.mark.parametrize(("english", "polish"), [item for item in read_po(PO).items() if item[0]])
def test_placeholders_match(english, polish):
    assert sorted(PLACEHOLDER.findall(english)) == sorted(PLACEHOLDER.findall(polish))


def test_the_compiled_file_is_current():
    compiled = PO.with_suffix(".mo").read_bytes()
    assert compiled == compile_mo(read_po(PO)), "run: python scripts/build_translations.py"
    with PO.with_suffix(".mo").open("rb") as handle:
        assert gettext.GNUTranslations(handle).gettext("Send now") == "Wyślij teraz"
