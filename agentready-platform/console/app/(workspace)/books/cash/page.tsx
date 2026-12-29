import Link from "next/link";
import { BalanceChart, type Point } from "@/components/balance-chart";
import { Filters, NoStore, PageHead, Problem } from "@/components/blocks";
import { HowTo } from "@/components/how-to";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg, type Translate } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import type { Settings } from "../actions";
import { NoOrders } from "../no-orders";
import { CashForm } from "./form";

export const generateMetadata = () => titled(msg("Cash flow"));

type Flow = { month: string; opening: number; closing: number } & Record<"sales" | "income" | "goods" | "orders" | "costs" | "vat" | "tax" | "owner", number>;
type Page = { settings: Settings; known: boolean; empty: boolean; today: string; points: Point[]; low: number; low_on: string; end: number; rows: Flow[]; basis: "months" | "days";
  overdue_in: number; free: number | null; weak: { low: number; low_on: string; end: number; points: Point[] } };
const AHEAD = [3, 6, 12];

/** The answer to the only question of this page, in one or two sentences. */
function Verdict({ page, t }: { page: Page; t: Translate }) {
  const day = t.day(page.low_on), low = t.money(page.low);
  const short = page.low < 0, thin = page.low < page.settings.reserve;
  return <section className="card stack" aria-labelledby="verdict-h">
    <h2 id="verdict-h" className={short ? "result loss" : "result"}>{short ? t("On {day} you are short of {amount}.", { day, amount: t.money(-page.low) })
      : thin ? t("The money is enough, but on {day} only {amount} is left.", { day, amount: low }) : t("The money is enough. On the lowest day, {day}, you still have {amount}.", { day, amount: low })}</h2>
    <p>{(page.free ?? 0) > 0 && <>{page.settings.reserve > 0 ? t("Today you could take out {amount}, pay everything and still keep {reserve}.", { amount: t.money(page.free ?? 0), reserve: t.money(page.settings.reserve) }) : t("Today you could take out {amount} and still pay everything.", { amount: t.money(page.free ?? 0) })} </>}
      {page.weak.low < 0 && !short ? t("With 20% fewer orders you would be short of {amount} on {day}.", { amount: t.money(-page.weak.low), day: t.day(page.weak.low_on) })
        : t("With 20% fewer orders the lowest would be {amount} on {day}.", { amount: t.money(page.weak.low), day: t.day(page.weak.low_on) })}</p>
    {(short || thin) && <><p><strong>{t("What helps, from the easiest:")}</strong></p><ul className="steps">
      {page.overdue_in > 0 && <li><Link href="/books/bills">{t("Ask for the {amount} that others owe you.", { amount: t.money(page.overdue_in) })}</Link></li>}
      <li><Link href="/pricing?view=stock">{t("Order a little less stock, and first the products that sell.")}</Link></li>
      <li><Link href="/books/bills">{t("Ask a supplier for a later day to pay.")}</Link></li>
      <li><Link href="/books/afford?kind=loan">{t("Count what a loan would cost.")}</Link></li></ul></>}
  </section>;
}

export default async function CashPage({ searchParams }: { searchParams: Promise<{ months?: string }> }) {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const chosen = Number((await searchParams).months);
  const ahead = AHEAD.includes(chosen) ? chosen : 3;
  const head = <PageHead title={t("Cash flow")} lead={t("Profit is not the same as money in the bank. Here you see each day when money comes and goes, before it happens.")} />;
  const page = await attempt<Page>(`/stores/${store.id}/accounting/cash?months=${ahead}`);
  if (page instanceof GatewayError) return <>{head}<Problem error={page} /></>;
  if (page.empty && !page.known) return <>{head}<NoOrders store={store} t={t} /></>;
  const { settings, rows } = page;
  const taxes = (row: Flow) => row.vat + row.tax;
  const some = (value: number) => (value ? t.money(value) : "—");
  const own = settings.owner_pay > 0;

  return <>{head}
    {page.known && <Filters current={String(ahead)} items={AHEAD.map(value => ({ href: `/books/cash?months=${value}`, value: String(value), label: t.n(value, "{n} month ahead", "{n} months ahead") }))} />}
    <div className="stack">
      {page.known ? <><Verdict page={page} t={t} />
        <section className="card"><BalanceChart key={`${store.id}-${ahead}`} title={t("Money in the bank")} points={page.points} weak={page.weak.points} low={{ day: page.low_on, balance: page.low }} /></section></>
        : <section className="card stack" aria-labelledby="first-h"><h2 id="first-h">{t("How much money is in the bank today?")}</h2>
          <p>{t("Type it once, and the page shows whether it is enough for your bills, stock and taxes.")}</p><CashForm store={store.id} settings={settings} short /></section>}
      <section aria-labelledby="flows-h"><h2 id="flows-h">{t("What comes and goes")}</h2>
        <div className="table-wrap"><table className="cards dense"><thead><tr><th>{t("Month")}</th><th className="num">{t("From buyers")}</th><th className="num">{t("New stock")}</th><th className="num">{t("Sending orders")}</th>
          <th className="num">{t("Bills and costs")}</th><th className="num">{t("Taxes")}</th>{own && <th className="num">{t("For you")}</th>}{page.known && <th className="num">{t("Left at the end")}</th>}</tr></thead>
          <tbody>{rows.map(row => <tr key={row.month}><td><strong>{t.month(row.month)}</strong>{row === rows[0] && <span className="muted small"> · {t("from today")}</span>}</td>
            <td className="num" data-label={t("From buyers")}>{t.money(row.sales + row.income)}</td><td className="num" data-label={t("New stock")}>{t.money(row.goods)}</td>
            <td className="num" data-label={t("Sending orders")}>{t.money(row.orders)}</td><td className="num" data-label={t("Bills and costs")}>{some(row.costs)}</td>
            <td className="num" data-label={t("Taxes")}>{some(taxes(row))}</td>{own && <td className="num" data-label={t("For you")}>{some(row.owner)}</td>}
            {page.known && <td className="num" data-label={t("Left at the end")}><strong>{t.money(row.closing)}</strong></td>}</tr>)}</tbody></table></div>
        <p className="muted small" style={{ marginTop: 10 }}>{page.basis === "months" ? t("Orders are counted from your months so far, with VAT. Sold goods are bought again.")
          : t("Orders are counted from the last 30 days, because the shop has less than three full months.")}{" "}
          {page.overdue_in > 0 && t("{amount} that others owe you is late, so it is not counted.", { amount: t.money(page.overdue_in) })}</p></section>
      <HowTo page="cash" />
      {page.known && <section className="card stack" aria-labelledby="yours-h"><h2 id="yours-h">{t("Your numbers")}</h2>
        <p className="muted">{settings.cash_on && t("You typed the money in the bank on {day}. The newer it is, the better the page works.", { day: t.day(settings.cash_on) })}</p>
        <CashForm store={store.id} settings={settings} /></section>}
    </div></>;
}
