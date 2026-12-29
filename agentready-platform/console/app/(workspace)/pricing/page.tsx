import Link from "next/link";
import { Badge, NoStore, PageHead, Problem } from "@/components/blocks";
import { HowTo } from "@/components/how-to";
import { More } from "@/components/more";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg, type Translate } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";

export const generateMetadata = () => titled(msg("Prices and stock"));

type Row = { sku: string; label: string; price: number; listed: boolean; cost: number | null; lowest_price: number | null;
  target_price: number | null; price_state: "no_cost" | "loss" | "low" | "good"; earned: number | null; sold: number; stock: number | null;
  days_left: number | null; stock_state: "untracked" | "idle" | "empty" | "out" | "soon" | "good"; order_more: number | null;
  tied_up: number | null };
type Plan = { days: number; overhead: number; margin: number; cover: number; vat: number; products: Row[]; more_products: number;
  catalog: boolean; tied_up: number; idle: number };
type Params = { view?: string; margin?: string; cover?: string; vat?: string };

const pick = (value: string | undefined, allowed: number[], usual: number) => (allowed.includes(Number(value)) && value ? Number(value) : usual);
const MARGINS = [5, 10, 15, 20, 25, 30, 40, 50];
const COVERS = [14, 30, 45, 60, 90];
const VATS = [23, 8, 5, 0];

function priceState(row: Row, t: Translate) {
  if (row.price_state === "loss") return <Badge tone="bad">{t("Loses money")}</Badge>;
  if (row.price_state === "low") return <Badge tone="warn">{t("Below your margin")}</Badge>;
  if (row.price_state === "good") return <Badge tone="good">{t("Good price")}</Badge>;
  return <Badge>{t("Cost not known")}</Badge>;
}

function stockState(row: Row, t: Translate) {
  if (row.stock_state === "out") return <Badge tone="bad">{t("Sold out")}</Badge>;
  if (row.stock_state === "soon") return <Badge tone="warn">{t("Order soon")}</Badge>;
  if (row.stock_state === "idle") return <Badge tone="warn">{t("Not selling")}</Badge>;
  if (row.stock_state === "empty") return <Badge>{t("Empty, no sales")}</Badge>;
  if (row.stock_state === "good" && row.order_more) return <Badge>{t("Plan an order")}</Badge>;
  if (row.stock_state === "good") return <Badge tone="good">{t("Enough")}</Badge>;
  return <Badge>{t("Not tracked")}</Badge>;
}

const urgency = ["out", "soon", "idle", "good", "empty", "untracked"];

