import Link from "next/link";
import { redirect } from "next/navigation";
import type { Advice } from "@/components/advice";
import { Attention, type Problem as Finding } from "@/components/attention";
import { Badge, NoStore } from "@/components/blocks";
import { DailyChart } from "@/components/daily-chart";
import { ExampleShop } from "@/components/example";
import { GoalProgress, type Month } from "@/components/goal";
import { FeatureMap } from "@/components/shell";
import { attempt, GatewayError, OPERATIONS, can, pulseOf, workspace, type Store } from "@/lib/gateway";
import type { Translate } from "@/lib/i18n";
import { getT } from "@/lib/locale";
import { orderState } from "@/lib/reviews";
import type { ConnectorStatus } from "./readiness/actions";

type Step = { title: string; text: string; action: string; href: string; done: boolean };
type Totals = { orders: number; revenue: number; profit: number };
type Recent = Totals & { previous: Totals | null; daily: (Totals & { day: string })[] };
type Order = { order_id: number; status: string; currency: string; total: string; route: string | null; created_at: string | null;
  items: { name: string; quantity: number }[]; more_items: number; review: { id: number; status: "pending" | "approved" | "rejected" } | null };

async function firstSteps(store: number, test: boolean, t: Translate): Promise<Step[]> {
  const profit = { title: t("See the profit"), text: t("What is left of each order after all its costs."), action: t("See the profit"), href: "/profit", done: false };
  if (test) {
    const shop = await attempt<{ products: unknown[]; orders: number }>(`/stores/${store}/test/products`);
    const [products, orders] = shop instanceof GatewayError ? [0, 0] : [shop.products.length, shop.orders];
    return [
      { title: t("Add products"), text: t("Take 8 ready samples or type your own."), action: t("Add products"), href: "/products", done: products > 0 },
      { title: t("Create test orders"), text: t("One click makes a month of invented sales."), action: t("Create test orders"), href: "/products?view=orders", done: orders > 0 },
      profit];
  }
  const shop = await attempt<ConnectorStatus>(`/stores/${store}/connector`);
  const status = shop instanceof GatewayError ? {} : shop;
  return [
    { title: t("Connect your shop"), text: t("Install the plugin in WordPress and paste one code. Orders then arrive by themselves."), action: t("Connect the shop"), href: "/connection", done: !!status.orders },
    { title: t("Enter what you pay"), text: t("The purchase price of your products, delivery and packaging."), action: t("Enter the costs"), href: "/costs/orders", done: false },
    profit];
}

/** "12% more than before", in words. Nothing when there is nothing to compare with. */
function change(now: number, before: number | undefined, t: Translate): string | null {
  if (!before || before < 0) return null;
  const percent = Math.round((now / before - 1) * 100);
  return percent > 0 ? t("{percent}% more than before", { percent }) : percent < 0 ? t("{percent}% less than before", { percent: -percent }) : t("The same as before");
}

function Hero({ store, recent, lead, t }: { store: Store; recent: Recent | null; lead: string; t: Translate }) {
  const name = <p className="hero-store">{store.name}{store.kind === "test" && <Badge>{t("Test shop")}</Badge>}</p>;
  if (!recent) return <header className="hero"><div className="hero-text">{name}<h1>{t("Hello!")}</h1><p className="lead">{lead}</p></div></header>;
  const before = recent.previous, compared = change(recent.profit, before?.profit, t);
  const facts = [[t("Sales without VAT"), t.money(recent.revenue), change(recent.revenue, before?.revenue, t)],
    [t("Orders"), String(recent.orders), change(recent.orders, before?.orders, t)],
    [t("From each 100 PLN of sales you keep"), recent.revenue > 0 ? t.money(Math.round((recent.profit / recent.revenue) * 10_000)) : "—", null]] as const;
  return <header className="hero">
    <div className="hero-text">{name}
      <h1><span>{recent.profit < 0 ? t("Lost in the last 30 days") : t("Earned in the last 30 days")}</span> {t.money(recent.profit)}</h1>
      <p className="lead">{t("After all costs that you entered.")}{compared && ` ${compared}.`}</p>
      <dl>{facts.map(([label, value, than]) => <div key={label}><dt>{label}</dt><dd>{value}</dd>{than && <dd className="compared">{than}</dd>}</div>)}</dl>
    </div>
    <div className="hero-chart"><DailyChart title={t("Profit per day")}
      columns={recent.daily.map((row) => ({ ...row, label: t.day(row.day), tick: t.day(row.day) }))} /></div>
  </header>;
}

