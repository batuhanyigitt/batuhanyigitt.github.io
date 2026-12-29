"""A shop's own documents, loaded from a folder."""

from __future__ import annotations

from pathlib import Path

import pytest

from knowledgecore.corpus import AccessLevel
from knowledgecore.ingest import IngestError, MemoryStore
from knowledgecore.ingest.folder import folder_corpus, guess_language
from knowledgecore.ingest.pipeline import ingest_documents

RETURNS = "# Zwroty\n\n## Termin\n\nMasz 14 dni na zwrot towaru. Koszt przesyłki pokrywa klient.\n"


def write(root: Path, name: str, text: str = RETURNS) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_the_folder_decides_who_may_read_a_document(tmp_path: Path) -> None:
    write(tmp_path, "public/Regulamin zwrotów.md")
    write(tmp_path, "support/faq.txt", "How to answer the customer and what is not allowed.")
    write(tmp_path, "internal/marże.md", "Marże na kawę i herbatę.")
    corpus = folder_corpus(tmp_path, "store-4", "Kawa")
    assert {doc.id: (doc.access_level, doc.language, doc.title) for doc in corpus.documents} == {
        "store-4-regulamin-zwrotow": (AccessLevel.PUBLIC, "pl", "Zwroty"),
        "store-4-faq": (AccessLevel.SUPPORT_AGENT, "en", "faq"),
        "store-4-marze": (AccessLevel.INTERNAL, "pl", "marże"),
    }
    store = MemoryStore()
    assert ingest_documents(corpus, store).added == 3
    assert ingest_documents(folder_corpus(tmp_path, "store-4", "Kawa"), store).unchanged == 3
    (tmp_path / "support/faq.txt").unlink()
    assert ingest_documents(folder_corpus(tmp_path, "store-4", "Kawa"), store).removed == 1


@pytest.mark.parametrize(("name", "text", "reason"), [
    ("regulamin.md", RETURNS, "put it into public, support or internal"),
    ("other/regulamin.md", RETURNS, "put it into public, support or internal"),
    ("public/regulamin.docx", RETURNS, "save it as PDF or text"),
    ("public/pusty.txt", "  \n", "no text found"),
    ("public/zepsuty.pdf", "not a pdf", "cannot read this file"),
])
def test_a_file_that_cannot_be_used_is_named(tmp_path: Path, name: str, text: str, reason: str) -> None:
    write(tmp_path, name, text)
    with pytest.raises(IngestError, match=reason) as error:
        folder_corpus(tmp_path, "store-4", "Kawa")
    assert name.rsplit("/", 1)[-1] in str(error.value)


def test_two_files_with_one_name_are_refused(tmp_path: Path) -> None:
    write(tmp_path, "public/zwroty.md")
    write(tmp_path, "support/Zwroty.txt")
    with pytest.raises(IngestError, match="nearly the same name"):
        folder_corpus(tmp_path, "store-4", "Kawa")


@pytest.mark.parametrize(("text", "language"), [
    (RETURNS, "pl"), ("Die Rückgabe ist innerhalb von 14 Tagen möglich und kostenlos.", "de"),
    ("İade süresi 14 gündür ve kargo ücreti müşteriye aittir.", "tr"),
    ("You have 14 days to return the item.", "en"), ("12345", "en"),
])
def test_language(text: str, language: str) -> None:
    assert guess_language(text) == language
