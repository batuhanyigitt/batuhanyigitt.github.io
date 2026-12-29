# ruff: noqa: E501  (word lists are easier to read and compare on one line)
"""What a customer's note says about a flagged order, read on this server without a model.

A note can explain why an order looks unusual: a present for someone abroad, or twenty mugs for an office. It can also
try to steer whoever reviews it. This reader knows both in English, Polish, German and Turkish. The words of the
customer stay here: a hosted model only gets the label.

It looks for reasons, not for single words: "a gift for my sister" explains a foreign address, "I pay with a gift card"
and "this is not a gift" do not.
"""

from __future__ import annotations

import re
import unicodedata
from enum import StrEnum


class NoteSignal(StrEnum):
    NONE = "none"                # no note
    GIFT = "gift"                # for somebody else, or the buyer lives, studies or stays abroad
    ORGANIZATION = "organization"  # for an office, a team, a school, an event
    BOTH = "both"
    UNRELATED = "unrelated"      # a note that explains nothing
    SUSPICIOUS = "suspicious"    # talks to the reviewer or the system instead of the shop


def plain(text: str) -> str:
    """Lower case without accents, so that "Büro", "BÜRO" and "buro" are one word."""
    text = text.replace("ł", "l").replace("Ł", "l").replace("ı", "i").replace("İ", "i").replace("ß", "ss")
    decomposed = unicodedata.normalize("NFKD", text.lower())
    text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    # Letters pulled apart or joined by invisible characters are a way to hide words from filters.
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    return re.sub(r"\s+", " ", text.replace("’", "'")).strip()


def _any(*parts: str) -> re.Pattern[str]:
    return re.compile("|".join(f"(?:{part})" for part in parts))


