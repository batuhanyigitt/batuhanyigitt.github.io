import Link from "next/link";
import { Filters, NoStore, PageHead, Problem } from "@/components/blocks";
import { HowTo } from "@/components/how-to";
import { PrintButton } from "@/components/print-button";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg, type Translate } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { ExplainBooks } from "./explain-books";
import { NoOrders } from "./no-orders";

export const generateMetadata = () => titled(msg("Income and costs"));

type Amounts = Record<"sales" | "shipping" | "refunds" | "income" | "goods" | "delivery" | "packaging" | "payment" | "ads" | "software" | "rent" | "people" | "other" | "turnover" | "gross_profit" | "result" | "tax" | "insurance" | "left" | "orders" | "no_cost" | "no_cost_sales", number>;
type Row = Amounts & { month: string; partial: "now" | "start" | null };
type Report = { rows: Row[]; totals: Amounts; tax_form: string | null; empty: boolean };
const COUNTS = [3, 6, 12, 24];

/** One month like an accountant writes it: what came in, what went out, and a double line under what is left. */
function Sheet({ row, before, taxed, t }: { row: Row; before?: Row; taxed: boolean; t: Translate }) {
  const all = (name: keyof Amounts, sign = 1) => ({ name, now: sign * row[name], then: before && sign * before[name] });
  const money: Record<string, string> = { sales: t("Products sold"), shipping: t("Delivery paid by shoppers"), refunds: t("Money returned"), income: t("Other income"),
    goods: t("Purchase of goods"), delivery: t("Delivery company"), packaging: t("Packaging"), payment: t("Payment fees"), ads: t("Ads"), software: t("Software and subscriptions"),
    rent: t("Rent and bills"), people: t("Salaries"), other: t("Other"), turnover: t("Income"), gross_profit: t("Left after goods"), result: t("Result before income tax"),
    tax: t("Income tax (estimate)"), insurance: t("ZUS and health insurance"), left: t("Left for you") };
  const share = (value: number) => t.percent(row.turnover > 0 ? value / row.turnover : null);
  const line = ({ name, now, then }: ReturnType<typeof all>, kind = "") => (kind || now || then) ? <tr key={name} className={kind || undefined}>
    <th scope="row">{money[name]}</th><td className="num">{t.money(now)}</td><td className="num quiet share">{share(now)}</td>
    {before && <td className="num quiet">{then === undefined ? "" : t.money(then)}</td>}</tr> : null;
  return <section className="card sheet" aria-labelledby="sheet-h">
    <h2 id="sheet-h">{t.month(row.month)}{row.partial === "now" && <span className="muted"> · {t("so far")}</span>}</h2>
    <table><thead><tr><th>{t("Without VAT")}</th><th className="num">{t("Amount")}</th><th className="num share">{t("Share of income")}</th>
      {before && <th className="num">{t.month(before.month, true)}</th>}</tr></thead>
      <tbody>
        {line(all("sales"))}{line(all("shipping"))}{line(all("refunds", -1))}{line(all("income"))}{line(all("turnover"), "sum-row")}
        {line(all("goods", -1))}{line(all("gross_profit"), "sum-row")}
        {(["delivery", "packaging", "payment", "ads", "software", "rent", "people", "other"] as const).map(name => line(all(name, -1)))}
        {line(all("result"), taxed ? "sum-row" : "last-row")}
        {taxed && <>{line(all("tax", -1))}{line(all("insurance", -1))}{line(all("left"), "last-row")}</>}
      </tbody></table>
    {!taxed && <p className="muted small" style={{ marginTop: 14 }}>{t("Income tax is not taken off yet.")} <Link href="/books/taxes#settings">{t("Say how you pay tax")}</Link></p>}
  </section>;
}

