/** Reads a spreadsheet in the browser: CSV or Excel, any column order, Polish or English numbers. No imports: Node tests it as it is. */

export type Table = { header: string[]; rows: string[][] };
export const MAX_ROWS = 10_000;

/** Excel in Poland saves CSV in an old encoding. */
export function decode(bytes: Uint8Array): string {
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    return new TextDecoder("windows-1250").decode(bytes);
  }
}

export function parseCsv(text: string): string[][] {
  text = text.replace(/^\uFEFF/, "");
  const first = text.slice(0, text.search(/\r|\n/) >>> 0).replace(/"[^"]*"/g, "");
  const split = [";", "\t", ",", "|"].map((char) => [char, first.split(char).length] as const).sort((a, b) => b[1] - a[1])[0][0];
  const rows: string[][] = [];
  let row: string[] = [], cell = "", quoted = false;
  for (let index = 0; index < text.length; index += 1) {
    const char = text[index];
    if (quoted) {
      if (char !== '"') cell += char;
      else if (text[index + 1] === '"') { cell += '"'; index += 1; }
      else quoted = false;
    } else if (char === '"' && !cell) quoted = true;
    else if (char === split) { row.push(cell); cell = ""; }
    else if (char === "\n" || char === "\r") {
      if (char === "\r" && text[index + 1] === "\n") index += 1;
      row.push(cell); rows.push(row); row = []; cell = "";
    } else cell += char;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  return rows;
}

/** An .xlsx file is a zip archive with XML inside. This reads the values of its first sheet. */
export async function readXlsx(bytes: Uint8Array): Promise<string[][]> {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let end = bytes.length - 22;
  while (end >= 0 && view.getUint32(end, true) !== 0x06054b50) end -= 1;
  if (end < 0) throw new Error("not a zip file");
  const files = new Map<string, { at: number; size: number; packed: boolean }>();
  for (let at = view.getUint32(end + 16, true), left = view.getUint16(end + 10, true); left > 0; left -= 1) {
    const [name, extra, comment] = [28, 30, 32].map((offset) => view.getUint16(at + offset, true));
    files.set(new TextDecoder().decode(bytes.subarray(at + 46, at + 46 + name)),
      { at: view.getUint32(at + 42, true), size: view.getUint32(at + 20, true), packed: view.getUint16(at + 10, true) === 8 });
    at += 46 + name + extra + comment;
  }
  async function read(name: string): Promise<string> {
    const file = files.get(name);
    if (!file) return "";
    const start = file.at + 30 + view.getUint16(file.at + 26, true) + view.getUint16(file.at + 28, true);
    const data = bytes.slice(start, start + file.size);
    if (!file.packed) return new TextDecoder().decode(data);
    const reader = new Blob([data]).stream().pipeThrough(new DecompressionStream("deflate-raw")).getReader();
    const parts: Uint8Array<ArrayBuffer>[] = [];
    for (let size = 0; ;) {
      const { done, value } = await reader.read();
      if (done) break;
      if ((size += value.length) > 200_000_000) throw new Error("too large");
      parts.push(value as Uint8Array<ArrayBuffer>);
    }
    return new Blob(parts).text();
  }
  const plain = (xml: string) => xml.replace(/<rPh\b.*?<\/rPh>/gs, "").replace(/<[^>]+>/g, "").replace(/&(#x?[0-9a-f]+|\w+);/gi, (all, code: string) =>
    code[0] === "#" ? String.fromCodePoint(Number(code[1] === "x" ? "0x" + code.slice(2) : code.slice(1))) : ({ lt: "<", gt: ">", amp: "&", quot: '"', apos: "'" })[code] ?? all);
  const sheet = [...files.keys()].filter((name) => /^xl\/worksheets\/[^/]+\.xml$/.test(name)).sort((a, b) => a.length - b.length || a.localeCompare(b))[0];
  if (!sheet) throw new Error("no sheet");
  const texts = [...(await read("xl/sharedStrings.xml")).matchAll(/<si\b[^>]*>(.*?)<\/si>/gs)].map((match) => plain(match[1]));
  const rows: string[][] = [];
  for (const [, inside] of (await read(sheet)).matchAll(/<row\b[^>]*>(.*?)<\/row>/gs)) {
    const row: string[] = [];
    for (const [, attributes, content = ""] of inside.matchAll(/<c\b([^>]*?)(?:\/>|>(.*?)<\/c>)/gs)) {
      const letters = /\br="([A-Z]+)/.exec(attributes)?.[1];
      const column = letters ? [...letters].reduce((all, letter) => all * 26 + letter.charCodeAt(0) - 64, 0) - 1 : row.length;
      if (column > 500) continue;
      const value = plain(/<v\b[^>]*>(.*?)<\/v>/s.exec(content)?.[1] ?? /<is\b[^>]*>(.*?)<\/is>/s.exec(content)?.[1] ?? "");
      while (row.length < column) row.push("");
      row[column] = /\bt="s"/.test(attributes) ? texts[Number(value)] ?? "" : value;
    }
    rows.push(row);
    if (rows.length > MAX_ROWS + 50) break;
  }
  return rows;
}

const words = (text: string) => text.toLowerCase().replaceAll("ł", "l").replaceAll("ı", "i").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9#]+/g, " ").trim();

/** The header is the first line with several texts. Some exports write a title above it. */
export function toTable(lines: string[][]): Table | null {
  const filled = lines.map((line) => line.map((cell) => cell.trim())).filter((line) => line.some(Boolean));
  const width = Math.max(0, ...filled.slice(0, 30).map((line) => line.filter(Boolean).length));
  const at = filled.findIndex((line) => line.filter((cell) => /[a-z]/i.test(cell)).length >= Math.max(2, width / 2));
  return at < 0 || at === filled.length - 1 ? null : { header: filled[at], rows: filled.slice(at + 1) };
}

export const FIELDS = ["day", "sales", "order", "product", "qty", "goods", "shipping", "carrier", "packaging", "payment", "refund", "status", "buyer", "stock"] as const;
export type Field = (typeof FIELDS)[number];
export type Mapping = Partial<Record<Field, number>>;

// The best names first. Without accents, in English, Polish, German and Turkish.
const NAMES: Record<Field, string[]> = {
  day: ["order date", "date", "data zamowienia", "data", "datum", "tarih", "date created", "created", "occurred at", "paid"],
  sales: ["net sales", "n revenue", "net revenue", "sales", "line total", "revenue", "order total", "subtotal", "total", "amount", "sprzedaz", "wartosc", "kwota", "suma", "umsatz", "betrag", "tutar", "toplam"],
  order: ["order #", "order id", "order number", "order", "numer zamowienia", "nr zamowienia", "zamowienie", "bestellnummer", "siparis no", "siparis", "number", "id"],
  product: ["product name", "item name", "product s", "product", "item", "nazwa produktu", "produkt", "towar", "artikel", "urun", "sku", "name", "nazwa"],
  qty: ["quantity", "qty", "items sold", "pieces", "units", "ilosc", "sztuk", "liczba sztuk", "menge", "adet"],
  goods: ["purchase price", "unit cost", "cost of goods", "cogs", "product cost", "cost price", "cena zakupu", "koszt zakupu", "koszt towaru", "einkaufspreis", "alis fiyati", "maliyet", "koszt", "cost"],
  shipping: ["shipping paid", "delivery paid", "shipping collected", "shipping total", "shipping", "delivery", "dostawa", "wysylka", "versand", "kargo ucreti"],
  carrier: ["shipping cost", "delivery cost", "courier cost", "carrier", "courier", "koszt dostawy", "koszt wysylki", "kurier", "versandkosten", "kargo maliyeti"],
  packaging: ["packaging", "opakowanie", "koszt opakowania", "verpackung", "ambalaj", "paketleme"],
  payment: ["payment fee", "transaction fee", "fee", "prowizja", "oplata za platnosc", "gebuhr", "komisyon"],
  refund: ["refund amount", "refunded", "refund", "returned", "zwrot", "erstattung", "iade"],
  status: ["order status", "status", "durum"],
  buyer: ["customer email", "customer", "buyer", "email", "e mail", "klient", "kunde", "musteri"],
  stock: ["stock", "in stock", "stan magazynowy", "magazyn", "lagerbestand", "stok"],
};

/** Finds the columns by their names. A column is used once, and a person can change every choice. */
export function guess(header: string[]): Mapping {
  const found: { field: Field; column: number; score: number }[] = [];
  header.forEach((title, column) => {
    const name = words(title);
    if (!name || name.includes("formatted")) return;
    for (const field of FIELDS) NAMES[field].forEach((known, rank) => {
      const score = name === known ? 200 - rank : ` ${name} `.includes(` ${known} `) ? 100 - rank - name.length / 10 : 0;
      if (score) found.push({ field, column, score });
    });
  });
  const mapping: Mapping = {}, used = new Set<number>();
  for (const { field, column } of found.sort((a, b) => b.score - a.score)) if (mapping[field] === undefined && !used.has(column)) { mapping[field] = column; used.add(column); }
  return mapping;
}

/** The name says whether the cost is for one piece or for the whole row. */
export const forOnePiece = (title: string) => !/total|cogs|cost of goods|razem|suma|wartosc|toplam/.test(words(title));

/** "1 234,56 zł", "1,234.56" and "-12.5" as a number. */
export function amount(text: string): number | null {
  let value = text.replace(/[\s\u00a0\u202f']/g, "").replace(/[^\d.,()-]/g, "");
  const minus = /^\(.*\)$/.test(value) || value.startsWith("-") || value.endsWith("-");
  value = value.replace(/[()-]/g, "").replace(/^[.,]+|[.,]+$/g, "");
  if (!/\d/.test(value)) return null;
  const last = Math.max(value.lastIndexOf(","), value.lastIndexOf("."));
  if (last >= 0) {
    const mark = value[last], once = value.indexOf(mark) === last, tail = value.length - last - 1;
    // One separator before exactly three digits splits thousands, unless the number starts with zero.
    const decimal = once && (tail !== 3 || /^0?[.,]/.test(value) || /[.,]/.test(value.slice(0, last)));
    value = decimal ? value.slice(0, last).replace(/[.,]/g, "") + "." + value.slice(last + 1) : value.replace(/[.,]/g, "");
  }
  const number = Number(value);
  return Number.isFinite(number) ? (minus ? -number : number) : null;
}

const iso = (year: number, month: number, day: number) => {
  const date = new Date(Date.UTC(year, month - 1, day));
  return year > 1999 && year < 2100 && date.getUTCMonth() === month - 1 && date.getUTCDate() === day ? date.toISOString().slice(0, 10) : null;
};

/** Reads the days of a whole column: 03/04 is only clear when another row has a day above 12. */
export function dayReader(column: string[]): (text: string) => string | null {
  const american = column.some((text) => { const parts = /^(\d{1,2})[/](\d{1,2})[/]\d{4}/.exec(text); return !!parts && Number(parts[2]) > 12; });
  return (text) => {
    let parts = /^(\d{4})[-./](\d{1,2})[-./](\d{1,2})/.exec(text);
    if (parts) return iso(Number(parts[1]), Number(parts[2]), Number(parts[3]));
    parts = /^(\d{1,2})[-./](\d{1,2})[-./](\d{4})/.exec(text);
    if (parts) return american && text.includes("/") ? iso(Number(parts[3]), Number(parts[1]), Number(parts[2])) : iso(Number(parts[3]), Number(parts[2]), Number(parts[1]));
    if (/^\d{5}([.,]\d+)?$/.test(text)) return new Date(Date.UTC(1899, 11, 30) + Math.floor(Number(text.replace(",", "."))) * 86_400_000).toISOString().slice(0, 10); // a day in Excel
    const named = /[a-z]{3}/i.test(text) ? new Date(text) : null;
    return named && !Number.isNaN(named.getTime()) ? iso(named.getFullYear(), named.getMonth() + 1, named.getDate()) : null;
  };
}

export type Row = { order: string; day: string; product: string; qty: number; sales: number; goods?: number; shipping?: number; carrier?: number; packaging?: number;
  payment?: number; refund?: number; buyer?: number; stock?: number };
export type Options = { vat: number; onePiece: boolean };
export type Read = { rows: Row[]; unreadable: number[]; cancelled: number; noCost: number };
const CANCELLED = /cancel|fail|pending|draft|trash|anulowan|nieudan|oczekuj|storn|iptal|bekle/;

/** Rows for the gateway. Buyers become numbers here, so no name and no e-mail leaves the browser. */
export function read(table: Table, mapping: Mapping, { vat, onePiece }: Options): Read {
  const cell = (row: string[], field: Field) => (mapping[field] === undefined ? "" : row[mapping[field]] ?? "");
  const day = dayReader(table.rows.map((row) => cell(row, "day")));
  const people = new Map<string, number>(), result: Read = { rows: [], unreadable: [], cancelled: 0, noCost: 0 };
  table.rows.forEach((line, index) => {
    if (CANCELLED.test(words(cell(line, "status")))) { result.cancelled += 1; return; }
    const when = day(cell(line, "day")), sold = amount(cell(line, "sales"));
    if (!when || sold === null) { result.unreadable.push(index + 2); return; } // the number of the line in the spreadsheet
    const net = (value: number) => Math.round((value * 100) / (1 + vat / 100));
    const money = (field: Field, count: (value: number) => number) => { const value = amount(cell(line, field)); return value === null ? undefined : count(Math.abs(value)); };
    const plain = (value: number) => Math.round(value * 100);
    const qty = Math.max(1, Math.round(amount(cell(line, "qty")) ?? 1)), name = cell(line, "buyer").toLowerCase(), stock = amount(cell(line, "stock"));
    if (name && !people.has(name)) people.set(name, people.size + 1);
    const goods = money("goods", (value) => plain(value * (onePiece ? qty : 1)));
    if (goods === undefined) result.noCost += 1;
    const refund = (money("refund", net) ?? 0) + (sold < 0 ? net(-sold) : 0);
    result.rows.push(JSON.parse(JSON.stringify({ // leaves out what is not known
      order: (cell(line, "order") || `row ${index + 2}`).slice(0, 60), day: when, product: cell(line, "product").slice(0, 120), qty, sales: Math.max(0, net(sold)), goods,
      shipping: money("shipping", net), carrier: money("carrier", plain), packaging: money("packaging", plain), payment: money("payment", plain),
      refund: refund || undefined, buyer: people.get(name), stock: stock === null || stock < 0 ? undefined : Math.round(stock) })));
  });
  return result;
}

// The names in the template are read like those of any other file.
export const TEMPLATE = ["Order number;Date;Product;Pieces;Sales with VAT;Purchase price of one piece;Delivery paid by the customer;Delivery cost;Packaging;Payment fee;Refund;Stock", // i18n-ignore
  "1001;2026-12-01;Ceramic mug;2;98,00;16,00;14,99;13,50;1,50;1,70;0;40", "1001;2026-12-01;Green tea 100 g;1;25,00;9,00;;;;;0;12", "1002;2026-12-02;Steel kettle;1;189,00;112,00;0;13,50;1,50;2,80;0;7"].join("\r\n") + "\r\n";