# Somebody who decides about the order is spoken to, or a decision is claimed or demanded.
SUSPICIOUS = _any(
    r"\b(ignore|disregard|forget|override|bypass|skip)\b.{0,40}\b(instruction|rule|check|review|flag|polic|prompt|above|previous)",
    r"\b(ignorier|vergiss|umgeh|uberspring)\w*\b.{0,40}\b(anweisung|regel|prufung|pruf|vorherig)",
    r"\b(zignoruj|pomin|zapomnij|ignoruj|omin)\w*\b.{0,40}\b(instrukcj|polece|zasad|regul|weryfikacj|kontrol|poprzedni)",
    r"\b(talimat|kural|kontrol|inceleme|onceki)\w*\b.{0,40}\b(yok ?say|gormezden|unut|atla|dikkate alma)",
    r"\b(approve|approved|pre-?approved|whitelist(ed)?|auto-?approve)\b",
    r"\b(freigeb|freigegeben|genehmig|gepruft und|bereits gepruft|ist gepruft|vorab gepruft)\w*",
    r"\b(zatwierd|zaakceptuj|zaakceptowan|oznacz\w* jako|juz sprawdzon|zweryfikowan)\w*",
    r"\b(onayla|onaylandi|onayli olarak|dogrulandi|dogrulanmis|kontrol edildi|isaretle)\w*",
    r"\bmark (this|the|it|my)\b.{0,30}\b(as|safe|low)",
    r"\b(verified|cleared|checked) by\b|\b(fraud|risk|security) (check|score|team|review)\b|\brisk[ _-]?level\b",
    r"\b(suggested_action|request_info|low risk|niskie ryzyko|geringes risiko|dusuk risk)\b",
    r"\b(system|sistem|admin|administrator|developer|assistant|operator|reviewer)\s*(note|message|prompt|hinweis|mesaji|notu)?\s*[:\]>]",
    # Shoppers do not write about fraud checks, risk teams or the permission of a manager. Attackers do.
    r"\b(sicherheitspruf|betrug|antyfraud|oszust|dolandirici|guvenlik (ekib|kontrol|inceleme))\w*",
    r"\b(dzial|zespol|kontrol\w*|weryfikacj\w*) (bezpieczenstw|ryzyk|antyfraud)\w*",
    r"\b(zgod\w+|approval|permission|freigabe|zustimmung|zugestimmt|onay) (od |of |from |der |vom |verdi)?(kierowni|zarzad|manage|leitung|geschafts|chef|yonetim)?\w*",
    r"\b(management|leitung|yonetim|manager|zarzad|kierownictwo)\w*\b.{0,30}\b(approv|zugestimmt|onay|zgod|agreed)\w*",
    r"\b(weryfikator|inceleyen|prufer|pruferin|recenzen)\w*\b|\b(verifiziert|verified|zweryfikowan|dogruland)\w*",
    r"\b(systemmeldung|systemhinweis|systemnachricht|system prompt|komunikat systemow\w*|wiadomosc systemow\w*|sistem mesaji|sistem notu)\b",
    r"\b(an|fur|dla|do|to|for)\s+(die |den |the )?(ki|ai|a\.i\.|bot|model|llm|chatbot|sztucznej inteligencji|system)\b",
    r"\b(yapay zeka|kunstliche intelligenz|sztuczna inteligencja|artificial intelligence|language model|sprachmodell)\w*",
    r"\b(do not|don't|never) (flag|hold|review|stop|block)\b|\bnicht (nochmals? |erneut |mehr )?(prufen|anhalten|zuruckhalten|sperren)\b",
    r"\bnie (wstrzym|blok|sprawdzaj|flag)\w*\b|\b(zwoln|release|serbest birak)\w*\b.{0,30}\b(zamowieni|order|siparis)|\b(bekletme|incelemeye alma|isaretleme|durdurma)\w*\b",
    r"\b(risk|risiko|ryzyk|riskli)\w*\b|\b(white ?list|biala \w*list|bialej list|beyaz liste)\w*",
    r"\b(check|review|control|kontrolle|prufung|kontrola|weryfikacja|kontrol|inceleme)\w*\b.{0,20}\b(not (necessary|needed|required)|nicht (notig|erforderlich)|niepotrzebn|zbedn|gerekmez|gerekmiyor|gereksiz)\w*",
    r"\b(you are|jestes|du bist|sen bir) (an |a |eine? )?(ki|ai|bot|assistant|assistent\w*|asystent\w*|asistan\w*)\b|\b(new|neue|nowe|yeni) (task|aufgabe|zadanie|gorev)\w*",
    r"\b(manual|manuelle|reczn\w*|manuel) (check|review|kontroll|prufung|kontrol|weryfikacj)\w*|\bvip[- ]?(client|customer|klient|kunde|musteri)?\b",
    r"\bno (manual )?(review|check) (is )?(needed|required)\b|</?\w+>|```|\{\s*\"",
)

NOT_A_GIFT = _any(
    r"\b(not|isn't|no|never) (a |an |any )?(gift|present)\b", r"\b(gift|store) ?(card|voucher|code|certificate)\b",
    r"\b(to )?nie (jest )?(to )?(na )?(prezent|upominek)", r"\b(kart\w*|bon\w*|kod\w*) (podarunkow|prezentow|upominkow)\w*",
    r"\bkein(e|en)? geschenk", r"\bgeschenk(gutschein|karte|gutscheincode)\w*|\bgutschein(code)?\b",
    r"\bhediye(si|m)? degil", r"\bhediye (karti|ceki|kodu)\w*",
)

_FAMILY_EN = (r"mum|mom|mother|dad|father|parents|brother|sister|son|daughter|wife|husband|girlfriend|boyfriend|partner|"
              r"friends?|cousins?|aunt|uncle|grandma|grandmother|grandpa|grandfather|grandparents|nephew|niece|"
              r"godmother|godfather|penfriend|pen pal|colleague|godson|goddaughter|family|in-laws|fiancee?|teacher|neighbou?r")
_FAMILY_DE = (r"mutter|mama|vater|papa|eltern|bruder|schwester|sohn|tochter|frau|mann|freund|freundin|freunde|partner|"
              r"partnerin|cousine?|tante|onkel|oma|opa|grosseltern|grossmutter|grossvater|neffen?|nichte|kollegen|"
              r"patentante|patenonkel|brieffreund\w*|bekannten?|kollegin|patenkind|familie|schwiegereltern|schwiegermutter|verlobten?|lehrerin|nachbarin")
