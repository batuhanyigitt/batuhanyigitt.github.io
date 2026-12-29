"""Understand a report question in English, Polish, German or Turkish and answer it from calculated figures.

Only the server's own question text and the language code may reach a model, never what the person typed.
"""
# ruff: noqa: E501 - one answer per line
from __future__ import annotations

import re
import unicodedata

REVENUE = "What is the revenue?"
CONTRIBUTION = "What is the contribution?"
SCENARIO = "What happens to contribution after the discount?"
STOCK = "How many items have low stock?"
LOSS = "What is the total loss?"
WORST_ORDER = "Which order lost the most?"
FIRST_OUT = "Which item will run out first?"
RETURNING = "How many customers returned?"
DISCOUNT_COST = "What does this discount cost?"
LOCAL_ONLY = {WORST_ORDER, FIRST_OUT}  # these answers name an order or a product

# The only report figures a model may see.
METRICS = ("orders", "revenue", "contribution", "scenario", "discount", "loss", "negative", "buyers", "repeat",
           "mismatches", "low", "skuCount")
LANGUAGES = {"en": "English", "pl": "Polish", "de": "German", "tr": "Turkish"}

# Word beginnings without accents: "stokta", "zararım", "przychodu" and "Umsätze" all match.
TOPICS = {
    "discount": "discount scenario coupon indirim senaryo kupon kampanya rabat rabac znizk przecen promocj kod nachlass gutschein aktion",
    "cost": "cost maliyet kaca kosztuj koszt kostet kosten",
    "revenue": "revenue sales turnover ciro gelir hasilat satis przychod obrot utarg sprzedaz umsatz umsaetz erlos einnahm",
    "contribution": "contribution profit margin katki kazanc marj zysk marz zarob gewinn marge deckungsbeitrag verdien",
    "stock": "stock inventory stok envanter zapas magazyn lager bestand",
    "loss": "loss lose losing lost zarar kayb kayip strat strac verlust verlier verlor",
    "order": "order siparis zamowien bestellung",
    "out": "tuken bitecek biter bitiyor skoncz koncz wyczerp ausgeh ausverkauf runout",
    "customer": "customer buyer client musteri alici klient kund kaufer",
    "delivery": "deliver parcel kargo teslim kurye paczk dostaw przesylk liefer paket",
    "again": "return repeat again geri tekrar sadik wrac wroc powrac ponown stal wieder stamm erneut zuruck",
}
STEMS = {topic: tuple(words.split()) for topic, words in TOPICS.items()}
PROFIT_TR = re.compile(r"kar(im|imiz|i|in|li|lilik|liligim)?")  # not "kargo"
LANGUAGE_WORDS = {
    "tr": "ne kadar hangi kac nasil var mi olur icin en cok benim musteri siparis sonra",
    "pl": "ile jaki jaka jakie ktore ktory co czy mam wynosi po sie jest moj moja klientow zamowienie najwiecej",
    "de": "wie hoch viel viele ist der die das welche welcher welches was nach mein meine habe ich kunden bestellung geht",
    "en": "what which how many much is the after my did does will happens lost",
}
LETTERS = {"tr": "ğışĞİŞ", "pl": "ąćęłńśźżĄĆĘŁŃŚŹŻ", "de": "äßÄ"}

