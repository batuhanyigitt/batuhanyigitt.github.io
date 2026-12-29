import Link from "next/link";
import { Badge, NoStore, PageHead, Problem } from "@/components/blocks";
import { HowTo } from "@/components/how-to";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg, type Translate } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";

export const generateMetadata = () => titled(msg("Sales check"));

type Row = { sku: string; label: string; sold: number; before: number; state: "stopped" | "falling" | "growing" | "new" | "steady"; profit: number;
  profit_before: number; stock: number | null; returned: number; returned_percent: number; many_returns: boolean };
type Totals = { orders: number; sales: number; profit: number };
type Hours = { weeks: number; orders: number; enough: boolean; cells: number[][]; days: number[]; blocks: number[]; hours: number;
  best_day: number; quiet_day: number; best_block: number };
type Sales = { days: number | null; products: Row[]; totals: { now: Totals; before: Totals } | null; hours: Hours | null; orders: number };

function State({ row, t }: { row: Row; t: Translate }) {
  return row.state === "stopped" ? <Badge tone="bad">{t("Stopped selling")}</Badge> : row.state === "falling" ? <Badge tone="warn">{t("Sells less")}</Badge>
    : row.state === "growing" ? <Badge tone="good">{t("Sells more")}</Badge> : row.state === "new" ? <Badge tone="good">{t("New sales")}</Badge> : <Badge>{t("About the same")}</Badge>;
}

/** One next step, and the page where it is done. */
function step(row: Row, t: Translate): [string, string] {
  if (row.stock === 0 && row.state !== "steady") return [t("Sold out. Order it again."), "/pricing?view=stock"];
  if (row.many_returns) return [t("Many returns. Check the description and the photos."), "/writer"];
  if (row.state === "stopped") return [t("Check that the shop still shows it, then try a small discount."), "/campaigns/check"];
  if (row.state === "falling") return [row.profit < 0 ? t("It loses money. Check the price first.") : t("Compare your price with other shops."), row.profit < 0 ? "/pricing" : "/grow"];
  if (row.state === "growing") return [t("Check that the stock is enough, and try ads."), "/grow/ads"];
  return [t("Watch it for two more weeks."), "/pricing"];
}