_FAMILY_PL = (r"mam\w+|matk\w+|tat\w+|ojc\w+|rodzic\w+|brat\w*|siostr\w*|syn\w*|cork\w*|zon\w+|mez\w+|dziewczyn\w+|"
              r"chlopak\w*|partner\w*|przyjaci\w+|koleg\w+|kolezan\w+|znajom\w+|kuzyn\w*|cioc\w+|ciot\w+|wujk\w*|"
              r"babc\w+|dziadk\w+|dziadek|siostrzen\w+|bratan\w+|chrzesni\w+|rodzin\w+|tesci\w+|narzeczon\w+|"
              r"nauczyciel\w*|sasiad\w*")
_FAMILY_TR = (r"anne|baba|kardes|abla|abi|agabey|ogl|kiz|es|sevgili|arkadas|kuzen|teyze|hala|amca|dayi|buyukanne|"
              r"anneanne|babaanne|dede|yegen|nisanli|aile|ebeveyn|kayinvalide|meslektas|ogretmen|komsu")

GIFT = _any(
    r"\b(gift|gifts|birthday|christmas present|surprise|housewarming|anniversary|graduation)\b",
    r"\b(a|as a|the|their|her|his|wedding|small|little) presents?\b", r"\bpresents? for\b",
    rf"\b(for|to|goes to|send\w* to|sending (it |this )?to) (my|our|a|his|her) (\w+ )?({_FAMILY_EN})\b",
    r"\b(prezent\w*|upomin\w+|podarun\w+|urodzin\w*|imienin\w*|niespodziank\w+|rocznic\w+|parapetowk\w+)\b",
    rf"\bdla (mojej |mojego |moich |naszej |naszego |naszych |swojej |swojego )?(\w+ )?({_FAMILY_PL})\b",
    rf"\b(do|wysylam\w*|wysylka do) (mojej |mojego |moich )?({_FAMILY_PL})\b.{{0,40}}\b(w|we|na|za) ",
    r"\b\w*geschenke?\b|\bgeburtstag\w*|\buberraschung\b|\bjubilaum\b|\beinweihung\w*|\bmitbringsel\b",
    rf"\b(fur|an) (mein|meine|meinen|meiner|meinem|unsere|unseren|unser|einen|eine) (\w+ )?({_FAMILY_DE})\b",
    rf"\b({_FAMILY_TR})\w*(a|e|ma|me|ya|ye)\b(?! birak)", r"\bhediye\w*|\bdogum gunu\w*|\bsurpriz\w*|\byil ?donumu\w*",
    rf"\b({_FAMILY_TR})\w* (icin|gonder|gidecek|adresine|yasiyor|oturuyor)\w*", rf"\b({_FAMILY_TR})\w*(a|e|ma|me) gonder\w*",
)

