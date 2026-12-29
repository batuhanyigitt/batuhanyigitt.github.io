"""Measure the offline answer mode (full-text search and quoted sentences) against the golden questions."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

import psycopg

from ..answers import UNKNOWN, extract
from ..corpus import Role
from ..retrieval import lexical_search, passages
from .golden import GoldenQuestion


@dataclass
class ExtractiveReport:
    answerable: int = 0
    fact_quoted: int = 0
    document_cited: int = 0
    abstain_expected: int = 0
    abstained: int = 0
    by_language: dict[str, list[int]] = field(default_factory=lambda: defaultdict(lambda: [0, 0]))

    def lines(self) -> list[str]:
        out = [
            f"answerable: {self.answerable}, key fact quoted {self.fact_quoted}, right document cited "
            f"{self.document_cited}",
            f"should abstain (not covered or not allowed): {self.abstain_expected}, abstained {self.abstained}",
        ]
        out += [f"  {language}: key fact quoted {done}/{total}" for language, (done, total) in
                sorted(self.by_language.items())]
        return out


def evaluate(conn: psycopg.Connection, questions: list[GoldenQuestion], k: int = 5) -> ExtractiveReport:
    report = ExtractiveReport()
    for question in questions:
        role = Role(question.role)
        ranked = lexical_search(conn, question.tenant, role, question.question, k)
        result = extract(question.language, question.question, passages(conn, question.tenant, role, ranked))
        if question.kind == "answerable":
            report.answerable += 1
            text = result.answer.lower()
            quoted = result.status != UNKNOWN and any(fact.lower() in text for fact in question.key_facts)
            cited = {chunk.split("#")[0] for claim in result.claims for chunk in claim.chunk_ids}
            report.fact_quoted += quoted
            report.document_cited += bool(cited & {quote.doc_id for quote in question.evidence})
            report.by_language[question.language][0] += quoted
            report.by_language[question.language][1] += 1
        else:
            report.abstain_expected += 1
            report.abstained += result.status == UNKNOWN
    return report
