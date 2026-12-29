import Link from "next/link";
import { Badge, Filters, NoStore, PageHead, Problem } from "@/components/blocks";
import { DailyChart, type Column } from "@/components/daily-chart";
import { HowTo } from "@/components/how-to";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg, type Translate } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { PrintButton } from "@/components/print-button";
import { ExplainProfit } from "./explain-profit";

export const generateMetadata = () => titled(msg("Profit"));

type Row = { sku: string; label: string; sold: number; revenue: number; profit: number; margin_percent: number | null };
type Report = {
  days: number; from: string; to: string; orders: number; incomplete: number; excluded: number; revenue: number; profit: number;
  shipping_collected: number; refunds: number; loss: number; goods: number; carrier: number; payment: number; packaging: number;
  margin_percent: number | null; losing_orders: number; more_orders: boolean;
  worst: { order_id: string; day: string; revenue: number; expenses: number; profit: number }[];
  previous: { orders: number; revenue: number; profit: number } | null;
  daily: { day: string; orders: number; revenue: number; profit: number }[];
  other_costs: { total: number; ads: number; items: { name: string; category: string; amount: number }[] };
  products: Row[]; missing_costs: { sku: string; label: string; sold: number }[];
};
const PERIODS = [7, 30, 90, 180, 365];

/** One column a day, or one a week when days would be too thin to read. */
function columns(report: Report, t: Translate): Column[] {
  const size = report.days > 31 ? 7 : 1;
  const groups: Column[] = [];
  // Counted from the last day, so the newest week is a full one.
  for (let end = report.daily.length; end > 0; end -= size) {
    const part = report.daily.slice(Math.max(0, end - size), end);
    const first = t.day(part[0].day);
    const sum = (key: "profit" | "revenue" | "orders") => part.reduce((total, item) => total + item[key], 0);
    groups.unshift({ tick: first, label: part.length === 1 ? first : `${first} – ${t.day(part[part.length - 1].day)}`,
      profit: sum("profit"), revenue: sum("revenue"), orders: sum("orders") });
  }
  return groups;
}

function ProductTable({ rows, t }: { rows: Row[]; t: Translate }) {
  return <div className="table-wrap"><table>
    <thead><tr><th>{t("Product")}</th><th className="num">{t("Sold")}</th><th className="num">{t("Sales without VAT")}</th>
      <th className="num">{t("Profit")}</th><th className="num">{t("Margin")}</th></tr></thead>
    <tbody>{rows.map(row => <tr key={row.sku}>
      <td>{row.label || row.sku}</td><td className="num">{row.sold}</td><td className="num">{t.money(row.revenue)}</td>
      <td className="num">{row.profit < 0 ? <Badge tone="bad">{t.money(row.profit)}</Badge> : t.money(row.profit)}</td>
      <td className="num">{t.percent(row.margin_percent === null ? null : row.margin_percent / 100)}</td>
    </tr>)}</tbody>
  </table></div>;
}

