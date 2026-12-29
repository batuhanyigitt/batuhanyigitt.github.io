"""Words of an online shop in English, German, Polish and Turkish, so that a question finds a document in another
language without a model.

Each line is one meaning. A word belongs to a meaning when it starts with one of its stems; the longest stem wins, so
"kargo" and "Versandkosten" both lead to "shipping". Languages with many endings need stems, not words. The lists hold
words that any shop uses: a product of one shop does not belong here.
"""
# ruff: noqa: E501  (one meaning per line reads better than wrapped lines)

from __future__ import annotations

import re
import unicodedata
from functools import cache

# meaning: English | German | Polish | Turkish
_TABLE = """
return: return* sendback giveback | rückgab* zurück retour* zurückschick* zurückzuschick* zurückgeb* zurückzugeb* zurücksend* zurückzusend* widerruf* rücksend* | zwrot* zwróc* zwrac* odesł* odesła* odstąpi* | iade* geri*
refund: refund* reimburs* moneyback money | erstatt* rückerstatt* gutschrift* geld* | refundac* oddac* pieniądz* pieniędz* | geriödeme* para paramı* paranı* parası*
shipping: ship* deliver* dispatch* freight parcel* package* courier* carrier* | versand* liefer* geliefert* verschick* zustell* paket* sendung* spedition* | dostaw* wysył* wysłać przesył* paczk* kurier* dostarcz* | kargo* teslim* gönderim* gönderi nakliye*
free: free gratis complimentary | kostenlos* gratis versandkostenfrei* frei | darmow* bezpłatn* gratis | ücretsiz* bedava*
order: order* purchase* | bestell* auftrag* kauf | zamówi* zamawia* zakup* | sipariş* satınal*
buy: buy* bought | kaufen* kaufe* gekauft* erwerb* | kupi* kupow* kupn* | satın* aldı* almak
pay: pay* paid charged | zahl* bezahl* abgebuch* | płac* zapłac* płatn* opłac* | öde* ödeme*
invoice: invoice* bill billing | rechnung* faktura* | faktur* rachun* | fatura*
installment: instal* | rate raten* ratenzahl* | rat raty ratal* | taksit*
interest: interest interest-free | zins* | odset* oprocentow* | faiz*
card: card* | karte* kreditkart* | kart* | kart*
bank: bank* | bank* | bank* | banka*
cash: cash cod | bar bargeld nachnahm* | gotówk* pobrani* | nakit* kapıda*
door: door doorstep | haustür* tür | drzwi* | kapı*
price: price* pricing amount cost* charge charges fee* | preis* betrag* kost* gebühr* | cen* kwot* koszt* opłat* | fiyat* tutar* ücret* masraf*
discount: discount* sale* promotion* coupon* voucher* | rabatt* sale* aktion* gutschein* nachlass* | rabat* zniżk* promocj* kupon* wyprzedaż* bon* | indirim* kampanya* kupon*
minimum: minimum* least from threshold | mindest* ab | minimaln* najmniej od | en asgari*
maximum: maximum* most limit* up | höchst* maximal* bis | maksymaln* najwięcej do | fazla azami*
day: day* | tag* | dni dzień dnia dniach | gün*
week: week* | woche* | tydzie* tygod* | hafta*
month: month* | monat* | miesiąc* miesięc* miesiąc* | ay ayda ayı aylık
year: year* | jahr* | rok* lat lata roku | yıl* sene*
workday: working business weekday* | werktag* arbeitstag* | robocz* | işgünü iş
warranty: warrant* guarant* covered cover* | garantie* gewährleist* abgedeckt* | gwaranc* rękojm* objęt* | garanti*
repair: repair* fix* | reparatur* reparier* | napraw* | tamir* onarım*
defect: defect* fault* broken break* breakage* damag* | defekt* kaputt* mangel* mängel* bruch* beschädig* schaden* schäden* | wad* uszkodz* zepsut* pęk* złama* zniszcz* | kusur* bozuk* arıza* kırıl* sorun* hasar* zarar*
complaint: complain* claim* | reklamation* beschwerde* | reklamac* skarg* | şikayet* şikâyet*
exchange: exchang* swap* | umtausch* tausch* | wymian* wymien* | değişim* değiştir* değişebil*
size: size* dimension* | größe* maß* | rozmiar* wymiar* | beden* ölçü* boyut*
stock: stock* availab* | lager* verfügbar* vorrätig* | magazyn* dostępn* | stok* mevcut*
box: box* packag* carton* | karton* schachtel* verpack* | pudeł* karton* opakowa* | kutu* ambalaj* paketle*
photo: photo* picture* photograph* | foto* bild* fotograf* | zdję* fotograf* sfotograf* | fotoğraf*
side: side* | seite* | stron* | taraf* yüz*
customer: customer* client* shopper* | kunde* kunden* käufer* | klient* kupując* | müşteri*
support: support agent* service | support* kundendienst* | wsparc* obsług* | destek*
approval: approv* permission* manager* | genehmig* zustimm* freigab* | zgod* akcept* zatwierdz* | onay*
goodwill: goodwill courtesy | kulanz* | gest* | jest*
credit: credit* | guthaben* gutschrift* | kredyt* środk* | kredi*
supplier: supplier* vendor* | lieferant* | dostawc* | tedarikçi*
contract: contract* agreement* | vertrag* | umow* kontrakt* | sözleşme*
safety: safe* incident* recall* | sicher* rückruf* | bezpiecz* | güvenli* güvenlik*
temperature: temperature* warm* heat* cold | temperatur* wärme* | temperatur* | sıcaklık* ısı*
room: room* | raum* zimmer* | pokoj* pokój pomieszcz* | oda*
warning: warn* alert* alarm* | warn* alarm* | ostrzeż* ostrzeg* alarm* | uyar* alarm*
baby: baby* infant* child* toddler* | baby* kind* säugling* | dzieck* niemowl* dziec* | bebek* çocuk*
monitor: monitor* | monitor* babyphon* überwach* | niani* monitor* | telsiz* monitör*
crib: crib* cot cots | bett* kinderbett* gitterbett* | łóżecz* | beşik* beşiğ* karyola*
chair: chair* | stuhl* stühle* | krzes* | sandalye*
table: table* desk* | tisch* | stół* stoł* | masa*
frame: frame* | rahmen* gestell* | ram* stelaż* | iskelet* çerçeve*
zip: zip* | reißverschl* | zamek* zamk* suwak* | fermuar*
tent: tent* | zelt* | namiot* | çadır*
battery: batter* | batterie* akku* | bateri* akumulator* | pil pili piller* pilin* batarya* akü*
thermostat: thermostat* | thermostat* | termostat* | termostat*
kettle: kettle* | wasserkocher* kessel* | czajnik* | çaydanlık*
change: chang* modif* edit* amend* | änder* | zmian* zmien* zmieni* | değiş*
cancel: cancel* | stornier* abbrech* | anulow* anuluj* rezygn* | iptal*
late: late* delay* | spät* verspät* | późn* opóźn* | geç* gecik*
fail: fail* declin* reject* | fehlgeschlag* abgelehnt* gescheitert* | nieudan* odrzuc* | başarısız* reddedil*
reservation: reservation* hold* block* | reservier* vormerk* | blokad* rezerwac* | provizyon* bloke*
release: releas* free* | freigeb* freigegeben* | zwoln* odblok* | serbest* çözül*
grade: grade* condition* | zustand* note bewert* | klas* stan stanie* ocen* | derece* sınıf* durum*
new: new* unused | neu* unbenutzt* | now* nieużywan* | yeni* kullanılmamış*
resell: resell* resale* resold | wiederverkauf* | odsprzeda* sprzeda* | tekrar*
margin: margin* profit* | marge* gewinn* | marż* zysk* | marj* kâr*
floor: floor lowest | untergrenze* | próg* progu* | taban*
fraud: fraud* risk* | betrug* risiko* | oszust* ryzyk* | dolandırıcı* risk*
review: review* check* inspect* | prüf* kontroll* | sprawdz* weryfik* kontrol* | incele* kontrol*
manual: manual* hand | manuell* hand* | ręczn* | elle manuel*
rule: rule* polic* | regel* richtlinie* | zasad* reguł* regulamin* | kural* politika*
planned: plan* schedul* | geplant* plan* | planow* zaplanow* | planla*
country: countr* abroad international* | land länder* ausland* | kraj* zagranic* | ülke* yurtdışı*
address: address* | adress* anschrift* | adres* | adres*
account: account* login password* | konto* kennwort* passwort* anmeld* | konto* hasł* logowan* | hesap* şifre* giriş*
data: privacy personal gdpr data | datenschutz* daten* | danych rodo prywatn* | kişisel kvkk gizlilik*
vat: vat tax* | mwst* ust* steuer* umsatzsteuer* | vat podat* nip | kdv* vergi*
open: open* hour* | öffnung* geöffnet* | otwar* godzin* | açık* saat*
contact: contact* phone* email* | kontakt* telefon* | kontakt* telefon* | iletişim* telefon*
assembly: assembl* install* instruction* mount* | montage* montier* einbau* aufbau* aufgebaut* anleitung* | montaż* składan* instrukcj* | montaj* kurulum* kurulmuş* kurul* talimat*
clean: clean* wash* care dishwasher* rinse* | reinig* wasch* pfleg* spülmaschin* | czyszcz* pran* prać myc* myć zmywar* pielęgn* | temizl* yıka* bakım* bulaşık*
material: material* made fabric* | material* stoff* | materiał* tkanin* | malzeme* kumaş*
weight: weigh* load* | gewicht* belast* | wag* ciężar* obciąż* | ağırlık* yük*
poland: poland polish | polen* polnisch* | polsk* polsce | polonya*
germany: germany german | deutschland* deutsch* | niem* | almanya*
austria: austria* | österreich* | austri* | avusturya*
turkey: turkey turkish türkiye | türkei* türkisch* | turcj* tureck* | türkiye*
switzerland: switzerland swiss | schweiz* | szwajcar* | isviçre*
cyprus: cyprus | zypern* | cypr* | kıbrıs*
europe: europe* eu | europa* europä* | europ* unii | avrupa*
shop: shop shops showroom* store stores branch | ladengeschäft* geschäft* filiale* showroom* | sklep* salon* stacjonarn* | mağaza* şube* showroom*
pickup: pickup pick collect* collection | abhol* abzuhol* | odbi* odebra* | teslimal* elden
home: home | hause zuhause | domu dom | evde ev eve
company: company business | firma* firmen* unternehm* | firm* | firma* şirket*
tax-number: customs duties duty import* | zoll* einfuhr* | cło cła celn* | gümrük*
twice: twice double duplicate* | zweimal* doppelt* | dwukrotnie podwójn* | iki kez çift*
charging: charg* recharg* | lade* aufgeladen* aufladen* geladen* ladung* | ładow* naładow* | şarj*
waterproof: waterproof* rain* | wasserdicht* regen* | wodoodporn* deszcz* | sugeçirmez* yağmur*
light: light* lamp* bulb* led headlamp* | lampe* glühbirne* leucht* stirnlampe* licht* | lamp* żarówk* światł* | lamba* ampul* ışık*
express: express* | express* | ekspres* | ekspres* hızlı*
surcharge: surcharge* extra additional* | zuschlag* aufpreis* | dopłat* dodatkow* | ek ekstra*
plane: plane flight* airline* | flugzeug* flug | samolot* | uçak* uçağ*
range: range distance | reichweite* | zasięg* | menzil*
gift: gift* | geschenk* | prezent* podarun* | hediye*
wrap: wrap* | einpack* verpacken* | zapakow* | sarma*
opened: opened unopened sealed seal | geöffnet* versiegel* | otwart* | açılmış* açıldıktan* ambalajı*
pacifier: pacifier* soother* | schnuller* | smoczk* smoczek* | emzik* emziğ*
bottle: bottle* | flasche* | butelk* | biberon* şişe*
warmer: warmer | wärmer* | podgrzewacz* | ısıtıcı*
mattress: mattress* | matratze* | materac* | yatak* yatağ*
sleeping-bag: sleeping swaddle* | schlafs* | śpiw* | tulum* kundak*
colour: colour* color* finish* | farbe* farbig* | kolor* | renk* rengi*
often: often every | oft häufig* | często* | sık
descale: descal* limescale | entkalk* | odkamien* | kireç*
minute: minute* | minute* | minut* | dakika*
hour: hour* | stunde* | godzin* | saat*
metre: metre* meter* | meter* | metr* | metre*
people: people persons seat* | personen* | osób osoby osob* | kişi*
storage: store storage winter | lager* aufbewahr* | przechow* | sakla*
expiry: keep keeps shelf expir* | haltbar* | ważnoś* trwałoś* | dayan* bozul*
sell: sell* sold | verkauf* | sprzeda* | satıyor* satar* satış*
rent: rent* hire* | miet* vermiet* | wynaj* wypożycz* | kirala* kira
used: used secondhand | gebraucht* | używan* | ikinciel kullanılmış*
student: student* | student* | student* | öğrenci*
birthday: birthday* | geburtstag* | urodzin* | doğumgün*
twin: twin* | zwilling* | bliźnia* | ikiz*
loyalty: loyalty points | treuepunkt* punkte* | punkt* lojalnoś* | puan* sadakat*
course: course* class* lesson* workshop* | kurs* | kurs* warsztat* | kurs* ders*
internet: internet online app wifi | internet* app wlan | internet* aplikac* | internet* uygulama*
tracking: track* | sendungsverfolg* verfolg* | śledz* | takip*
missing: missing lost | fehl* verloren* | zagin* zgubi* brakuj* | kayıp* kaybol* eksik*
language: language* | sprache* | język* | dil dilde
product: product* item* goods | artikel* ware waren produkt* | produkt* towar* artykuł* | ürün* eşya*
bike: bike* bicycle* | fahrrad* fahrräd* | rower* | bisiklet*
age: age | alter jahre | wiek* wieku | yaş*
saturday: saturday* | samstag* | sobot* | cumartesi*
sunday: sunday* | sonntag* | niedziel* | pazargün*
weekend: weekend* | wochenende* | weekend* | haftason*
transfer: transfer | überweis* | przelew* | havale* eft
january: january | januar* | styczni* styczeń | ocak*
"""


