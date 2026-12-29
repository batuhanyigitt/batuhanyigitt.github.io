import type { Translate } from "@/lib/i18n";

export type Deadline = { kind: "vat" | "tax" | "zus"; for: string; to: string; amount: number; on: string; running: boolean };

/** Days to pay, the nearest first: a leaf of a calendar, what it is, and how much. */
export function DateList({ items, regular = [], t }: { items: Deadline[]; regular?: { name: string; gross: number; on: string }[]; t: Translate }) {
  const names = { vat: t("VAT"), tax: t("Income tax"), zus: t("ZUS and health insurance") };
  const rows = [...items.map(item => ({ on: item.on, amount: item.amount, title: names[item.kind], text: `${item.for === item.to ? t.month(item.for) : `${t.month(item.for, true)} – ${t.month(item.to)}`}${item.running ? ` · ${t("so far, the month still runs")}` : ""}` })),
    ...regular.map(item => ({ on: item.on, amount: item.gross, title: item.name, text: t("Every month") }))].sort((one, two) => one.on.localeCompare(two.on));
  return <ul className="dates">{rows.map((row, index) => <li key={index}>
    <time dateTime={row.on}>{Number(row.on.slice(8))}<small>{t.month(row.on, true)}</small></time>
    <div><strong>{row.title}</strong><p>{row.text}</p></div><span className="num">{t.money(row.amount)}</span></li>)}</ul>;
}
