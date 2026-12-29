"""Shop words in four languages: the same meaning, whatever the language of the question and of the document."""

import re

import pytest
from conftest import REPO

from knowledgecore.answers import UNKNOWN, extract
from knowledgecore.evals.golden import load_golden
from knowledgecore.vocabulary import meaning, search_groups


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        (("returns", "zurückzuschicken", "zwrotu", "iadesi"), "return"),
        (("delivery", "Versandkosten", "dostawy", "KARGO"), "shipping"),
        (("guaranteed", "Garantie", "gwarancję", "garantisi"), "warranty"),
        (("invoice", "Rechnung", "fakturę", "faturayı"), "invoice"),
    ],
)
def test_one_meaning_in_four_languages(words, expected):
    assert {meaning(word) for word in words} == {expected}


def test_a_word_no_shop_list_knows_stays_a_word():
    assert meaning("Gözcü") is None
    assert search_groups("Gözcü") == ["'gözcü':*"]
    assert search_groups("nasıl ve ne?") == []


def test_search_text_cannot_break_out_of_the_query():
    for group in search_groups("iade' | !() & \\\\ :* <-> ; DROP kargo ''"):
        assert re.fullmatch(r"'\w+':\*( \| '\w+':\*)*", group)


def test_the_words_of_an_faq_question_count_for_its_answer():
    faq = "Orders\n\n**Do you deliver to Switzerland?**\nNo. We deliver to Germany and Austria only."
    answer = extract("de", "Liefern Sie auch in die Schweiz?", {"faq#p1-c1": faq})
    assert answer.answer == "No. We deliver to Germany and Austria only."
    assert extract("de", "Verkaufen Sie Kletterseile?", {"faq#p1-c1": faq}).status == UNKNOWN


def test_every_quote_of_the_language_questions_is_in_its_document():
    texts = {path.stem: path.read_text("utf-8").replace("**", "") for path in (REPO / "corpus").rglob("*.md")}
    for question in load_golden(REPO / "evals/golden/languages.jsonl"):
        for quote in question.evidence:
            assert quote.quote in texts[quote.doc_id], question.id
