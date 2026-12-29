"""Hide personal data in a support message before it goes to a model outside this server.

The model still needs the problem itself, so the text stays and only identifying parts are replaced. Rules, not
AI: contacts, payment numbers, street addresses, postcodes with a town, and names (known customer, introductions,
greetings, sign-offs, common first names). No rule set finds every name. When something still looks personal,
`mask_message` returns None and the caller must keep the message on this server.
"""

# ruff: noqa: E501, SIM905 - patterns and word lists read better unbroken
from __future__ import annotations

import re
from collections.abc import Iterable

from commerceflow.llm.redact import EMAIL, scrub_free_text

_UP = "A-ZÀ-ÖØ-ÞĄĆĘŁŃÓŚŹŻÇĞİÖŞÜ"
_LOW = "a-zà-öø-ÿąćęłńóśźżçğıöşüß"
_WORD = rf"(?:[{_UP}]['’])?[{_UP}][{_LOW}]+(?:[-'’][{_UP}](?:[{_LOW}]+|\.))*"
_NAME = rf"{_WORD}(?:(?:\s+(?:van|von|de|der|den|zu|la))*\s+(?:[{_UP}]\.|{_WORD})){{0,2}}"
_ANY = rf"[{_UP}{_LOW}]+(?:[-'’][{_UP}{_LOW}]+)*"
_FLAT = r"(?:\s*(?:/|m\.?|lok\.?|apt\.?|flat)\s*\d+[a-zA-Z]?)?"

_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,3})?\b")
_CARD = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")
_LINK = re.compile(r"\b(?:https?://|www\.)\S+", re.I)
_HANDLE = re.compile(r"(?<![\w.])@[\w.]{3,}")

_STREETS = [
    # Polish: ul. Długa 5/3, os. Piastowskie 12 m. 4
    re.compile(rf"\b(?:ul|al|os|pl|ulica|ulicy|aleja|alei|osiedle|osiedlu|plac|placu)\b\.?[ \t]+(?:[\w.\-]+[ \t]+){{0,4}}?"
               rf"\d+\s?[a-zA-Z]?\b{_FLAT}", re.I),
    # German: Hauptstraße 5a, Berliner Str. 12, Am Alten Markt 3
    re.compile(rf"\b(?:{_WORD}[ \t-]+){{0,2}}[{_UP}{_LOW}-]*(?:straße|strasse|str\.|weg|platz|allee|gasse|ring|damm|ufer|markt)"
               rf"[ \t]*\d+\s?[a-z]?\b(?:/\d+)*", re.I),
    # Turkish: Atatürk Mah. Gül Sok. No: 5 Daire 3
    re.compile(rf"\b(?:{_ANY}[ \t]+){{1,3}}?(?:mahallesi|mah\b\.?|sokağı|sokak|sok\b\.?|sk\b\.?|caddesi|cad\b\.?|cd\b\.?|bulvarı|blv\b\.?)"
               r"(?:[ \t]*(?:no|kapı|daire|kat|d)?[ \t]*[:.]?[ \t]*\d+[a-zA-Z]?(?:/\d+)?)*", re.I),
    re.compile(r"\b(?:no|daire|kat|apt)[ \t]*[:.][ \t]*\d+[a-zA-Z]?(?:/\d+)?", re.I),
    # English: 12 Baker Street, Flat 3
    re.compile(r"\b(?:flat|studio|apartment|unit)[ \t]+\d+[a-zA-Z]?\b", re.I),
    re.compile(rf"\b\d+[a-zA-Z]?,?[ \t]+(?:{_WORD}[ \t]+){{1,3}}(?:Street|St|Road|Rd|Avenue|Ave|Lane|Ln|Drive|Dr|Court|Close|"
               r"Way|Square|Gardens|Place|Terrace|Crescent|Hill|Park|Grove|Row|Walk)\b\.?"),
]
_TOWN = rf"(?:[ \t,]+{_WORD}(?:[ \t-]+{_WORD})?(?:[ \t]*/[ \t]*{_WORD})?)?"
_POSTCODES = [
    re.compile(rf"\b\d{{2}}-\d{{3}}\b{_TOWN}"),
    re.compile(rf"\b\d{{5}}[ \t,]+{_WORD}(?:[ \t-]+{_WORD})?(?:[ \t]*/[ \t]*{_WORD})?"),
    re.compile(rf"\b[A-Z]{{1,2}}\d[A-Z\d]?\s?\d[A-Z]{{2}}\b{_TOWN}"),
]

