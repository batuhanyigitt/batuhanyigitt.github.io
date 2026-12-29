import Link from "next/link";
import { Badge, Filters, NoStore, PageHead, Problem } from "@/components/blocks";
import { DailyChart, type Column } from "@/components/daily-chart";
import { HowTo } from "@/components/how-to";
import { PrintButton } from "@/components/print-button";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";

export const generateMetadata = () => titled(msg("Months and forecast"));

type Totals = { orders: number; revenue: number; profit: number; other: number; kept: number };
type Month = Totals & { month: string; partial: "now" | "start" | null; margin_percent: number | null };
type Guess = Totals & { month: string; orders_low: number; orders_high: number; kept_low: number; kept_high: number };
type Need = { sku: string; label: string; need: number; stock: number | null; order: number | null };
type Report = { rows: Month[]; incomplete: number } & Partial<{
  opened: string; from: string; totals: Totals; margin_percent: number | null; previous: Totals | null; full_months: number;
  best: string | null; weakest: string | null; more_orders: boolean; needs: Need[];
}> & { forecast: { rows: Guess[]; totals: Totals; error_percent: number; season: boolean; order_profit: number;
  this_month: { orders: number; revenue: number; profit: number } } | null };
const PAST = [3, 6, 9, 12, 24];
const AHEAD = [1, 3, 6, 12];