# fmt: off
STOPWORDS = frozenset(
    {
        # en
        "a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "with", "is", "are", "was", "be", "do", "does",
        "did", "i", "my", "me", "we", "you", "your", "our", "it", "this", "that", "can", "could", "how", "what",
        "when", "where", "which", "who", "why", "will", "would", "should", "from", "at", "by", "as", "about", "if",
        "not", "have", "has", "had", "there", "their", "they", "them", "any", "all", "into", "than", "then", "also",
        "just", "get", "got", "its", "one", "much", "many", "long", "give", "gives", "take", "takes", "until", "under",
        "without", "going", "please", "went", "done", "wrong", "tell", "want", "need",
        # tr
        "ve", "veya", "bir", "bu", "şu", "ne", "nasıl", "mı", "mi", "mu", "mü", "için", "ile", "da", "de", "ben",
        "benim", "kaç", "kadar", "sonra", "önce", "hangi", "musunuz", "misiniz", "mısınız", "müsünüz", "miyim", "mıyım",
        "muyum", "müyüm", "var", "yok", "nedir", "edebilir", "edilir", "alabilir", "yapabilir", "yapıyor", "olmalı",
        "olması", "gerekir", "sürer", "sizin", "sizde", "eder", "olur", "başka", "neden", "niçin", "gelir", "olarak", "bana", "beni", "içinde",
        # de
        "der", "die", "das", "und", "oder", "ist", "ich", "mein", "meine", "wie", "wann", "wo", "kann",
        "ein", "eine", "einen", "einer", "eines", "den", "dem", "des", "mit", "für", "wer", "welche", "welcher",
        "welches", "welchem", "welchen", "sie", "wir", "ihr", "ihre", "mir", "mich", "es", "gibt", "auch", "nach", "von",
        "vom", "zum", "zur", "bei", "auf", "aus", "im", "um", "habe", "haben", "hat", "sind", "wird", "wurde",
        "werden", "können", "darf", "muss", "soll", "warum", "wieso", "bekomme", "bekommen", "bekommt", "jemand", "sein", "habt", "direkt", "dauert", "lange", "viel", "viele", "hoch", "zeit", "noch", "wenn",
        "nicht", "kein", "keine", "tun", "passt", "bieten", "pro",
        # pl
        "w", "na", "z", "jak", "co", "czy", "się", "nie", "jest", "moje", "mój", "kiedy", "gdzie", "który",
        "która", "które", "jaka", "jaki", "jakie", "jakiej", "jakim", "mogę", "można", "macie", "mam", "mnie", "dla",
        "przez", "jeśli", "jeszcze", "będzie", "trzeba", "dostać", "dostanę", "długo", "mają", "przy", "oraz", "albo",
        "wasz", "wasze", "powinien", "sobie", "muszę", "żeby", "samego", "której", "którego", "dlaczego", "tego", "ten", "tam",
    }
)
# fmt: on