export default async function PricingPage({ searchParams }: { searchParams: Promise<Params> }) {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const params = await searchParams;
  const view = params.view === "stock" ? "stock" : "prices";
  const margin = pick(params.margin, MARGINS, 20), cover = pick(params.cover, COVERS, 30), vat = pick(params.vat, VATS, 23);
  const head = view === "stock" ? <PageHead title={t("Stock")} lead={t("How many days the stock lasts, and how much to order.")} />
    : <PageHead title={t("Prices")} lead={t("The lowest price that does not lose money, and the price for the margin you want.")} />;
  const plan = await attempt<Plan>(`/stores/${store.id}/plan?margin=${margin}&cover=${cover}&vat=${vat}`);
  if (plan instanceof GatewayError) return <>{head}<Problem error={plan} /></>;
  const start = store.kind === "test" ? "/products" : "/connection";
  if (!plan.products.length) return <>{head}<section className="card stack"><h2>{t("No products yet")}</h2>
    <p>{store.kind === "test" ? t("Add products and create test orders first.") : t("Connect your WooCommerce shop first. Prices, stock and orders come from there.")}</p>
    <div className="row"><Link className="button" href={start}>{store.kind === "test" ? t("Test products") : t("Connect the shop")}</Link></div></section></>;
  const count = (test: (row: Row) => boolean) => plan.products.filter(test).length;
  const name = (row: Row) => <td><strong>{row.label || row.sku}</strong>{row.label && <><br /><span className="muted small">{row.sku}</span></>}</td>;
  const stocked = [...plan.products].sort((a, b) => urgency.indexOf(a.stock_state) - urgency.indexOf(b.stock_state) || (a.days_left ?? 1e9) - (b.days_left ?? 1e9));

  return <>{head}
    <div className="stack">
      <HowTo page={view} />
      <More summary={t("Calculated for a {margin}% margin, {vat}% VAT and stock for {cover} days · Change", { margin, vat, cover })}>
      <form className="campaign-controls" method="get">
        {view === "stock" && <input type="hidden" name="view" value="stock" />}
        <label className="field">{t("Margin you want to keep")}<select name="margin" defaultValue={margin}>{MARGINS.map(value => <option key={value} value={value}>{value}%</option>)}</select></label>
        <label className="field">{t("VAT on your products")}<select name="vat" defaultValue={vat}>{VATS.map(value => <option key={value} value={value}>{value}%</option>)}</select></label>
        <label className="field">{t("Stock should last")}<select name="cover" defaultValue={cover}>{COVERS.map(value => <option key={value} value={value}>{t.n(value, "{n} day", "{n} days")}</option>)}</select></label>
        <button className="secondary">{t("Calculate")}</button>
      </form>
      </More>
      {view === "prices" ? <>
        <div className="grid narrow">
          <section className="card stat"><h2>{t("Lose money")}</h2><span className="value">{count(row => row.price_state === "loss")}</span><span className="hint">{t("products cost more than they bring")}</span></section>
          <section className="card stat"><h2>{t("Below your margin")}</h2><span className="value">{count(row => row.price_state === "low")}</span><span className="hint">{t("products earn less than {margin}%", { margin })}</span></section>
          <section className="card stat"><h2>{t("Cost not known")}</h2><span className="value">{count(row => row.price_state === "no_cost")}</span><span className="hint"><Link href={store.kind === "test" ? "/products" : "/costs/orders"}>{t("Enter the costs")}</Link></span></section>
        </div>
        <div className="table-wrap"><table>
          <thead><tr><th>{t("Product")}</th><th className="num">{t("Price now")}</th><th className="num">{t("Lowest without a loss")}</th>
            <th className="num">{t("For a {margin}% margin", { margin })}</th><th className="num">{t("Earned in 30 days")}</th><th>{t("Price check")}</th></tr></thead>
          <tbody>{plan.products.map(row => <tr key={row.sku}>{name(row)}<td className="num">{t.money(row.price)}</td>
            <td className="num">{row.lowest_price === null ? "—" : t.money(row.lowest_price)}</td><td className="num">{row.target_price === null ? "—" : t.money(row.target_price)}</td>
            <td className="num">{row.earned === null ? "—" : row.earned < 0 ? <Badge tone="bad">{t.money(row.earned)}</Badge> : t.money(row.earned)}</td>
            <td>{priceState(row, t)}</td></tr>)}</tbody>
        </table></div>
        <p className="muted small">{t("Prices include {vat}% VAT. The lowest price pays for the product, the payment fee and {overhead} per piece: delivery and packaging that shoppers did not pay for, from the last 30 days.", { vat, overhead: t.money(plan.overhead) })}
          {!plan.catalog && " " + t("The shop has not sent its prices yet, so the price now is the average of your sales.")}</p>
        <p className="muted small">{t("A good price, but a loss in 30 days? Then coupons, returns or free delivery took the margin.")} <Link href="/campaigns">{t("Did my sale pay off?")}</Link></p>
      </> : <>
        <div className="grid narrow">
          <section className="card stat"><h2>{t("Order now or soon")}</h2><span className="value">{count(row => ["out", "soon"].includes(row.stock_state))}</span><span className="hint">{t("products end within 14 days")}</span></section>
          <section className="card stat"><h2>{t("Money in stock")}</h2><span className="value">{t.money(plan.tied_up)}</span><span className="hint">{t("at purchase cost, without VAT")}</span></section>
          <section className="card stat"><h2>{t("Not selling")}</h2><span className="value">{t.money(plan.idle)}</span><span className="hint">{t("in products without a sale in 30 days")}</span></section>
        </div>
        <div className="table-wrap"><table>
          <thead><tr><th>{t("Product")}</th><th className="num">{t("In stock")}</th><th className="num">{t("Sold in {days} days", { days: plan.days })}</th>
            <th className="num">{t("Lasts")}</th><th className="num">{t("Order for {days} days", { days: cover })}</th><th>{t("Result")}</th></tr></thead>
          <tbody>{stocked.map(row => <tr key={row.sku}>{name(row)}<td className="num">{row.stock ?? "—"}</td><td className="num">{row.sold}</td>
            <td className="num">{row.days_left === null ? "—" : t.n(row.days_left, "{n} day", "{n} days")}</td>
            <td className="num">{row.order_more ? <strong>{row.order_more}</strong> : "—"}</td><td>{stockState(row, t)}</td></tr>)}</tbody>
        </table></div>
        <p className="muted small">{t("Calculated from the sales so far. A season or a campaign can change it.")}</p>
      </>}
      {plan.more_products > 0 && <p className="muted">{t.n(plan.more_products, "{n} more product is not shown.", "{n} more products are not shown.")}</p>}
    </div></>;
}