/** The newest orders of the shop. A new one slides in on top by itself. */
function Newest({ orders, t }: { orders: Order[]; t: Translate }) {
  return <section className="card stack" aria-labelledby="newest-h">
    <div className="row between"><h2 id="newest-h"><span className="pulse" aria-hidden="true" />{t("Newest orders")}</h2><Link href="/orders">{t("All orders")}</Link></div>
    <ul className="feed">{orders.map((order) => {
      const state = orderState(order);
      return <li key={order.order_id}><Link href={`/orders/${order.order_id}`}><strong>#{order.order_id}</strong>
        <span className="muted">{order.items[0] ? `${order.items[0].quantity} × ${order.items[0].name}` : ""}{order.items.length + order.more_items > 1 && ` + ${order.items.length + order.more_items - 1}`}</span>
        <span className="num">{order.total} {order.currency}</span><Badge tone={state.tone}>{t(state.text)}</Badge></Link></li>;
    })}</ul>
    <p className="muted small">{t("This list follows your shop by itself.")}</p>
  </section>;
}

export default async function HomePage({ searchParams }: { searchParams: Promise<{ tool?: string }> }) {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const { tool } = await searchParams;
  const moved = { campaign: "/campaigns/check", returns: "/calculator", shipping: "/calculator/shipping", trends: "/calculator/analysis", storefront: "/analyzer" }[tool ?? ""];
  if (moved) redirect(moved); // the addresses before these pages had their own
  const books = store.role === "owner" && store.currency === "PLN";
  const orders = can(store, ...OPERATIONS) && store.capabilities.orders;
  const [state, recent, pulse, newest, advice] = await Promise.all([
    books ? attempt<{ orders: number; items: Finding[]; month: Month }>(`/stores/${store.id}/attention`) : null,
    books ? attempt<Recent>(`/stores/${store.id}/profit?days=30`) : null, pulseOf(store),
    orders ? attempt<{ items: Order[] }>(`/stores/${store.id}/orders?limit=6`) : null, books ? attempt<Advice>(`/stores/${store.id}/adviser`) : null]);
  const sold = state && !(state instanceof GatewayError) && state.orders > 0 ? state : null;
  const test = store.kind === "test";
  // Nothing sold yet: the page is first a guide to the first result.
  const start = books && !sold ? await firstSteps(store.id, test, t) : null;
  const waiting: Finding[] = [...(pulse?.messages ? [{ kind: "messages", count: pulse.messages }] : []), ...(pulse?.reviews ? [{ kind: "reviews", count: pulse.reviews }] : [])];
  const list = newest && !(newest instanceof GatewayError) && newest.items.length ? newest.items : null;

  return <>
    <Hero store={store} t={t} recent={sold && recent && !(recent instanceof GatewayError) ? recent : null}
      lead={start ? t("Three steps to your first result.") : waiting.length ? t("This is what waits for you today.") : t("Nothing waits for you right now.")} />
    {start && <ExampleShop organization={store.organization_id} />}
    {start && <section className="card" style={{ marginBlock: 16 }} aria-labelledby="first-h">
      <h2 id="first-h">{test ? t("Or fill this shop yourself") : t("Or start with your own shop")}</h2><ol className="guide">{start.map((step, index) => {
        const next = !step.done && start.slice(0, index).every((item) => item.done);
        return <li key={step.href} className={step.done ? "done" : next ? "next" : undefined}>
          <span aria-hidden="true">{step.done ? "✓" : index + 1}</span>
          <div><strong>{step.title}</strong>{step.done && <span className="muted"> · {t("Done")}</span>}<p>{step.text}</p></div>
          {next && <Link className="button" href={step.href}>{step.action}</Link>}
        </li>;
      })}</ol></section>}
    {sold && advice && !(advice instanceof GatewayError) && advice.a_month > 0 && <section className="found-money" data-area="ai" aria-label={t("Your adviser")} style={{ marginBottom: 18 }}>
      <p><strong>{t("Your adviser found {amount} more profit a month.", { amount: t.money(advice.a_month) })}</strong><br />{t.n(advice.steps.length, "{n} step, sorted by what it is worth.", "{n} steps, sorted by what they are worth.")}</p>
      <Link className="button" href="/ask">{t("See the steps")}</Link></section>}
    <div className="today">
      {(sold || waiting.length > 0) && <Attention items={[...waiting, ...(sold?.items ?? [])]} costs={test ? "/products" : "/costs/orders"} t={t} />}
      {(list || sold) && <div className="stack">
        {list && <Newest orders={list} t={t} />}
        {sold && <section className="card stack" data-area="money" aria-labelledby="goal-h"><h2 id="goal-h">{t("Goal for this month")}</h2>
          {sold.month.goal !== null ? <GoalProgress month={sold.month} t={t} /> : <><p>{t("Set how much you want to earn and follow it here.")}</p>
            <div className="row"><Link className="button" href="/costs">{t("Set a goal")}</Link></div></>}</section>}
      </div>}
    </div>
    <section aria-labelledby="map-h"><h2 id="map-h" className="map-title">{t("Everything in your panel")}</h2><FeatureMap /></section>
  </>;
}