_INTRO = re.compile(
    r"\b((?i:my name is|i am|i['’]m|this is|nazywam się|mam na imię|z tej strony|na nazwisko|ich heiße|mein name ist|"
    rf"hier ist|adım soyadım|benim adım|adım|ismim))\b(\s*[:,]?\s+)({_NAME})")
# After these words a lower-case name is still a name.
_INTRO_ANY_CASE = re.compile(
    rf"\b(my name is|nazywam się|mam na imię|ich heiße|mein name ist)\b(\s*[:,]?\s+)({_ANY}(?:\s+{_ANY})?)", re.I)
_TITLE = re.compile(rf"\b(Pani?|Pana|Panu|Panią|Herrn?|Frau|Mr|Mrs|Ms|Miss|Dr|Sayın|Sn)\b(\.?\s+)({_NAME})")
_TURKISH_TITLE = re.compile(rf"\b{_NAME}(\s+(?:Bey|Hanım|bey|hanım)\b)")
_SIGN_OFF = re.compile(
    r"\b((?:serdecznie\s+)?pozdrawiam(?:\s+serdecznie)?|z\s+poważaniem|z\s+góry\s+dziękuję|dziękuję|(?:best|kind|warm)?\s*regards|"
    r"sincerely|cheers|many thanks|thanks|thank you|(?:mit\s+)?(?:freundlichen?|vielen?|beste|liebe)\s+(?:grüßen?|dank)|mfg|danke|lg|vg|gruß|pzdr|"
    r"saygılarımla|saygılar|sevgiler|teşekkürler|teşekkür ederim|iyi çalışmalar|iyi günler)\b([\s,.!:;-]*)"
    rf"({_ANY}(?:[ \t]+(?:[{_UP}]\.|{_ANY})){{0,4}})[ \t.!]*(?=\n|$)", re.I)