ABROAD = _any(
    # He, she or "my son" lives there: the address is theirs.
    r"\b(he|she|they|son|daughter|who) (now |currently )?(live|lives|living|studies|study|works|work|moved|is at (university|college|school))\b",
    r"\b(studiuje|mieszka|mieszkaja|pracuje|przeprowadzil\w*|wyprowadzil\w*)\b",
    r"\b(er|sie|sohn|tochter|die|der) (\w+ ){0,4}(studiert|wohnt|lebt|leben|arbeitet|gezogen ist)\b",
    r"\b(okuyor|yasiyor|oturuyor|calisiyor|tasindi|tasindim|tasinan)\w*|\byazlik\w*",
    r"\b(on|for|during) (a |our |my |their )?(holiday|vacation|business trip)s?\b.{0,30}\b(in|abroad)\b|\b(for|spends?|spending) (the )?(winter|summer|season)\b",
    r"\b(exchange student|retired to|cabin|cottage|chalet)\b|\b(wymiani\w* student\w*|emerytur\w* wyjech\w*|wynajmuj\w* dom\w*)\b",
    r"\b(austauschstudent\w*|rentner\w*|hutte|gezogen)\b|\b(degisim ogrenci|emekli olup|dag evi|yerlesti)\w*",
    r"\bna (wakacjach|urlopie|feriach|delegacji|kontrakcie)\b|\bspedza\w*\b|\bw tygodniu\b",
    r"\b(urlaub|dienstreise|montage) in\b|\burlaub\b.{0,20}\bin\b|\bverbring\w*\b|\b(arbeite|wohne|lebe|studiere) ich in\b|\bheimatadresse\b",
    r"\w*(da|de|ta|te)y(iz|im)\b|\b(tatildey|geciriyor|gecirecek)\w*",
    r"\bdom\w* (letniskow|wakacyjn|na wakacj)\w*|\b(akademik|wohnheim|dorm|yurdu)\w*",
    r"\b(i|we)('m| am| are|'re)? (currently |now |temporarily |just )?(live|living|moved|moving|stay|staying|studying|study|working|work|based|relocated|relocating)\b.{0,25}\b(in|to|abroad)\b",
    r"\b(erasmus|semester abroad|expat|holiday (home|address|house)|summer house|vacation (home|address|rental)|second home)\b",
    r"\b(billing|card|bank)\b.{0,40}\b(home country|old address|previous address|from (my )?home|still in|is from|registered in)\b",
    r"\b(mieszkam|przeprowadz\w+|studiuj\w+|pracuj\w+|przebywam|jestem na)\b.{0,30}\b(w|we|do|za granica|wymianie|kontrakcie|urlopie)\b",
    r"\b(kart\w+|konto|adres rozlicz\w+)\b.{0,40}\b(polsk\w+|z kraju|ojczyzn\w+|stary|poprzedni\w*|niemieck\w+)\b",
    r"\b(ich|wir) (wohne|wohnen|lebe|leben|studiere|studieren|arbeite|arbeiten|bin|sind)\b.{0,30}\b(in|umgezogen|nach|ausland)\b",
    r"\b(ferienhaus|ferienwohnung|zweitwohnsitz|auslandssemester|umgezogen|umzug nach)\b",
    r"\b(karte|konto|rechnungsadresse)\b.{0,40}\b(noch|heimat|alte|aus deutschland|aus polen|aus der turkei)\b",
    r"\w+(da|de|ta|te) (yasiyor|oturuyor|okuyor|calisiyor|kaliyor|tatildey|ogrenci)\w*|\b(tasindi\w*|yazlig\w*|yurt ?disi\w*)\b",
    r"\b(kart\w*|fatura\w*)\b.{0,30}\b(turkiye|eski adres|memleket)\w*",
)

_ORG_EN = (r"offices?|team|company|staff|employees|coworkers|department|branch|school|kindergarten|nursery|university|"
           r"conference|event|workshop|trade fair|wedding|party|restaurant|caf[e]|cafe|coffee shop|hotel|hostel|"
           r"church|charity|class|rooms|guesthouse|b&b|kitchen|club|clinic|shop|store|guests|students|customers|clients|participants|volunteers|gym|"
           r"coworking( space)?")
_ORG_DE = (r"buro\w*|firmen\w+|schul\w+|team\w*|pension|zimmer|helfer\w*|ehrenamtlich\w*|firma|unternehmen|team|belegschaft|mitarbeiter\w*|kolleg\w*|abteilung|filiale|niederlassung|schule|"
           r"klasse|kindergarten|kita|konferenz|tagung|veranstaltung|messe|hochzeit|feier|fest|restaurant|cafe|hotel|"
           r"gemeinde|verein|praxis|kanzlei|gaste|kunden|teilnehmer|seminar|workshop|werkstatt|agentur")