TEXT = {
    REVENUE: {"en": "Revenue: {revenue} from {orders} orders.", "pl": "Przychód: {revenue}, liczba zamówień: {orders}.",
              "de": "Umsatz: {revenue} aus {orders} Bestellungen.", "tr": "Ciro: {revenue}, {orders} siparişten."},
    CONTRIBUTION: {"en": "Contribution after goods and shipping: {contribution}.",
                   "pl": "Marża po kosztach towaru i wysyłki: {contribution}.",
                   "de": "Deckungsbeitrag nach Ware und Versand: {contribution}.",
                   "tr": "Ürün ve kargo maliyetinden sonra kalan: {contribution}."},
    SCENARIO: {"en": "After a {discount}% discount: {scenario}. Now: {contribution}. Same volume and costs assumed.",
               "pl": "Po rabacie {discount}%: {scenario}. Teraz: {contribution}. Przy tej samej sprzedaży i kosztach.",
               "de": "Nach {discount}% Rabatt: {scenario}. Jetzt: {contribution}. Bei gleicher Menge und gleichen Kosten.",
               "tr": "%{discount} indirimden sonra: {scenario}. Şu an: {contribution}. Satış adedi ve maliyet aynı kalırsa."},
    STOCK: {"en": "Products with seven days of stock or less: {low} of {skuCount}.",
            "pl": "Produkty z zapasem na siedem dni lub mniej: {low} z {skuCount}.",
            "de": "Produkte mit höchstens sieben Tagen Bestand: {low} von {skuCount}.",
            "tr": "Stoğu yedi gün veya daha az yetecek ürün: {skuCount} üründen {low} tanesi."},
    LOSS: {"en": "Total loss on {negative} orders: {loss}.", "pl": "Łączna strata: {loss}, liczba zamówień ze stratą: {negative}.",
           "de": "Gesamtverlust: {loss} bei {negative} Bestellungen.", "tr": "Toplam zarar: {loss}, zarar eden sipariş: {negative}."},
    WORST_ORDER: {"en": "{worst_order} lost the most: {worst_loss}.", "pl": "Największa strata: {worst_order}, {worst_loss}.",
                  "de": "Größter Verlust: {worst_order}, {worst_loss}.", "tr": "En çok zarar eden sipariş: {worst_order}, {worst_loss}."},
    FIRST_OUT: {"en": "{first_out} runs out first, in about {first_out_days} days.",
                "pl": "Najszybciej skończy się {first_out}, za około {first_out_days} dni.",
                "de": "Zuerst geht {first_out} aus, in etwa {first_out_days} Tagen.",
                "tr": "İlk bitecek ürün: {first_out}, yaklaşık {first_out_days} gün sonra."},
    RETURNING: {"en": "{repeat} of {buyers} customers ordered twice or more.", "pl": "Klienci z co najmniej dwoma zamówieniami: {repeat} z {buyers}.",
                "de": "Kunden mit mindestens zwei Bestellungen: {repeat} von {buyers}.",
                "tr": "İki veya daha fazla sipariş veren müşteri: {buyers} müşteriden {repeat} tanesi."},
    DISCOUNT_COST: {"en": "A {discount}% discount costs {discount_cost} at the same volume and costs.",
                    "pl": "Rabat {discount}% kosztuje {discount_cost} przy tej samej sprzedaży i kosztach.",
                    "de": "{discount}% Rabatt kosten {discount_cost} bei gleicher Menge und gleichen Kosten.",
                    "tr": "%{discount} indirimin maliyeti: {discount_cost}. Satış adedi ve maliyet aynı kalırsa."},
}
NO_LOSS = {"en": "No order lost money in this report.", "pl": "Żadne zamówienie w tym raporcie nie przyniosło straty.",
           "de": "Keine Bestellung in diesem Bericht brachte Verlust.", "tr": "Bu raporda zarar eden sipariş yok."}
HELP = {"en": "Ask about revenue, contribution, discounts, losses or stock for the whole report.",
        "pl": "Zapytaj o przychód, marżę, rabat, stratę lub zapasy w całym raporcie.",
        "de": "Fragen Sie nach Umsatz, Deckungsbeitrag, Rabatt, Verlust oder Bestand im ganzen Bericht.",
        "tr": "Raporun tamamı için ciro, kâr, indirim, zarar veya stok sorabilirsin."}


def plain(text: str) -> str:
    text = text.replace("İ", "i").replace("ı", "i").replace("ł", "l").replace("Ł", "l").casefold()
    return "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))


def language_of(question: str) -> str:
    words = re.findall(r"\w+", plain(question))
    scores = {code: sum(word in known.split() for word in words) + 2 * any(ch in question for ch in LETTERS.get(code, ""))
              for code, known in LANGUAGE_WORDS.items()}
    best = max(scores, key=lambda code: scores[code])
    return best if scores[best] else "en"


def understand(question: str) -> str | None:
    """The server's own wording of the question, or None when the report cannot answer it."""
    asked = plain(question.strip())
    for prompt in TEXT:
        if asked == plain(prompt):
            return prompt
    words = re.findall(r"\w+", asked)
    found = {topic for topic, stems in STEMS.items() if any(word.startswith(stems) for word in words)}
    if any(PROFIT_TR.fullmatch(word) for word in words):
        found.add("contribution")
    if "run" in words and "out" in words:
        found.add("out")
    if found == {"delivery", "revenue"}:  # "Kargo ne zaman gelir?": gelir is also the verb "comes"
        return None
    if {"customer", "again"} <= found:
        return RETURNING
    if {"order", "loss"} <= found:
        return WORST_ORDER
    if "out" in found:
        return FIRST_OUT
    if "discount" in found:
        return DISCOUNT_COST if "cost" in found else SCENARIO
    for topic, prompt in (("loss", LOSS), ("contribution", CONTRIBUTION), ("revenue", REVENUE), ("stock", STOCK)):
        if topic in found:
            return prompt
    return None


def answer(prompt: str | None, report: dict, language: str) -> str:
    if prompt is None:
        return HELP[language]
    facts = {**report, **report["facts"]}
    if prompt == WORST_ORDER and not facts["worst_order"]:
        return NO_LOSS[language]
    return TEXT[prompt][language].format(**{key: value for key, value in facts.items() if key != "facts"})
