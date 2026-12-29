"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { deleteFile, saveFile } from "@/app/(workspace)/calculator/actions";
import { useAction } from "@/components/action";
import { useT } from "@/components/i18n";
import { msg } from "@/lib/i18n";
import type { Source, Sources } from "@/lib/numbers";
import { decode, FIELDS, forOnePiece, guess, MAX_ROWS, parseCsv, read, readXlsx, TEMPLATE, toTable, type Field, type Mapping, type Table } from "@/lib/table";

/** The next page opens with the same source. */
const remember = (source: Source) => { document.cookie = `ar_source=${source};path=/;max-age=31536000;samesite=lax`; };

/** Where the numbers of a page come from: the connected shop, a file, or an example. */
export function SourceBar({ store, source, sources, path, canConnect, example = true }: { store: number; source: Source; sources: Sources; path: string;
  canConnect: boolean; example?: boolean }) {
  const t = useT();
  const router = useRouter();
  const [upload, setUpload] = useState(false);
  const { pending, run, notice } = useAction();
  const { file } = sources;
  const mark = (own: Source) => ({ "aria-current": !upload && source === own ? ("true" as const) : undefined, onClick: () => { remember(own); setUpload(false); } });
  return <section className="stack tight source-area" aria-labelledby="source-h">
    <h2 id="source-h">{t("Where do the numbers come from?")}</h2>
    <div className="sources">
      {sources.shop > 0 ? <Link href={`${path}?source=shop`} {...mark("shop")}><strong>{t("My shop")}</strong><span>{t.n(sources.shop, "{n} order arrived by itself", "{n} orders arrived by themselves")}</span></Link>
        : <Link href="/connection" className="empty"><strong>{t("My shop")}</strong><span>{canConnect ? t("Not connected yet. Connect it →") : t("Only shops that sell in PLN can be connected. Use a file.")}</span></Link>}
      {file ? <Link href={`${path}?source=file&days=0`} {...mark("file")}><strong>{t("My file")}</strong><span>{file.name} · {t.n(file.orders, "{n} order", "{n} orders")}</span></Link>
        : <button type="button" aria-pressed={upload} onClick={() => setUpload(true)}><strong>{t("My file")}</strong><span>{t("Upload a CSV or Excel file")}</span></button>}
      {example && <Link href={`${path}?source=example`} {...mark("example")}><strong>{t("Example")}</strong><span>{t("An invented coffee shop")}</span></Link>}
    </div>
    {file && source === "file" && !upload && <p className="row small"><span className="muted">{t("{from} to {to}", { from: t.day(file.from), to: t.day(file.to) })}</span>
      <button type="button" className="link-button" onClick={() => setUpload(true)}>{t("Upload another file")}</button>
      <button type="button" className="link-button" disabled={pending} onClick={() => run(() => deleteFile(store), () => { remember("example"); router.push(path); router.refresh(); })}>{t("Delete the file")}</button></p>}
    {notice}
    {upload && <Upload store={store} onClose={() => setUpload(false)} onSaved={() => { remember("file"); setUpload(false); router.push(`${path}?source=file&days=0`); router.refresh(); }} />}
  </section>;
}

const NAMES: Record<Field, string> = {
  day: msg("Date"), sales: msg("Sales"), order: msg("Order number"), product: msg("Product"), qty: msg("Pieces"), goods: msg("Purchase price"),
  shipping: msg("Delivery paid by the customer"), carrier: msg("What the delivery costs you"), packaging: msg("Packaging"), payment: msg("Payment fee"),
  refund: msg("Money returned"), status: msg("Status (cancelled orders are left out)"), buyer: msg("Customer (kept only as a number)"), stock: msg("Pieces in stock"),
};
const MAIN: Field[] = ["day", "sales", "order", "product", "qty", "goods"];