export default async function ProfitPage({ searchParams }: { searchParams: Promise<{ days?: string }> }) {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const chosen = Number((await searchParams).days);
  const days = PERIODS.includes(chosen) ? chosen : 30;
  const head = <><PageHead title={t("Profit")}
    lead={t("What is left after goods, delivery, packaging, payment fees and refunds. All amounts are without VAT.")} /></>;
  const report = await attempt<Report>(`/stores/${store.id}/profit?days=${days}`);
  if (report instanceof GatewayError) return <>{head}<Problem error={report} /></>;
  const filters = <Filters current={String(days)} items={PERIODS.map(value => ({ href: `/profit?days=${value}`, value: String(value),
    label: t("Last {days} days", { days: value }) }))} />;
  const costsPage = store.kind === "test" ? "/products" : report.incomplete ? "/costs/orders" : "/connection";
  const uncounted = report.incomplete > 0 && <p className="note">
    {t.n(report.incomplete, "{n} order is not counted, because a product in it has no cost.", "{n} orders are not counted, because a product in them has no cost.")}{" "}
    {t("Missing: {products}.", { products: report.missing_costs.slice(0, 5).map(item => item.label || item.sku).join(", ") })}{" "}
    <Link href={costsPage}>{t("Enter the costs")}</Link></p>;
  if (!report.orders) return <>{head}{filters}<div className="stack">{uncounted}<section className="card stack">
    <h2>{t("No orders to calculate yet")}</h2>
    <p>{store.kind === "test" ? t("Create test orders first. It takes one click.") : t("Connect your WooCommerce shop, enter the product costs, and the profit appears here.")}</p>
    <div className="row"><Link className="button" href={store.kind === "test" ? "/products?view=orders" : costsPage}>{store.kind === "test" ? t("Create test orders") : report.incomplete ? t("Enter the costs") : t("Connect the shop")}</Link></div>
  </section></div></>;

  const parts = columns(report, t);
  const best = report.products.slice(0, 5);
  const weakest = report.products.slice(5).slice(-5).reverse();
  const change = report.previous && report.profit - report.previous.profit;
  const share = (value: number) => t.percent(report.revenue > 0 ? value / report.revenue : null);
  const sold = report.revenue - report.shipping_collected + report.refunds;
  const money: [string, number][] = [
    [t("Products sold"), sold], [t("Delivery paid by shoppers"), report.shipping_collected], [t("Money returned"), -report.refunds],
    [t("Purchase of goods"), -report.goods], [t("Delivery company"), -report.carrier], [t("Payment fees"), -report.payment],
    [t("Packaging"), -report.packaging]];
  const other = report.other_costs;
  const margin = t.percent(report.margin_percent === null ? null : report.margin_percent / 100);
  const kept = report.profit - other.total;

  return <>
    {head}
    <div className="row between">{filters}<PrintButton /></div>
    <p className="print-only">{t.day(report.from)} – {t.day(report.to)}</p>
    <div className="stack">
      <HowTo page="profit" />
      <div className="grid narrow">
        <section className="card stat"><h2>{t("Profit")}</h2>
          <span className="value">{t.money(report.profit)}</span>
          <span className="hint">{change === null ? t("No earlier period to compare with.")
            : change >= 0 ? t("▲ {amount} more than in the {days} days before", { amount: t.money(change), days })
              : t("▼ {amount} less than in the {days} days before", { amount: t.money(-change), days })}</span></section>
        {other.total > 0 && <section className="card stat"><h2>{t("Left after all costs")}</h2>
          <span className="value">{t.money(kept)}</span>
          <span className="hint">{t("After {amount} of ads, rent and other costs.", { amount: t.money(other.total) })}</span></section>}
        <section className="card stat"><h2>{t("Sales without VAT")}</h2>
          <span className="value">{t.money(report.revenue)}</span>
          <span className="hint">{t.n(report.orders, "{n} order", "{n} orders")}{other.total > 0 && ` · ${t("margin {margin}", { margin })}`}</span></section>
        {!other.total && <section className="card stat"><h2>{t("Margin")}</h2>
          <span className="value">{margin}</span>
          <span className="hint">{t("What stays from each 100 PLN of sales.")}</span></section>}
        <section className="card stat"><h2>{t("Orders at a loss")}</h2>
          <span className="value">{report.losing_orders}</span>
          <span className="hint">{report.losing_orders ? t("Together they lost {amount}.", { amount: t.money(report.loss) }) : t("Every order earned something.")}</span></section>
      </div>
      {uncounted}
      {report.more_orders && <p className="note">{t("Only the latest 30,000 orders are included.")}</p>}
      <ExplainProfit key={`${store.id}-${days}`} store={store.id} days={days} on={store.capabilities.ai} />
      <section className="card stack">
        <DailyChart key={`${store.id}-${days}`} columns={parts} title={days > 31 ? t("Profit per week") : t("Profit per day")} />
        <details><summary>{t("Show as a table")}</summary>
          <div className="table-wrap"><table>
            <thead><tr><th>{t("When")}</th><th className="num">{t("Orders")}</th><th className="num">{t("Sales without VAT")}</th><th className="num">{t("Profit")}</th></tr></thead>
            <tbody>{parts.map(item => <tr key={item.label}><td>{item.label}</td><td className="num">{item.orders}</td>
              <td className="num">{t.money(item.revenue)}</td><td className="num">{t.money(item.profit)}</td></tr>)}</tbody>
          </table></div></details>
      </section>
      <section aria-labelledby="money-h"><h2 id="money-h">{t("Where the money goes")}</h2>
        <div className="table-wrap"><table>
          <thead><tr><th>{t("Item")}</th><th className="num">{t("Amount")}</th><th className="num">{t("Share of sales")}</th></tr></thead>
          <tbody>{money.map(([name, amount]) => <tr key={name}><td>{name}</td><td className="num">{t.money(amount)}</td><td className="num">{share(amount)}</td></tr>)}
            <tr><td><strong>{t("Profit")}</strong></td><td className="num"><strong>{t.money(report.profit)}</strong></td><td className="num"><strong>{share(report.profit)}</strong></td></tr>
            {other.items.map((item, index) => <tr key={index}><td>{item.name}</td><td className="num">{t.money(-item.amount)}</td><td className="num">{share(-item.amount)}</td></tr>)}
            {other.total > 0 && <tr><td><strong>{t("Left after all costs")}</strong></td><td className="num"><strong>{t.money(kept)}</strong></td><td className="num"><strong>{share(kept)}</strong></td></tr>}
          </tbody></table></div>
        {!other.total && <p className="muted small" style={{ marginTop: 8 }}>{t("Ads, rent and other costs are not included.")} <Link href="/costs">{t("Add them")}</Link></p>}</section>
      {other.ads > 0 && <section className="card stack" aria-labelledby="ads-h"><h2 id="ads-h">{t("Do the ads pay off?")}</h2>
        <dl className="facts">
          <div><dt>{t("Ads per order")}</dt><dd>{t.money(Math.round(other.ads / report.orders))}</dd></div>
          <div><dt>{t("Profit per order before ads")}</dt><dd>{t.money(Math.round(report.profit / report.orders))}</dd></div>
          <div><dt>{t("Net sales for each 1 PLN of ads")}</dt><dd>{t.money(Math.round((report.revenue / other.ads) * 100))}</dd></div>
          {report.profit > 0 && <div><dt>{t("Needed so that ads do not lose money")}</dt><dd>{t.money(Math.round((report.revenue / report.profit) * 100))}</dd></div>}
        </dl>
        <p>{other.ads > report.profit ? t("The ads cost more than all orders earned.") : t("The ads cost less than the orders earned. Orders without ads are included too, so look at the results in the ad account as well.")}</p>
      </section>}
      <section aria-labelledby="best-h"><h2 id="best-h">{weakest.length ? t("Products that earn the most") : t("Products")}</h2><ProductTable rows={best} t={t} /></section>
      {weakest.length > 0 && <section aria-labelledby="weak-h"><h2 id="weak-h">{t("Products that earn the least")}</h2><ProductTable rows={weakest} t={t} /></section>}
      {report.products.length > 10 && <details><summary>{t.n(report.products.length, "Show {n} product", "Show all {n} products")}</summary><ProductTable rows={report.products} t={t} /></details>}
      {report.worst.length > 0 && <section aria-labelledby="worst-h"><h2 id="worst-h">{t("Orders that lost money")}</h2>
        <div className="table-wrap"><table>
          <thead><tr><th>{t("Order")}</th><th>{t("Date")}</th><th className="num">{t("Sales without VAT")}</th><th className="num">{t("Expenses")}</th><th className="num">{t("Profit")}</th></tr></thead>
          <tbody>{report.worst.map(row => <tr key={row.order_id}><td>{row.order_id}</td><td>{t.day(row.day)}</td><td className="num">{t.money(row.revenue)}</td>
            <td className="num">{t.money(row.expenses)}</td><td className="num"><Badge tone="bad">{t.money(row.profit)}</Badge></td></tr>)}</tbody>
        </table></div></section>}
      <p className="no-print"><a href={`/profit/csv?days=${days}`} download>{t("Download every order for a spreadsheet (CSV)")}</a></p>
    </div>
  </>;
}
