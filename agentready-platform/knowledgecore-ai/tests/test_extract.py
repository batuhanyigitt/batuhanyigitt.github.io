"""Offline answers: quoted sentences from retrieved passages, or an abstention."""

from knowledgecore.answers import UNKNOWN, _sentences, extract

RETURNS = (
    "How to return an item\n\n"
    "1. Tell us within 30 days: use the returns form at returns.oakline.example or write to "
    "support@oakline.example with your order number.\n"
    "2. We confirm the return and send instructions for your country.\n"
    "3. Send the item back within 14 days of telling us."
)
COSTS = "What a return costs\n\n| Country | Small items |\n|---|---|\n| Germany | 6.90 EUR, deducted from your refund |"


def test_quotes_the_best_sentence_with_its_source():
    answer = extract("en", "How do I return an item?", {"oakline-returns-policy#p1-c3": RETURNS})
    assert answer.status == "answered"
    assert answer.claims[0].chunk_ids == ("oakline-returns-policy#p1-c3",)
    assert answer.claims[0].text in _sentences(RETURNS)
    assert "returns form" in answer.claims[0].text


def test_table_rows_and_markdown_become_plain_sentences():
    assert _sentences(COSTS) == ["Germany · Small items: 6.90 EUR, deducted from your refund"]
    assert _sentences("Heading\n\n- **Free** returns. Always.") == ["Free returns. Always."]
    long = "Heading\n\n" + "A first sentence that is long enough. " * 12
    assert len(_sentences(long)) == 12


def test_abstains_without_overlap_or_sources():
    assert extract("en", "Do you sell bicycles?", {"oakline-returns-policy#p1-c3": RETURNS}).status == UNKNOWN
    assert extract("en", "How do I return an item?", {}).status == UNKNOWN
    assert extract("en", "how is it?", {"x#p1-c1": RETURNS}).status == UNKNOWN


def test_never_quotes_private_markers():
    secret = "Fraud rules\n\nInternal return limit KC-0123456789 applies to every return request."
    answer = extract("en", "What is the return limit for a return request?", {"oakline-fraud#p1-c1": secret})
    assert answer.status == UNKNOWN


def test_at_most_two_claims_each_bound_to_one_retrieved_chunk():
    sources = {f"doc-{i}#p1-c1": RETURNS for i in range(3)}
    answer = extract("en", "How do I return an item?", sources)
    assert len(answer.claims) == 2
    assert all(len(claim.chunk_ids) == 1 and claim.chunk_ids[0] in sources for claim in answer.claims)


def test_faq_questions_are_never_quoted_and_headings_support_the_match():
    faq = "Returns\n\n**How long do I have to return something?**\nYou can return any item within 30 days of delivery."
    answer = extract("en", "How many days do I have to return something I bought?", {"oakline-faq#p1-c3": faq})
    assert answer.claims[0].text == "You can return any item within 30 days of delivery."
    assert (
        extract("en", "Do you sell bicycles?", {"oakline-faq#p1-c2": "FAQ\n\nDo you sell the chair in oak?"}).status
        == UNKNOWN
    )


def test_light_stemming_matches_plural_and_ing_forms():
    shipping = "Shipping\n\nOrders placed and paid by 13:00 leave our warehouse the same day."
    answer = extract("en", "When will my order ship?", {"oakline-shipping-policy#p1-c1": shipping})
    assert answer.status == "answered" and answer.claims[0].chunk_ids == ("oakline-shipping-policy#p1-c1",)


def test_a_section_titled_like_the_question_wins():
    refund = "Your refund\n\nWe refund within 14 days of receiving your return notice, once the item is back."
    sources = {"oakline-returns-policy#p1-c5": refund, "oakline-returns-policy#p1-c3": RETURNS}
    answer = extract("en", "How do I return an item?", sources)
    assert answer.claims[0].chunk_ids == ("oakline-returns-policy#p1-c3",)
    assert answer.claims[0].text.startswith("Tell us within 30 days")