export default async function MonthsPage({ searchParams }: { searchParams: Promise<{ months?: string; ahead?: string }> }) {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const chosen = await searchParams;
  const months = PAST.includes(Number(chosen.months)) ? Number(chosen.months) : 12;
  const ahead = AHEAD.includes(Number(chosen.ahead)) ? Number(chosen.ahead) : 3;
  const head = <><PageHead title={t("Months and forecast")}
    lead={t("What each month earned, and what the next months may bring if nothing changes.")} /></>;
  const report = await attempt<Report>(`/stores/${store.id}/months?months=${months}&ahead=${ahead}`);
  if (report instanceof GatewayError) return <>{head}<Problem error={report} /></>;
  const { rows, forecast, totals, previous } = report;
  if (!rows.length || !totals) return <>{head}<section className="card stack"><h2>{t("No orders to calculate yet")}</h2>
    <p>{store.kind === "test" ? t("Create test orders first. It takes one click.") : t("Connect your WooCommerce shop, enter the product costs, and the profit appears here.")}</p>
    <div className="row"><Link className="button" href={store.kind === "test" ? "/products?view=orders" : "/connection"}>{store.kind === "test" ? t("Create test orders") : t("Connect the shop")}</Link></div></section></>;

  const other = totals.other > 0 || (forecast?.totals.other ?? 0) > 0;
  const full = rows.filter(row => !row.partial);
  const average = full.length ? Math.round(full.reduce((sum, row) => sum + row.kept, 0) / full.length) : null;
  const change = previous ? totals.kept - previous.kept : null;
  const kept = other ? t("Left after all costs") : t("Profit");
  const of = (value: number, low: number, high: number) => <span style={{ whiteSpace: "nowrap" }}>{value}<span className="muted small"> ({low}–{high})</span></span>;
  const columns: Column[] = [
    ...rows.map(row => ({ tick: t.month(row.month, true), label: t.month(row.month) + (row.partial === "now" ? ` · ${t("so far")}` : ""),
      profit: row.kept, revenue: row.revenue, orders: row.orders })),
    ...(forecast?.rows ?? []).map(row => ({ tick: t.month(row.month, true), label: `${t.month(row.month)} · ${t("forecast")}`,
      profit: row.kept, revenue: row.revenue, orders: row.orders, low: row.kept_low, high: row.kept_high }))];
  const toBuy = (report.needs ?? []).filter(item => item.need > 0);
  const now = rows[rows.length - 1];

  return <>{head}
    <div className="row between"><div className="stack tight">
      <div className="row"><span className="muted small">{t("Look back")}</span><Filters current={String(months)} items={PAST.map(value => ({
        href: `/profit/months?months=${value}&ahead=${ahead}`, value: String(value), label: t.n(value, "{n} month", "{n} months") }))} /></div>
      <div className="row"><span className="muted small">{t("Look ahead")}</span><Filters current={String(ahead)} items={AHEAD.map(value => ({
        href: `/profit/months?months=${months}&ahead=${value}`, value: String(value), label: t.n(value, "{n} month", "{n} months") }))} /></div>
    </div><PrintButton /></div>
    <div className="stack">
      <HowTo page="months" />
      <div className="grid narrow">
        <section className="card stat"><h2>{kept}</h2><span className="value">{t.money(totals.kept)}</span>
          <span className="hint">{change === null ? t("Since {month}.", { month: t.month(rows[0].month) })
            : change >= 0 ? t("▲ {amount} more than in the same days before", { amount: t.money(change) })
              : t("▼ {amount} less than in the same days before", { amount: t.money(-change) })}</span></section>
        <section className="card stat"><h2>{t("Sales without VAT")}</h2><span className="value">{t.money(totals.revenue)}</span>
          <span className="hint">{t.n(totals.orders, "{n} order", "{n} orders")}</span></section>
        {average !== null && <section className="card stat"><h2>{t("Usual month")}</h2><span className="value">{t.money(average)}</span>
          <span className="hint">{t.n(Math.round(full.reduce((sum, row) => sum + row.orders, 0) / full.length), "{n} order", "{n} orders")}</span></section>}
        {report.best && report.weakest && <section className="card stat"><h2>{t("Best month")}</h2><span className="value">{t.month(report.best, true)} {report.best.slice(0, 4)}</span>
          <span className="hint">{t("Weakest: {month}", { month: t.month(report.weakest) })}</span></section>}
      </div>
      {report.incomplete > 0 && <p className="note">{t.n(report.incomplete, "{n} order is not counted, because a product in it has no cost.", "{n} orders are not counted, because a product in them has no cost.")}{" "}
        <Link href={store.kind === "test" ? "/products" : "/costs/orders"}>{t("Enter the costs")}</Link></p>}
      {report.more_orders && <p className="note">{t("Only the latest 30,000 orders are included.")}</p>}
      <section className="card stack">
        <DailyChart key={`${store.id}-${months}-${ahead}`} columns={columns} title={other ? t("Left after all costs, per month") : t("Profit per month")} />
        {forecast && <p className="muted small">{t("Pale columns are the forecast. The thin line shows the likely range.")}</p>}
      </section>
      <section className="card stack" aria-labelledby="next-h"><h2 id="next-h">{t("What comes next")}</h2>
        {forecast ? <>
          <p><strong>{ahead === 1 ? t("If nothing changes, next month brings about {orders} orders and {amount}.", { orders: forecast.totals.orders, amount: t.money(forecast.totals.kept) })
            : t("If nothing changes, the next {n} months bring about {orders} orders and {amount}.", { n: ahead, orders: forecast.totals.orders, amount: t.money(forecast.totals.kept) })}</strong>{" "}
            {t("{month} should end with about {orders} orders. {done} are already sold.", { month: t.month(now.month), orders: forecast.this_month.orders, done: now.orders })}</p>
          <div className="table-wrap"><table className="cards">
            <thead><tr><th>{t("Month")}</th><th className="num">{t("Orders (likely range)")}</th><th className="num">{t("Sales without VAT")}</th><th className="num">{kept}</th><th className="num">{t("Likely range")}</th></tr></thead>
            <tbody>{forecast.rows.map(row => <tr key={row.month}><td><strong>{t.month(row.month)}</strong></td><td className="num" data-label={t("Orders (likely range)")}>{of(row.orders, row.orders_low, row.orders_high)}</td>
              <td className="num" data-label={t("Sales without VAT")}>{t.money(row.revenue)}</td><td className="num" data-label={kept}>{t.money(row.kept)}</td><td className="num" data-label={t("Likely range")}>{t.money(row.kept_low)} – {t.money(row.kept_high)}</td></tr>)}</tbody>
          </table></div>
          <p className="muted small">{t("How sure is it? This way of counting is usually wrong by about {percent}% in one month of this shop.", { percent: forecast.error_percent })}{" "}
            {forecast.season ? t("It knows the strong and weak months of the last year.") : t("The shop has less than a year of sales, so it does not know Christmas, holidays and other seasons yet.")}</p>
        </> : <p>{t.n(report.full_months ?? 0, "Three full months of sales are needed for a forecast. There is {n} so far.", "Three full months of sales are needed for a forecast. There are {n} so far.")}</p>}
      </section>
      {toBuy.length > 0 && <section aria-labelledby="buy-h"><h2 id="buy-h">{ahead === 1 ? t("What to buy for next month") : t("What to buy for the next {n} months", { n: ahead })}</h2>
        <div className="table-wrap"><table className="cards">
          <thead><tr><th>{t("Product")}</th><th className="num">{t("Pieces you will probably sell")}</th><th className="num">{t("In stock")}</th><th className="num">{t("Buy")}</th></tr></thead>
          <tbody>{toBuy.map(item => <tr key={item.sku}><td><strong>{item.label || item.sku}</strong></td><td className="num" data-label={t("Pieces you will probably sell")}>{item.need}</td><td className="num" data-label={t("In stock")}>{item.stock ?? "—"}</td>
            <td className="num" data-label={t("Buy")}>{item.order === null ? "—" : item.order > 0 ? <Badge tone="warn">{item.order}</Badge> : t("Enough")}</td></tr>)}</tbody>
        </table></div>
        <p className="muted small" style={{ marginTop: 8 }}>{t("Counted from what shoppers bought in the last three full months.")} <Link href="/pricing?view=stock">{t("See the stock")}</Link></p></section>}
      <section aria-labelledby="months-h"><h2 id="months-h">{t("Month by month")}</h2>
        <div className="table-wrap"><table className="cards">
          <thead><tr><th>{t("Month")}</th><th className="num">{t("Orders")}</th><th className="num">{t("Sales without VAT")}</th><th className="num">{t("Profit")}</th>
            {other && <><th className="num">{t("Other costs")}</th><th className="num">{t("Left after all costs")}</th></>}<th className="num">{t("Margin")}</th></tr></thead>
          <tbody>{[...rows].reverse().map(row => <tr key={row.month}><td><strong>{t.month(row.month)}</strong>{row.partial && <span className="muted small"> · {row.partial === "now" ? t("so far") : t("from {day}", { day: t.day(report.opened ?? row.month) })}</span>}</td>
            <td className="num" data-label={t("Orders")}>{row.orders}</td><td className="num" data-label={t("Sales without VAT")}>{t.money(row.revenue)}</td>
            <td className="num" data-label={t("Profit")}>{!other && row.profit < 0 ? <Badge tone="bad">{t.money(row.profit)}</Badge> : t.money(row.profit)}</td>
            {other && <><td className="num" data-label={t("Other costs")}>{t.money(-row.other)}</td><td className="num" data-label={t("Left after all costs")}>{row.kept < 0 ? <Badge tone="bad">{t.money(row.kept)}</Badge> : t.money(row.kept)}</td></>}
            <td className="num" data-label={t("Margin")}>{t.percent(row.margin_percent === null ? null : row.margin_percent / 100)}</td></tr>)}
            <tr><td><strong>{t("Together")}</strong></td><td className="num" data-label={t("Orders")}><strong>{totals.orders}</strong></td><td className="num" data-label={t("Sales without VAT")}><strong>{t.money(totals.revenue)}</strong></td><td className="num" data-label={t("Profit")}><strong>{t.money(totals.profit)}</strong></td>
              {other && <><td className="num" data-label={t("Other costs")}><strong>{t.money(-totals.other)}</strong></td><td className="num" data-label={t("Left after all costs")}><strong>{t.money(totals.kept)}</strong></td></>}
              <td className="num" data-label={t("Margin")}><strong>{t.percent(typeof report.margin_percent === "number" ? report.margin_percent / 100 : null)}</strong></td></tr></tbody>
        </table></div>
        {!other && <p className="muted small" style={{ marginTop: 8 }}>{t("Ads, rent and other costs are not included.")} <Link href="/costs">{t("Add them")}</Link></p>}</section>
    </div></>;
}
