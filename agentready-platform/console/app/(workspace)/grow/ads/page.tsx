import Link from "next/link";
import { Badge, NoStore, PageHead, Problem } from "@/components/blocks";
import { HowTo } from "@/components/how-to";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";

export const generateMetadata = () => titled(msg("Ad budget"));

type Row = { sku: string; label: string; price: number; left: number; most_per_click: number; after_ads: number; budget_result: number;
  stock: number | null; state: "never" | "loss" | "good" };
type Ads = { per_sale: number; sales: number; products: Row[]; click: number; buyers_bps: number; budget: number; vat: number };
type Params = { click?: string; buyers?: string; budget?: string };

/** An amount from the address, in hundredths. Anything else gives the usual value. */
const hundredths = (value: string | undefined, usual: number, low: number, high: number) => {
  const number = Math.round(Number(value) * 100);
  return value && number >= low && number <= high ? number : usual;
};

export default async function AdsPage({ searchParams }: { searchParams: Promise<Params> }) {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const params = await searchParams;
  const click = hundredths(params.click, 100, 1, 100_000), buyers = hundredths(params.buyers, 200, 1, 10_000), budget = hundredths(params.budget, 50_000, 0, 99_999_999);
  const head = <><PageHead title={t("Ad budget")}
    lead={t("How much an ad may cost for each product before it takes your profit.")} /></>;
  const data = await attempt<Ads>(`/stores/${store.id}/ads?click=${click}&buyers_bps=${buyers}&budget=${budget}`);
  if (data instanceof GatewayError) return <>{head}<Problem error={data} /></>;
  const costs = store.kind === "test" ? "/products" : "/costs/orders";
  if (!data.products.length) return <>{head}<section className="card stack"><h2>{t("No product with a known cost yet")}</h2>
    <p>{t("Enter what you pay for your products. Then you see here how much an ad may cost.")}</p>
    <div className="row"><Link className="button" href={costs}>{t("Enter the costs")}</Link></div></section></>;
  const good = data.products.filter(row => row.state === "good");
  return <>{head}<div className="stack">
    <HowTo page="ads" />
    <form className="card campaign-controls" method="get">
      <label className="field">{t("Price of one click (PLN)")}<input name="click" type="number" min="0.01" max="1000" step="0.01" required defaultValue={data.click / 100} /></label>
      <label className="field">{t("How many of 100 visitors buy?")}<input name="buyers" type="number" min="0.01" max="100" step="0.01" required defaultValue={data.buyers_bps / 100} /></label>
      <label className="field">{t("Money for ads (PLN)")}<input name="budget" type="number" min="0" max="999999" step="0.01" required defaultValue={data.budget / 100} /></label>
      <button className="primary">{t("Calculate")}</button>
    </form>
    <p className="muted small">{t("Take the price of a click and the share of buyers from your ad account. 1 PLN and 2 of 100 are only examples.")}</p>
    <p className={good.length ? "result gain" : "result loss"}>{good.length ? t.n(good.length, "{n} product can pay for its ads.", "{n} products can pay for their ads.")
      : t("No product can pay for ads at this price of a click.")}</p>
    {data.products[0].most_per_click > 0 && <p>{t("Pay at most {amount} for a click. That is the limit for {product}, your best product for ads.", { amount: t.money(data.products[0].most_per_click), product: data.products[0].label || data.products[0].sku })}</p>}
    <div className="grid narrow">
      <section className="card stat"><h2>{t("Ads for one sale")}</h2><span className="value">{t.money(data.per_sale)}</span>
        <span className="hint">{t("{click} for a click, {n} of 100 visitors buy", { click: t.money(data.click), n: data.buyers_bps / 100 })}</span></section>
      <section className="card stat"><h2>{t("Sales from {budget}", { budget: t.money(data.budget) })}</h2><span className="value">{data.sales}</span>
        <span className="hint">{t("if every click costs the same")}</span></section>
    </div>
    <div className="table-wrap"><table className="cards">
      <thead><tr><th>{t("Product")}</th><th className="num">{t("Price now")}</th><th className="num">{t("Most for one sale")}</th><th className="num">{t("Most for one click")}</th>
        <th className="num">{t("Left after ads, per sale")}</th><th className="num">{t("Left from the whole budget")}</th><th>{t("Result")}</th></tr></thead>
      <tbody>{data.products.map(row => <tr key={row.sku}><td><strong>{row.label || row.sku}</strong></td><td className="num" data-label={t("Price now")}>{t.money(row.price)}</td>
        <td className="num" data-label={t("Most for one sale")}>{row.left > 0 ? t.money(row.left) : "—"}</td><td className="num" data-label={t("Most for one click")}>{row.left > 0 ? t.money(row.most_per_click) : "—"}</td>
        <td className="num" data-label={t("Left after ads, per sale")}>{t.money(row.after_ads)}</td><td className="num" data-label={t("Left from the whole budget")}>{t.money(row.budget_result)}</td>
        <td data-label={t("Result")}>{row.state === "good" ? <Badge tone="good">{t("Ads can pay off")}</Badge> : row.state === "loss" ? <Badge tone="warn">{t("Ads cost too much")}</Badge>
          : <Badge tone="bad">{t("Do not advertise")}</Badge>}</td></tr>)}</tbody>
    </table></div>
    <p className="muted small">{t("Calculated for one piece in one order. A shopper who adds more products, or comes back, pays for a more expensive click.")} <Link href="/costs">{t("Add your real ad costs")}</Link></p>
  </div></>;
}