function Upload({ store, onClose, onSaved }: { store: number; onClose: () => void; onSaved: () => void }) {
  const t = useT();
  const picker = useRef<HTMLInputElement>(null);
  const [name, setName] = useState("");
  const [table, setTable] = useState<Table | null>(null);
  const [mapping, setMapping] = useState<Mapping>({});
  const [vat, setVat] = useState(23);
  const [onePiece, setOnePiece] = useState(true);
  const [share, setShare] = useState("60");
  const [error, setError] = useState("");
  const [over, setOver] = useState(false);
  const { pending, run, notice } = useAction();

  async function take(file: File | undefined) {
    if (!file) return;
    setError(""); setTable(null);
    if (file.size > 15_000_000) return setError(t("This file is larger than 15 MB. Export fewer months."));
    try {
      const bytes = new Uint8Array(await file.arrayBuffer());
      const found = toTable(bytes[0] === 0x50 && bytes[1] === 0x4b ? await readXlsx(bytes) : parseCsv(decode(bytes)));
      if (!found) return setError(t("There is no table in this file. The first line must name the columns, for example: Date, Order number, Product, Sales."));
      if (found.rows.length > MAX_ROWS) return setError(t("The file has more than 10,000 rows. Export fewer months."));
      const columns = guess(found.header);
      const sales = columns.sales === undefined ? "" : found.header[columns.sales].toLowerCase();
      setName(file.name.slice(0, 120)); setMapping(columns); setTable(found);
      setVat(/net|netto|n\. revenue/.test(sales) ? 0 : 23);
      setOnePiece(columns.goods === undefined || forOnePiece(found.header[columns.goods]));
    } catch {
      setError(t("This file could not be read. Save it as CSV or as .xlsx and try again."));
    }
  }

  const result = table && mapping.day !== undefined && mapping.sales !== undefined ? read(table, mapping, { vat, onePiece }) : null;
  const choose = (field: Field) => <label key={field} className="field">{t(NAMES[field])}{(field === "day" || field === "sales") && " *"}
    <select value={mapping[field] ?? ""} onChange={(event) => setMapping({ ...mapping, [field]: event.target.value === "" ? undefined : Number(event.target.value) })}>
      <option value="">{t("— not in the file —")}</option>
      {table?.header.map((title, index) => <option key={index} value={index}>{title || t("Column {n}", { n: index + 1 })}</option>)}
    </select></label>;

  return <section className="card stack upload" aria-label={t("Upload a file")}>
    {!table && <>
      <div className={over ? "drop over" : "drop"} onDragOver={(event) => { event.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
        onDrop={(event) => { event.preventDefault(); setOver(false); void take(event.dataTransfer.files[0]); }}>
        <strong>{t("Drop a CSV or Excel file here")}</strong>
        <span className="muted">{t("One row for each order or for each product. The columns can be in any order.")}</span>
        <button type="button" className="primary" onClick={() => picker.current?.click()}>{t("Choose a file")}</button>
        <input ref={picker} type="file" hidden accept=".csv,.txt,.tsv,.xlsx" aria-label={t("Choose a file")} onChange={(event) => void take(event.target.files?.[0])} />
      </div>
      <details className="more"><summary>{t("Where do I get such a file?")}</summary><ul className="steps">
        <li>{t("WooCommerce: open Analytics → Orders, choose the days and press Download.")}</li>
        <li>{t("Allegro, a warehouse program or accounting: export the sales as CSV or Excel.")}</li>
        <li>{t("Your own spreadsheet: save it as CSV or .xlsx. The first line names the columns.")}</li>
        <li><a href={`data:text/csv;charset=utf-8,${encodeURIComponent("\uFEFF" + TEMPLATE)}`} download="agentready-orders.csv">{t("Or download our template and fill it in.")}</a></li></ul></details>
    </>}
    {table && <>
      <div className="row between"><p><strong>{name}</strong> · {t.n(table.rows.length, "{n} row", "{n} rows")}</p>
        <button type="button" className="link-button" onClick={() => setTable(null)}>{t("Choose another file")}</button></div>
      <h3>{t("Are these the right columns?")}</h3>
      <div className="campaign-controls">{MAIN.map(choose)}</div>
      <details className="more"><summary>{t("More columns: delivery, fees, returns, stock")}</summary><div className="campaign-controls">{FIELDS.filter((field) => !MAIN.includes(field)).map(choose)}</div></details>
      <div className="campaign-controls">
        <label className="field">{t("The sales in the file are")}<select value={vat} onChange={(event) => setVat(Number(event.target.value))}>
          {[23, 8, 5, 19, 20, 21].map((rate) => <option key={rate} value={rate}>{t("with {rate}% VAT", { rate })}</option>)}<option value={0}>{t("without VAT")}</option></select></label>
        {mapping.goods !== undefined && <label className="field">{t("The purchase price is")}<select value={onePiece ? "one" : "row"} onChange={(event) => setOnePiece(event.target.value === "one")}>
          <option value="one">{t("for one piece")}</option><option value="row">{t("for the whole row")}</option></select></label>}
        {(mapping.goods === undefined || (result?.noCost ?? 0) > 0) && <label className="field">{t("What do you pay for goods? (% of the sales)")}
          <input type="number" min={0} max={100} value={share} onChange={(event) => setShare(event.target.value)} /></label>}
      </div>
      {mapping.goods === undefined && <p className="muted small">{t("The file has no purchase prices. We count this share of the sales instead. 60 means: you pay 60 for what you sell for 100, both without VAT.")}</p>}
      {result && result.rows.length > 0 && <div className="table-wrap"><table>
        <thead><tr><th>{t("Date")}</th><th>{t("Order number")}</th><th>{t("Product")}</th><th className="num">{t("Pieces")}</th><th className="num">{t("Sales without VAT")}</th><th className="num">{t("Cost of the goods")}</th></tr></thead>
        <tbody>{result.rows.slice(0, 3).map((row, index) => <tr key={index}><td>{t.day(row.day)}</td><td>{row.order}</td><td>{row.product || "—"}</td><td className="num">{row.qty}</td>
          <td className="num">{(row.sales / 100).toFixed(2)}</td><td className="num">{row.goods === undefined ? "—" : (row.goods / 100).toFixed(2)}</td></tr>)}</tbody></table></div>}
      {!result && <p className="note">{t("Choose the columns with the date and the sales.")}</p>}
      {result && result.unreadable.length > 0 && <p className={result.rows.length ? "muted small" : "alert"}>{t.n(result.unreadable.length, "{n} row has no readable date or amount and is left out.", "{n} rows have no readable date or amount and are left out.")}</p>}
      {result && result.cancelled > 0 && <p className="muted small">{t.n(result.cancelled, "{n} cancelled or unpaid order is left out.", "{n} cancelled or unpaid orders are left out.")}</p>}
      <p className="muted small">{t("Names and e-mails of customers stay in your browser. They are not sent.")}</p>
    </>}
    {error && <p className="alert" role="alert">{error}</p>}
    <div className="row">
      {table && <button type="button" className="primary" disabled={pending || !result?.rows.length} onClick={() => {
        const percent = result?.noCost && share !== "" ? Math.min(100, Math.max(0, Math.round(Number(share)))) : null;
        if (result) run(() => saveFile(store, { name, vat, goods_percent: percent, left_out: result.unreadable.length + result.cancelled, rows: result.rows }), () => onSaved());
      }}>{pending ? t("Saving…") : t("Use this file")}</button>}
      <button type="button" className="secondary" onClick={onClose}>{t("Cancel")}</button></div>
    {notice}
  </section>;
}