# Frequent first names. Words that are also everyday vocabulary are left to the other rules.
_FIRST = frozenset("""
adam adrian agata agnieszka aleksander aleksandra alicja andrzej anna antoni artur barbara bartosz beata bożena
damian daniel danuta dariusz dawid dominik dorota edyta elżbieta emilia ewa ewelina filip franciszek gabriela grażyna
grzegorz halina hanna helena henryk hubert igor irena iwona izabela jacek jadwiga jakub jan janina janusz jarosław jerzy
joanna jolanta józef julia justyna kacper kamil karol karolina katarzyna kazimierz kinga konrad krystyna krzysztof leszek
łukasz maciej magda magdalena małgorzata marcin marek maria mariusz marta mateusz michał mirosław monika natalia nikola
oliwia patrycja patryk paulina paweł piotr przemysław radosław rafał renata robert roman ryszard sebastian stanisław
stefan sylwia szymon teresa tomasz urszula wanda weronika wiesław wiktor wiktoria wojciech zbigniew zdzisław zofia zuzanna
ahmet ali ayşe aylin aysel berk betül burak buse büşra canan cem cemal ceren deniz derya ebru elif emine emre engin erhan
esra fatih fatma ferhat gizem gökhan hakan halil hande hasan hatice hüseyin ibrahim ismail kadir kemal kerem leyla mehmet
melek meltem merve mert murat mustafa nazlı nurcan oğuz okan onur orhan osman özge ömer ramazan recep selin serkan sevgi
seda sinem süleyman şule tolga tuğba ufuk volkan yasin yavuz yusuf zehra zeynep
alexander andrea andreas angelika anja anke bernd birgit brigitte christian christina christoph claudia claus dieter
dirk elke erika florian frank franziska friedrich gabriele georg gerhard gisela günter günther hans heike heinz helga
helmut holger horst ingrid jens jörg jürgen jutta karin karl katharina katja klaus kerstin kurt lena lukas manfred manuela
markus martin martina matthias maximilian michael monika nadine nicole niklas petra rainer ralf renate sabine sandra
silke simone stefan stefanie susanne sven thomas torsten tobias ulrich ulrike ursula uwe werner wolfgang yvonne
alan alice amanda amelia andrew angela anthony ashley benjamin brian carol caroline catherine charles charlotte
christine christopher claire colin david deborah dennis diana donald donna dorothy edward elizabeth emily emma eric
fiona gareth gary geoffrey george gemma graham hannah harry heather helen henry irene jack jacob james jane janet jason
jeffrey jennifer jessica joan john jonathan joseph joshua joyce judith karen katherine kathleen keith kelly kenneth kevin
kimberly laura lauren leslie linda lisa liam louise lynn margaret matthew megan melissa nancy natalie nathan nicholas
nigel olivia pamela patricia paul peter philip rachel raymond rebecca richard ronald ruth ryan samantha samuel sarah
sharon shirley simon sophie stephanie stephen steven stuart susan teresa timothy tracey tracy victoria vincent wayne william
""".split())
# A line of its own with nothing but two or three capitalised words is a signature.
_SIGNATURE = re.compile(rf"(?<=\n)[ \t]*{_WORD}(?:[ \t]+(?:[{_UP}]\.|{_WORD})){{1,2}}[ \t.]*(?=\n|$)")
_LISTED = re.compile(rf"\b({_WORD})((?:\s+(?:[{_UP}]\.|{_WORD})){{0,2}})")
# Two capitalised words in a row are treated as a name. German writes every noun with a capital, and any language
# starts a sentence with one, so pairs that open with an everyday word are left alone.
_EVERYDAY = frozenset("""
der die das den dem des ein eine einen einem einer eines kein keine keinen mein meine meinen meinem meiner ihr ihre ihren ihrem
ihrer sein seine unser unsere dieser diese dieses diesen diesem jeder jede jedes welche welcher alle beide viele guten gute
guter gutes sehr geehrte geehrter liebe lieber hallo hi hey danke bitte beim bei mit ohne für von vom zum zur zu im in am an
auf aus nach vor seit über unter wegen trotz durch gegen um und oder aber als wenn weil da dass ob wie wo was wann warum
leider heute gestern morgen jetzt nun noch nur auch schon wieder können könnten kann ist sind war wurde habe haben hat ich
wir sie es er man zwei drei vier neue neuer neues neuen erste letzte nächste frohe schöne schönen
the a an my your his her our their this that these those dear hello thanks please i we you he she it they in on at to
from for with and or but if when why how what where can could is are was were has have had do does did not no new
dzień dobry witam cześć proszę dziękuję mój moja moje moim nasz nasza ten ta to w z na do od po za przy przez dla o i a ale
czy jak co kiedy gdzie dlaczego nie tak jest są był była pan pani
merhaba selam sayın bir bu şu o biz siz ve veya ama eğer neden nasıl ne kaç kim nerede için ile gibi çok yeni iyi
""".split())
_CAPITAL_RUN = re.compile(rf"\b{_WORD}(?:\s+(?:van|von|de|der|den|zu|la|[{_UP}]\.))*(?:\s+{_WORD})+")
_LABELLED_PHONE = re.compile(r"\b((?:tel|telefon|telefonu|telefonum|phone|mobile|handy|numer|numaram|gsm)\w*\b[\s.:]*)"
                             r"(?:\+?\d[\d\s().-]{3,}\d)", re.I)
