import Link from "next/link";
import { NoStore, PageHead, Problem } from "@/components/blocks";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { NoOrders } from "../no-orders";

export const generateMetadata = () => titled(msg("Key figures"));

type Figures = Record<"gross_margin" | "net_margin" | "order_value" | "result" | "returns" | "ads" | "delivery_paid" | "stock_days", number | null>;
type Page = { now: Figures | null; before: Figures | null; months: number; from: string | null; to: string | null; stock_value: number | null; empty: boolean;
  break_even: { fixed: number; order_profit: number; orders: number; owner_pay: number; needed: number | null; needed_with_pay: number | null; reached_on: string | null } };

export default async function FiguresPage() {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const head = <PageHead title={t("Key figures")} lead={t("The numbers that a bank, an investor or your accountant looks at first, each with what it means for you.")} />;
  const page = await attempt<Page>(`/stores/${store.id}/accounting/figures`);
  if (page instanceof GatewayError) return <>{head}<Problem error={page} /></>;
  if (page.empty) return <>{head}<NoOrders store={store} t={t} /></>;
  const { now, before, break_even: even } = page;
  const goal = even.needed_with_pay ?? even.needed;
  const percent = (value: number | null | undefined) => (typeof value === "number" ? t.percent(value / 100) : "—");
  // For returns, ads and days of stock, less is better, so no arrow says "good" or "bad": only what it was.
  const list: { name: string; value: string; was?: string | null; means: string; href: string; link: string }[] = now ? [
    { name: t("Left after goods"), value: percent(now.gross_margin), was: before && percent(before.gross_margin), means: t("From each 100 PLN of sales, this much stays after you pay the supplier. Everything else has to fit in it."), href: "/pricing", link: t("See the prices") },
    { name: t("Left after all costs"), value: percent(now.net_margin), was: before && percent(before.net_margin), means: t("From each 100 PLN of income, this much is the result before income tax."), href: "/books", link: t("See the costs") },
    { name: t("Average order"), value: t.money(now.order_value ?? 0), was: before && t.money(before.order_value ?? 0), means: t("Without VAT. A larger basket costs the same to send, so it earns more."), href: "/grow/together", link: t("Sell together") },
    { name: t("Money on the shelf"), value: page.stock_value === null ? "—" : t.money(page.stock_value), was: null, means: now.stock_days ? t("At purchase prices. It is enough for about {days} days of sales.", { days: now.stock_days }) : t("At purchase prices. Enter the purchase prices to see how long it lasts."), href: "/pricing?view=stock", link: t("See the stock") },
    { name: t("Returned"), value: percent(now.returns), was: before && percent(before.returns), means: t("The part of sales that came back. You paid for sending it anyway."), href: "/profit/sales", link: t("See the products") },
    { name: t("Delivery paid by buyers"), value: percent(now.delivery_paid), was: before && percent(before.delivery_paid), means: t("The part of the courier's bill that buyers cover. You pay the rest."), href: "/calculator/shipping", link: t("Try another limit") },
    ...(now.ads ? [{ name: t("Ads"), value: percent(now.ads), was: before && percent(before.ads), means: t("The part of sales that goes to ads. It must stay below what is left after goods and sending."), href: "/grow/ads", link: t("See the most an ad may cost") }] : []),
  ] : [];

  return <>{head}<div className="stack">
    <section className="card stack" aria-labelledby="even-h"><h2 id="even-h">{t("From which order do you earn?")}</h2>
      {even.needed === null ? <p className="result loss">{t("An average order loses money, so more orders do not help. Look at the prices first.")} <Link href="/pricing">{t("See the prices")}</Link></p>
        : <><p className="result">{even.fixed === 0 ? t("You have typed no monthly costs, so every order earns from the first one.") : t.n(even.needed, "{n} order a month pays for your fixed costs.", "{n} orders a month pay for your fixed costs.")}</p>
          {even.needed_with_pay !== null && <p>{t("To also pay yourself {amount}, you need {n}.", { amount: t.money(even.owner_pay), n: even.needed_with_pay })}</p>}
          {goal !== null && goal > 0 && <div className="meter" role="img" aria-label={t("{orders} orders in a usual month, {needed} needed", { orders: even.orders, needed: goal })}><span style={{ width: `${Math.min(100, (even.orders / Math.max(even.orders, goal) / 1.1) * 100)}%` }} /><i style={{ left: `${(goal / Math.max(even.orders, goal) / 1.1) * 100}%` }} /></div>}
          <p className="muted">{t("A usual month has {orders} orders, and each leaves {profit} after goods and sending. The mark shows how many you need.", { orders: even.orders, profit: t.money(even.order_profit) })}{" "}
            {even.reached_on && even.fixed > 0 && t("This month the fixed costs were paid on {day}.", { day: t.day(even.reached_on) })}</p></>}
      <dl className="facts"><div><dt>{t("Fixed costs each month")}</dt><dd>{t.money(even.fixed)}</dd></div><div><dt>{t("Profit of an average order")}</dt><dd>{t.money(even.order_profit)}</dd></div></dl>
      <p className="muted small">{t("Fixed costs are your monthly costs and insurance.")} <Link href="/costs">{t("Change the costs")}</Link></p></section>
    {now && page.from && page.to ? <section aria-labelledby="list-h"><h2 id="list-h">{t("{from} to {to}", { from: t.month(page.from), to: t.month(page.to) })}</h2>
      <div className="figure-list">{list.map(item => <article key={item.name} className="card"><h3>{item.name}</h3><span className="value">{item.value}</span>
        {item.was && <span className="muted small">{t("Three months before: {value}", { value: item.was })}</span>}<p>{item.means}</p><p><Link href={item.href}>{item.link}</Link></p></article>)}</div></section>
      : <p className="card">{t("The other figures need one full calendar month of orders.")}</p>}
  </div></>;
}
