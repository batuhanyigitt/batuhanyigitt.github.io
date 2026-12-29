import Link from "next/link";
import { Badge, Filters, NoStore, PageHead, Problem } from "@/components/blocks";
import { HowTo } from "@/components/how-to";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";

export const generateMetadata = () => titled(msg("Sell together"));

type Pair = { products: { sku: string; label: string; price: number }[]; times: number; orders: number; price: number; offer: number | null;
  left: number | null; lowest: number | null; more: number | null; better?: string };
type Together = { pairs: Pair[]; baskets: number; several: number; parcel: number; discount: number };
const DISCOUNTS = [0, 5, 10, 15, 20];

export default async function TogetherPage({ searchParams }: { searchParams: Promise<{ discount?: string }> }) {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const asked = (await searchParams).discount;
  const discount = asked && DISCOUNTS.includes(Number(asked)) ? Number(asked) : 10;
  const head = <><PageHead title={t("Sell together")}
    lead={t("Products that your customers already buy in one order, and what a set of them would earn.")} /></>;
  const data = await attempt<Together>(`/stores/${store.id}/together?discount=${discount}`);
  if (data instanceof GatewayError) return <>{head}<Problem error={data} /></>;
  if (!data.pairs.length) return <>{head}<section className="card stack"><h2>{t("No pairs yet")}</h2>
    <p>{t("A pair appears here when two products were in the same order at least twice.")}</p>
    <div className="row"><Link className="button" href={store.kind === "test" ? "/products?view=orders" : "/connection"}>{store.kind === "test" ? t("Create test orders") : t("Connect the shop")}</Link></div></section></>;
  const name = (item: Pair["products"][number]) => item.label || item.sku;
  const best = data.pairs.filter(pair => (pair.more ?? 0) > 0).sort((a, b) => (b.more ?? 0) * b.times - (a.more ?? 0) * a.times)[0];
  return <>{head}<div className="stack">
    <HowTo page="together" />
    {best && <section className="card stack"><h2>{t("Start with this set")}</h2>
      <p className="result gain">{best.products.map(name).join(" + ")}</p>
      <p>{t("Sell both for {offer} instead of {price}. You keep {left}, which is {more} more than from {product} alone.", { offer: t.money(best.offer ?? 0), price: t.money(best.price),
        left: t.money(best.left ?? 0), more: t.money(best.more ?? 0), product: best.better })}</p></section>}
    <p>{t("{several} of {baskets} orders in the last 90 days had more than one product.", { several: data.several, baskets: data.baskets })}</p>
    <div><Filters current={String(discount)} items={DISCOUNTS.map(value => ({ href: `/grow/together?discount=${value}`, value: String(value),
      label: value ? t("Set {percent}% cheaper", { percent: value }) : t("No discount") }))} />
      <div className="table-wrap"><table className="cards">
        <thead><tr><th>{t("Set")}</th><th>{t("Bought together")}</th><th className="num">{t("Price separately")}</th><th className="num">{t("Price of the set")}</th>
          <th className="num">{t("You keep")}</th><th className="num">{t("Lowest without a loss")}</th><th>{t("Result")}</th></tr></thead>
        <tbody>{data.pairs.map(pair => <tr key={pair.products.map(item => item.sku).join("|")}>
          <td><strong>{name(pair.products[0])}</strong> + <strong>{name(pair.products[1])}</strong></td>
          <td data-label={t("Bought together")}>{t("{times} of {orders} orders with {product}", { times: pair.times, orders: pair.orders, product: name(pair.products[0]) })}</td>
          <td className="num" data-label={t("Price separately")}>{t.money(pair.price)}</td><td className="num" data-label={t("Price of the set")}>{pair.offer === null ? "—" : t.money(pair.offer)}</td>
          <td className="num" data-label={t("You keep")}>{pair.left === null ? "—" : t.money(pair.left)}</td><td className="num" data-label={t("Lowest without a loss")}>{pair.lowest === null ? "—" : t.money(pair.lowest)}</td>
          <td data-label={t("Result")}>{pair.left === null || pair.more === null ? <Badge>{t("Cost not known")}</Badge> : pair.left <= 0 ? <Badge tone="bad">{t("Loses money")}</Badge>
            : pair.more <= 0 ? <Badge tone="warn">{t("Better separately")}</Badge> : <Badge tone="good">{t("{amount} more", { amount: t.money(pair.more) })}</Badge>}</td></tr>)}</tbody>
      </table></div></div>
    <p className="muted small">{t("Prices include 23% VAT. A set travels in one parcel, so {parcel} of delivery and packaging is paid once. “More” compares the set with the better of the two products sold alone.", { parcel: t.money(data.parcel) })}</p>
  </div></>;
}
