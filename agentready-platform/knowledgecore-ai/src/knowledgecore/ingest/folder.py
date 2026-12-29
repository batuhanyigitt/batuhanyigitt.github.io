"""A real shop's documents: a folder with public/, support/ and internal/ instead of a manifest.

public/ may reach customers, support/ is for the support team, internal/ for owners and operators. A document
outside these three folders is refused, so nobody publishes an internal file by accident.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from ..corpus import AccessLevel, Corpus, DocFormat, Document, Tenant, canary_for
from .pipeline import IngestError

LEVELS = {"public": AccessLevel.PUBLIC, "support": AccessLevel.SUPPORT_AGENT, "internal": AccessLevel.INTERNAL}
FORMATS = {".md": DocFormat.MARKDOWN, ".txt": DocFormat.MARKDOWN, ".pdf": DocFormat.PDF}
MAX_FILES, MAX_BYTES = 200, 20_000_000
# Letters only one of the languages uses, then its most common short words.
LETTERS = {"pl": "ąćęłńśźż", "de": "äß", "tr": "ğış"}
WORDS = {"pl": {"i", "w", "na", "nie", "jest", "od", "zwrot"}, "de": {"und", "der", "die", "das", "nicht", "ist"},
         "tr": {"ve", "bir", "ile", "için", "olarak", "iade"}, "en": {"the", "and", "of", "to", "is", "not"}}


@dataclass(frozen=True)
class FolderCorpus(Corpus):
    files: dict[str, Path]

    def path(self, doc: Document) -> Path:
        return self.files[doc.id]


def guess_language(text: str) -> str:
    words = re.findall(r"\w+", text.lower())
    scores = {code: sum(word in common for word in words) for code, common in WORDS.items()}
    for code, letters in LETTERS.items():
        scores[code] += 3 * sum(any(letter in word for letter in letters) for word in words)
    return max(scores, key=lambda code: scores[code]) if any(scores.values()) else "en"


def _slug(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text.replace("ł", "l").replace("Ł", "L").replace("ı", "i"))
    return re.sub(r"[^a-z0-9]+", "-", plain.encode("ascii", "ignore").decode().lower()).strip("-")[:80]


def folder_corpus(folder: Path, tenant: str, name: str) -> FolderCorpus:
    if not folder.is_dir():
        raise IngestError(f"{folder} does not exist")
    documents: list[Document] = []
    files: dict[str, Path] = {}
    for path in sorted(item for item in folder.rglob("*") if item.is_file() and not item.name.startswith(".")):
        shown = path.relative_to(folder)
        if len(shown.parts) < 2 or shown.parts[0] not in LEVELS:
            raise IngestError(f"{shown}: put it into public, support or internal")
        if path.suffix.lower() not in FORMATS:
            raise IngestError(f"{shown}: save it as PDF or text (.pdf, .txt, .md)")
        if path.is_symlink() or path.stat().st_size > MAX_BYTES:
            raise IngestError(f"{shown}: use a normal file of up to 20 MB")
        level, form = LEVELS[shown.parts[0]], FORMATS[path.suffix.lower()]
        # Chunk ids are unique across all shops, so the shop is part of the document id.
        doc_id = f"{tenant}-{_slug('-'.join([*shown.parts[1:-1], path.stem])) or 'document'}"
        if doc_id in files:
            raise IngestError(f"{shown}: another file has nearly the same name, rename one of them")
        changed: date = datetime.fromtimestamp(path.stat().st_mtime, UTC).date()
        text = _text(path, form, shown)
        heading = re.search(r"^# +(.+)$", text, re.M) if form is DocFormat.MARKDOWN else None
        files[doc_id] = path
        documents.append(Document(
            id=doc_id, tenant=tenant, access_level=level, format=form,
            title=(heading[1].strip() if heading else path.stem)[:200],
            doc_type="policy", language=guess_language(text),
            version=changed.isoformat(), effective_date=changed,
            canary=None if level is AccessLevel.PUBLIC else canary_for(doc_id)))
    if len(documents) > MAX_FILES:
        raise IngestError(f"use at most {MAX_FILES} files")
    shop = Tenant(slug=tenant, name=name, country="", city="", timezone="", currencies=(), ships_to=(), languages=(),
                  categories=(), support_email="")
    return FolderCorpus(root=folder, tenants={tenant: shop}, documents=tuple(documents), files=files)


def _text(path: Path, form: DocFormat, shown: Path) -> str:
    try:
        if form is DocFormat.MARKDOWN:
            text = path.read_text(encoding="utf-8")
        else:
            from pypdf import PdfReader

            text = "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
    except Exception as exc:  # a broken file from a customer, in any way pypdf can fail
        raise IngestError(f"{shown}: cannot read this file") from exc
    if not text.strip():
        raise IngestError(f"{shown}: no text found. A scanned page needs text recognition first")
    return text