_DIGIT_RUN = re.compile(r"\+?\d[\d\s()./-]{4,}\d(?!\s*(?:zł|pln|eur|€|tl|₺|try|\$|usd|£|gbp)\b)", re.I)
_LONG_NUMBER = re.compile(r"\d(?:[\s-]?\d){8,}")


def _fold(word: str) -> str:
    return word.replace("İ", "i").replace("I", "ı").lower() if re.search("[ğışĞİŞ]", word) else word.lower()


_GERMAN_ARTICLES = frozenset("""ein eine einen einem einer der die das den dem mein meine meinen meiner kein keine keinen
zwei drei vier fünf sechs zehn diese dieser dieses ihre ihr""".split())


def _capital_run(match: re.Match[str]) -> str:
    """Drop everyday words at the start of the run, then hide the rest when at least two words are left."""
    before = re.search(rf"([{_UP}{_LOW}]+)\s+$", match.string[:match.start()])
    if before and before.group(1).lower() in _GERMAN_ARTICLES:
        return match.group()  # "eine Packung Bohnen" is a thing, not a person
    parts = re.split(r"(\s+)", match.group())
    kept = ""
    while parts and _fold(parts[0]) in _EVERYDAY:
        kept += "".join(parts[:2])
        parts = parts[2:]
    rest = "".join(parts)
    return kept + ("[name]" if len(rest.split()) > 1 else rest)


def _digits(match: re.Match[str]) -> str:
    text = match.group()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}|\d{1,2}\.\s?\d{1,2}\.\s?\d{4}|\d{1,2}-\d{1,2}-\d{4}", text):
        return text  # a date
    return "[number]" if sum(ch.isdigit() for ch in text) >= 7 else text


def _listed(match: re.Match[str]) -> str:
    first = _fold(match.group(1))
    return "[name]" if first in _FIRST or first.split("-")[0] in _FIRST else match.group()


def _hide_known(text: str, known: Iterable[str]) -> str:
    for value in known:
        for part in [value, *re.split(r"[\s,]+", value)]:
            if len(part) >= 3 and not part.isdigit():
                # Polish and Turkish names take endings: Kowalski, Kowalskiego, Ayşe'nin.
                stem = part if len(part) < 6 else part[:-1]
                text = re.sub(rf"\b{re.escape(stem)}[{_LOW}'’]*", "[name]", text, flags=re.I)
    return text


def mask_message(text: str, known: Iterable[str] = ()) -> str | None:
    """The message with personal parts replaced, or None when it may still identify someone."""
    known = [value for value in known if value and value.strip()]
    text = _LINK.sub("[link]", text)
    text = EMAIL.sub("[email]", text)
    text = _IBAN.sub("[account]", text)
    text = _CARD.sub("[number]", text)
    text = scrub_free_text(text)
    text = _LABELLED_PHONE.sub(lambda m: m.group(1) + "[phone]", text)
    text = _HANDLE.sub("[contact]", text)
    text = _hide_known(text, known)
    for pattern in (*_STREETS, *_POSTCODES):
        text = pattern.sub("[address]", text)
    for pattern in (_INTRO, _INTRO_ANY_CASE):
        text = pattern.sub(lambda m: m.group(1) + m.group(2) + "[name]", text)
    text = _TITLE.sub(lambda m: m.group(1) + m.group(2) + "[name]", text)
    text = _TURKISH_TITLE.sub(lambda m: "[name]" + m.group(1), text)
    text = _SIGN_OFF.sub(lambda m: m.group(1) + m.group(2) + "[name]", text)
    text = _SIGNATURE.sub("[name]", text)
    text = _LISTED.sub(_listed, text)
    text = _CAPITAL_RUN.sub(_capital_run, text)
    text = _DIGIT_RUN.sub(_digits, text)
    text = re.sub(r"(\[name\])(?:\s+\[name\])+", r"\1", text)
    if EMAIL.search(text) or _LONG_NUMBER.search(text) or _IBAN.search(text) or any(
            len(value) >= 5 and value.lower() in text.lower() for value in known):
        return None
    return text

