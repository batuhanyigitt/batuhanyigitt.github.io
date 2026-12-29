"""Report questions in four languages. Every number comes from the report, never from a model."""
import pytest

from agentready_gateway import chat
from agentready_gateway.insights import InsightInput, analyze

DATA = """order,buyer,sku,units,stock,subtotal,cost,shipping,quoted,charged
O-1,B1,KAWA,2,1,50,20,5,55,55
O-2,B1,KUBEK,1,90,50,70,5,55,55"""


@pytest.fixture
def report():
    return analyze(InsightInput(data=DATA, discount=10), "PLN")


@pytest.mark.parametrize(("question", "language", "prompt"), [
    ("Cirom ne kadar?", "tr", chat.REVENUE),
    ("Stokta ne kaldı?", "tr", chat.STOCK),
    ("İndirimden sonra kârım ne olur?", "tr", chat.SCENARIO),
    ("Zararım ne kadar?", "tr", chat.LOSS),
    ("Hangi sipariş en çok zarar ettirdi?", "tr", chat.WORST_ORDER),
    ("Kaç müşteri tekrar geldi?", "tr", chat.RETURNING),
    ("Bu indirimin maliyeti nedir, kaç para?", "tr", chat.DISCOUNT_COST),
    ("Kargo ne zaman gelir?", "tr", None),
    ("Jaki mam przychód?", "pl", chat.REVENUE),
    ("Ile wynosi marża po rabacie?", "pl", chat.SCENARIO),
    ("Jaka jest marża?", "pl", chat.CONTRIBUTION),
    ("Które produkty się kończą?", "pl", chat.FIRST_OUT),
    ("Ilu klientów wróciło?", "pl", chat.RETURNING),
    ("Które zamówienie przyniosło największą stratę?", "pl", chat.WORST_ORDER),
    ("Wie hoch ist der Umsatz?", "de", chat.REVENUE),
    ("Was kostet dieser Rabatt?", "de", chat.DISCOUNT_COST),
    ("Welche Bestellung brachte den größten Verlust?", "de", chat.WORST_ORDER),
    ("Welches Produkt geht zuerst aus? Ist etwas ausverkauft?", "de", chat.FIRST_OUT),
    ("What is my profit?", "en", chat.CONTRIBUTION),
    ("Which item will run out first?", "en", chat.FIRST_OUT),
    ("Tell me a joke", "en", None),
])
def test_questions_are_understood_and_answered_in_their_language(report, question, language, prompt):
    assert (chat.language_of(question), chat.understand(question)) == (language, prompt)
    assert "{" not in chat.answer(prompt, report, language)


def test_answers_hold_the_report_figures(report):
    assert chat.answer(chat.REVENUE, report, "pl") == "Przychód: 110.00 PLN, liczba zamówień: 2."
    assert chat.answer(chat.WORST_ORDER, report, "tr") == "En çok zarar eden sipariş: O-2, 20.00 PLN."
    assert chat.answer(chat.FIRST_OUT, report, "de") == "Zuerst geht KAWA aus, in etwa 15.0 Tagen."
    calm = analyze(InsightInput(data=DATA.rsplit("\n", 1)[0], discount=10), "PLN")
    assert chat.answer(chat.WORST_ORDER, calm, "en") == "No order lost money in this report."


def test_every_question_has_every_language():
    assert all(set(texts) == set(chat.LANGUAGES) for texts in [*chat.TEXT.values(), chat.NO_LOSS, chat.HELP])