export default async function SalesPage() {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const head = <><PageHead title={t("Sales check")}
    lead={t("Which products sell more, sell less or stopped, and when your customers buy.")} /></>;
  const data = await attempt<Sales>(`/stores/${store.id}/sales`);
  if (data instanceof GatewayError) return <>{head}<Problem error={data} /></>;
  if (!data.days || !data.totals) return <>{head}<section className="card stack"><h2>{t("Two weeks of orders are needed")}</h2>
    <p>{t("This page compares the last days with the days before them. Come back when the shop has orders from two weeks or more.")}</p>
    <div className="row"><Link className="button" href={store.kind === "test" ? "/products?view=orders" : "/connection"}>{store.kind === "test" ? t("Create test orders") : t("Check the connection")}</Link></div></section></>;
  const { now, before } = data.totals;
  const days = data.days;
  const changed = data.products.filter(row => row.state !== "steady" || row.many_returns);
  const steady = data.products.filter(row => !changed.includes(row));
  const compare = (value: number, old: number) => {
    const change = value - old;
    return !old || !change ? t("{amount} before", { amount: t.money(old) }) : change > 0 ? t("▲ {amount} more", { amount: t.money(change) }) : t("▼ {amount} less", { amount: t.money(-change) });
  };
  const table = (rows: Row[], advice: boolean) => <div className="table-wrap"><table className="cards">
    <thead><tr><th>{t("Product")}</th><th className="num">{t("Last {days} days", { days })}</th><th className="num">{t("{days} days before", { days })}</th><th>{t("Change")}</th>
      <th className="num">{t("Profit")}</th><th className="num">{t("Returned")}</th>{advice && <th>{t("What to do")}</th>}</tr></thead>
    <tbody>{rows.map(row => {
      const [text, href] = step(row, t);
      return <tr key={row.sku}><td><strong>{row.label || row.sku}</strong></td><td className="num" data-label={t("Last {days} days", { days })}>{row.sold}</td><td className="num" data-label={t("{days} days before", { days })}>{row.before}</td><td data-label={t("Change")}><State row={row} t={t} /></td>
        <td className="num" data-label={t("Profit")}>{row.profit < 0 ? <Badge tone="bad">{t.money(row.profit)}</Badge> : t.money(row.profit)}</td>
        <td className="num" data-label={t("Returned")}>{row.returned ? `${row.returned} (${row.returned_percent}%)` : "—"}</td>{advice && <td data-label={t("What to do")}><Link href={href}>{text}</Link></td>}</tr>;
    })}</tbody></table></div>;
  const hours = data.hours;
  const block = (index: number) => `${String(index * (hours?.hours ?? 0)).padStart(2, "0")}–${String((index + 1) * (hours?.hours ?? 0)).padStart(2, "0")}`;
  const most = Math.max(1, ...(hours?.cells.flat() ?? []));

  return <>{head}<div className="stack">
    <HowTo page="sales" />
    <div className="grid narrow">
      <section className="card stat"><h2>{t("Profit")}</h2><span className="value">{t.money(now.profit)}</span><span className="hint">{compare(now.profit, before.profit)}</span></section>
      <section className="card stat"><h2>{t("Sales without VAT")}</h2><span className="value">{t.money(now.sales)}</span><span className="hint">{compare(now.sales, before.sales)}</span></section>
      <section className="card stat"><h2>{t("Orders")}</h2><span className="value">{now.orders}</span><span className="hint">{t("{n} before", { n: before.orders })}</span></section>
      {now.orders > 0 && <section className="card stat"><h2>{t("One order brings")}</h2><span className="value">{t.money(Math.round(now.sales / now.orders))}</span>
        <span className="hint">{before.orders > 0 && t("{amount} before", { amount: t.money(Math.round(before.sales / before.orders)) })}</span></section>}
    </div>
    <p className="muted small">{t("The last {days} days next to the {days} days before them.", { days })}</p>
    <section aria-labelledby="changes-h"><h2 id="changes-h">{t("What changed")}</h2>
      {changed.length ? table(changed, true) : <p>{t("No product changed enough to act on it.")}</p>}</section>
    {steady.length > 0 && <details><summary>{t.n(steady.length, "{n} product sells about the same", "{n} products sell about the same")}</summary>{table(steady, false)}</details>}
    {hours && <section className="card stack" aria-labelledby="hours-h"><h2 id="hours-h">{t("When do your customers buy?")}</h2>
      {hours.enough ? <><p>{t("Most orders come on {day} and between {time}. Send your newsletter and start your ads shortly before.", { day: t.weekday(hours.best_day), time: block(hours.best_block) })}{" "}
        {t("The quietest day is {day}.", { day: t.weekday(hours.quiet_day) })}</p></> : <p>{t("There are only {n} orders so far, so this can still change.", { n: hours.orders })}</p>}
      <div className="table-wrap"><table className="heat">
        <thead><tr><th>{t("Time")}</th>{hours.days.map((_, day) => <th key={day}>{t.weekday(day, true)}</th>)}</tr></thead>
        <tbody>{hours.blocks.map((_, index) => <tr key={index}><th scope="row">{block(index)}</th>{hours.cells.map((row, day) => <td key={day}
          style={{ background: `color-mix(in srgb, var(--chart-up) ${Math.round((row[index] / most) * 55)}%, var(--surface))` }}>{row[index]}</td>)}</tr>)}</tbody>
      </table></div>
      <p className="muted small">{t.n(hours.weeks, "Orders in the last {n} week, Polish time.", "Orders in the last {n} weeks, Polish time.")}</p></section>}
  </div></>;
}