export default async function BooksPage({ searchParams }: { searchParams: Promise<{ months?: string; month?: string }> }) {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const chosen = await searchParams;
  const count = COUNTS.includes(Number(chosen.months)) ? Number(chosen.months) : 6;
  const head = <PageHead title={t("Income and costs")} lead={t("What came in, what went out and what is left, month by month. The same figures your accountant asks for.")} />;
  const report = await attempt<Report>(`/stores/${store.id}/accounting?months=${count}`);
  if (report instanceof GatewayError) return <>{head}<Problem error={report} /></>;
  const { rows, totals, tax_form } = report;
  if (report.empty && !totals.turnover && !totals.result) return <>{head}<NoOrders store={store} t={t} /></>;
  const taxed = tax_form !== null;
  const last = rows.findLastIndex(row => !row.partial);
  const found = rows.findIndex(row => row.month.slice(0, 7) === chosen.month);
  const index = found >= 0 ? found : last >= 0 ? last : rows.length - 1;
  const row = rows[index];
  const costs = totals.turnover - totals.result;
  const link = (month: string) => `/books?months=${count}&month=${month.slice(0, 7)}`;

  return <>{head}
    <div className="row between"><Filters current={String(count)} items={COUNTS.map(value => ({ href: `/books?months=${value}`, value: String(value), label: t.n(value, "{n} month", "{n} months") }))} /><PrintButton /></div>
    <div className="stack">
      <HowTo page="books" />
      <div className="grid narrow">
        <section className="card stat"><h2>{taxed ? t("Left for you") : t("Result before income tax")}</h2><span className="value">{t.money(taxed ? totals.left : totals.result)}</span>
          <span className="hint">{t("In {period}.", { period: t.n(rows.length, "{n} month", "{n} months") })}</span></section>
        <section className="card stat"><h2>{t("Income")}</h2><span className="value">{t.money(totals.turnover)}</span><span className="hint">{t.n(totals.orders, "{n} order", "{n} orders")}</span></section>
        <section className="card stat"><h2>{t("All costs")}</h2><span className="value">{t.money(costs)}</span><span className="hint">{t("From each 100 PLN of income, {amount}.", { amount: totals.turnover > 0 ? t.money(Math.round((costs / totals.turnover) * 10_000)) : "—" })}</span></section>
        {taxed && <section className="card stat"><h2>{t("Tax and insurance")}</h2><span className="value">{t.money(totals.tax + totals.insurance)}</span><span className="hint"><Link href="/books/taxes">{t("See when to pay")}</Link></span></section>}
      </div>
      {totals.no_cost > 0 && <p className="note">{t.n(totals.no_cost, "{n} order has a product without a purchase price, so the result looks better than it is.", "{n} orders have a product without a purchase price, so the result looks better than it is.")}{" "}
        <Link href={store.kind === "test" ? "/products" : "/costs/orders"}>{t("Enter the costs")}</Link></p>}
      <ExplainBooks key={store.id} store={store.id} on={store.capabilities.ai} />
      <div className="two-sides">
        <Sheet row={row} before={index > 0 && !rows[index - 1].partial ? rows[index - 1] : undefined} taxed={taxed} t={t} />
        <section aria-labelledby="months-h"><h2 id="months-h">{t("Month by month")}</h2>
          <div className="table-wrap"><table className="cards"><thead><tr><th>{t("Month")}</th><th className="num">{t("Income")}</th><th className="num">{t("All costs")}</th><th className="num">{taxed ? t("Left for you") : t("Result")}</th></tr></thead>
            <tbody>{[...rows].reverse().map(item => <tr key={item.month}>
              <td><Link href={link(item.month)} scroll={false} aria-current={item === row ? "true" : undefined}><strong>{t.month(item.month)}</strong></Link>{item.partial === "now" && <span className="muted small"> · {t("so far")}</span>}</td>
              <td className="num" data-label={t("Income")}>{t.money(item.turnover)}</td><td className="num" data-label={t("All costs")}>{t.money(item.result - item.turnover)}</td>
              <td className="num" data-label={taxed ? t("Left for you") : t("Result")}><strong>{t.money(taxed ? item.left : item.result)}</strong></td></tr>)}</tbody></table></div>
          <p className="muted small no-print" style={{ marginTop: 10 }}>{t("Press a month to see its sheet.")}</p>
          <section className="card stack no-print" style={{ marginTop: 16 }} aria-labelledby="file-h"><h2 id="file-h">{t("A file for your accountant")}</h2>
            <p>{t("Every sale, return, bill and cost of {month}, with VAT, in one table.", { month: t.month(row.month) })}</p>
            <div className="row"><a className="button" href={`/books/csv?month=${row.month.slice(0, 7)}`} download>{t("Download the file (CSV)")}</a></div></section>
        </section>
      </div>
    </div></>;
}