def plain(word: str) -> str:
    word = word.lower().replace("ł", "l").replace("ı", "i").replace("ß", "ss")
    return "".join(ch for ch in unicodedata.normalize("NFKD", word) if not unicodedata.combining(ch))


def _load() -> tuple[dict[str, str], dict[str, str], dict[str, tuple[str, ...]]]:
    stems: dict[str, str] = {}
    words: dict[str, str] = {}
    forms: dict[str, tuple[str, ...]] = {}
    for line in _TABLE.strip().splitlines():
        meaning, _, rest = line.partition(":")
        entries = [entry for part in rest.split("|") for entry in part.split()]
        for entry in entries:
            # A stem that several meanings share belongs to the first one.
            (stems if entry.endswith("*") else words).setdefault(plain(entry.rstrip("*")), meaning)
        forms[meaning] = tuple(dict.fromkeys(entry.rstrip("*") for entry in entries if len(entry.rstrip("*")) > 2))
    return stems, words, forms


_STEMS, _WORDS, _FORMS = _load()


@cache
def meaning(word: str) -> str | None:
    """The shop meaning of one word in any of the four languages, or None."""
    word = plain(word)
    if word in _WORDS:
        return _WORDS[word]
    for length in range(len(word), 2, -1):
        if word[:length] in _STEMS:
            return _STEMS[word[:length]]
    return None


def search_groups(question: str) -> list[str]:
    """One full-text query per meaning in a question: every language's stems for a shop word, the word itself else."""
    groups: dict[str, None] = {}
    for word in re.findall(r"\w+", question.lower())[:64]:
        if len(word) < 3 or word in STOPWORDS:
            continue
        known = meaning(word)
        forms = [form for form in _FORMS[known] if re.fullmatch(r"\w+", form)] if known else [word[:6]]
        groups[" | ".join(f"'{form}':*" for form in forms)] = None
    return list(groups)