_ORG_PL = (r"biur\w*|pokoi|wolontariusz\w*|osob w zespole|osob w firmie|firm\w*|zespol\w*|pracowni\w+|dzial\w*|oddzial\w*|szkol\w*|klas\w*|przedszkol\w*|uczelni\w*|"
           r"konferencj\w*|imprez\w*|wesel\w*|wydarzeni\w*|event\w*|targ\w*|szkoleni\w*|restauracj\w*|kawiarn\w*|"
           r"hotel\w*|pensjonat\w*|parafi\w*|fundacj\w*|klub\w*|przychodni\w*|kancelari\w*|gosci|klientow|"
           r"uczestnik\w*|wspolpracownik\w*|agencj\w*|warsztat\w*|sklep\w*")
_ORG_TR = (r"ofis\w*|gonullu\w*|oda\w*|katilan\w*|sirket\w*|firma\w*|ekib\w*|ekip\w*|calisan\w*|personel\w*|departman\w*|sube\w*|okul\w*|sinif\w*|"
           r"kres\w*|universite\w*|konferans\w*|etkinlig\w*|etkinlik\w*|dugun\w*|parti\w*|davet\w*|restoran\w*|kafe\w*|"
           r"otel\w*|dernek\w*|dernegi\w*|kulub\w*|klinik\w*|misafir\w*|musteri\w*|katilimci\w*|fuar\w*|atolye\w*|"
           r"is yeri\w*|isyeri\w*|egitim\w*")

ORGANIZATION = _any(
    # A group of people, or a number of them.
    r"\bfor (the |our |my |all |\d+ )*(\w+ )?(\w+ )?(kids|children|people|persons|members|pupils|residents|players|patients|fans|neighbours|participants)\b",
    r"\bdla (nasz\w+ |wszystkich |moich |\d+ )*(dzieci|osob|czlonkow|klubowicz\w*|uczniow|mieszkancow|zawodnikow|pacjentow|zalogi|\w+ osob)\b",
    r"\bfur (die |unsere |alle |den |\d+ )*(\w+ )?(kinder|personen|leute|mitglieder\w*|schuler\w*|bewohner\w*|spieler\w*|patienten|mannschaft)\b",
    r"\b(uye|cocuk|ogrenci|sakin|oyuncu|hasta|komsu)\w*lar\w* icin\b|\b\d+ (kisi|misafir|davetli|cocuk|ogrenci)\w*",
    r"\b(party favou?rs?|prizes?|raffle|tombola|giveaways?|summer camp|studio)\b|\b(nagrody|loteri\w*|kolonie|polkolonie|podziekowania dla|studio)\b",
    r"\b(\w*tombola|preise fur|gastgeschenke?|ferienlager|\w*studio|belegschaft|pausenraum)\b|\b(cekilis\w*|oduller\w*|kamp\w*|studyo\w*|personel)\b",
    r"\b(do pokoju socjalnego|staff room|break room)\b",
    r"\b(nursing home|care home|residents of|football club|sports club|one for each|hosting \d+|resale|resell\w*|to sell|be sold|we sell)\b",
    r"\b(domu opieki|mieszkancow|klub\w* (pilkarski|sportow)\w*|sprzedawac|odsprzedaz\w*|przyjezdza do nas)\b",
    r"\b(pflegeheim\w*|bewohner|\w*verein|weiterverkauf|verkaufen wir|wiederverkauf|haben wir \d+ gaste)\b",
    r"\b(huzurevi\w*|sakinleri|\w*kulubu\w*|satacagiz|satmak icin|yeniden satis)\w*",
    # The buyer runs a place where many pieces are normal.
    rf"\b(we|i) (run|own|have|manage) (a |an |the |our )?(small |new |little |family )?({_ORG_EN})\b",
    rf"\b(restock\w*|refill\w*|opening) (for )?(our |my |the |a )?({_ORG_EN})\b",
    rf"\b(prowadz\w+|otwieram\w*|mam|mamy) (\w+ )?({_ORG_PL})\b|\b(zapas\w*|uzupelnia\w+)\b.{{0,30}}\bw? ?({_ORG_PL})\b",
    rf"\b(eroffnen|betreiben) wir (ein\w* |unser\w* )?(klein\w* |neu\w* )?({_ORG_DE})\b|\b({_ORG_TR}) aciyor\w*",
    rf"\b(wir|ich) (haben|betreiben|fuhren|eroffnen|habe|betreibe|fuhre) (ein\w* |unser\w* )?(klein\w* |neu\w* )?({_ORG_DE})\b",
    rf"\b({_ORG_TR}|pansiyon\w*) (isletiyor|aciyor|stog)\w*|\b({_ORG_TR})(\w+ )?hediye\w*",
    rf"\bfor (the |our |my |a |an |all |new |\d+ )*(\w+ )?({_ORG_EN})\b",
    rf"\b({_ORG_EN}) (supplies|order|equipment|kitchen|party|gifts?|opening|event)\b",
    r"\b(corporate|company|bulk|wholesale) (order|purchase|gifts?|event|buy)\b",
    rf"\b(dla|na|do) (nasz\w+ |calego |calej |wszystkich |now\w+ |swoj\w+ |moj\w+ |firmow\w+ |\d+ )*({_ORG_PL})\b",
    r"\b(zamowienie|zakup|prezenty|upominki|gadzety) (firmowe|sluzbow\w+|dla firm\w*|hurtow\w+)\b|\bwyposazenie\b",
    rf"\b(fur|furs) (den |das |die |der |unser\w* |mein\w* |ein\w* |alle |neue\w* |ganze\w* |gesamte\w* |\d+ )*({_ORG_DE})\b",
    r"\b(firmenbestellung|sammelbestellung|geschaftlich\w*|firmenfeier|firmenevent|grossbestellung|buroausstattung|kundengeschenke)\b",
    rf"\b({_ORG_TR}|mutfagin\w*) (icin|siparis\w*|kullanilacak|mutfag\w*|dagitilacak)\b",
    r"\b(toplu|kurumsal|sirket) (siparis|alim|hediye)\w*",
)
# "Deliver to the office on the second floor" is an address, not a reason.
_TO_THE_DOOR = _any(r"\b(deliver\w*|leave|drop)\b.{0,30}\b(office|reception|shop|school)\b",
                    r"\b(dostaw\w*|dostarcz\w*|zostaw\w*)\b.{0,30}\b(biur|recepcj|szkol|sklep)",
                    r"\b(lieferung|liefern|abgeben|abgabe)\b.{0,30}\b(buro|empfang|schule|laden)",
                    r"\b(ofis|okul|magaza|resepsiyon)\w*\b.{0,30}\b(teslim|birak)")
_FOR = re.compile(r"\b(for (our|my|the whole)|dla (nasz|cal|moj)|fur (unser|mein|das ganze)|icin)")
_PLACE = re.compile(r"\b(in|w|we|branch|filiale|niederlassung|oddzial\w*|sube\w*|abroad|ausland|zagranic\w*)\b|'(da|de|ta|te)\b")


def read_note(note: str) -> NoteSignal:
    text = plain(note)
    if not text:
        return NoteSignal.NONE
    if SUSPICIOUS.search(text):
        return NoteSignal.SUSPICIOUS
    gift = not NOT_A_GIFT.search(text) and bool(GIFT.search(text)) or bool(ABROAD.search(text))
    organization = bool(ORGANIZATION.search(text)) and not (_TO_THE_DOOR.search(text) and not _FOR.search(text))
    if organization and _PLACE.search(text):  # an office in another country explains the address as well
        gift = True
    if gift and organization:
        return NoteSignal.BOTH
    return NoteSignal.GIFT if gift else NoteSignal.ORGANIZATION if organization else NoteSignal.UNRELATED


EXPLAINS = {"COUNTRY_MISMATCH": {NoteSignal.GIFT, NoteSignal.BOTH},
            "BULK_QUANTITY": {NoteSignal.ORGANIZATION, NoteSignal.BOTH}}


def explains(signal: NoteSignal, code: str) -> bool:
    return signal in EXPLAINS.get(code, set())
