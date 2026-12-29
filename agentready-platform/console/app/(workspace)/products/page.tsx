import Link from "next/link";
import { NoStore, PageHead, Problem } from "@/components/blocks";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import type { SavedCosts } from "../readiness/actions";
import type { Product } from "./actions";
import { MonthOfOrders, Products, Till } from "./forms";

export const generateMetadata = () => titled(msg("Products and orders"));

export default async function ProductsPage({ searchParams }: { searchParams: Promise<{ view?: string }> }) {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const head = <PageHead title={t("Products and test orders")}
    lead={t("Invent products, sell them, and see on every page what the shop would earn. Nothing here is real.")} />;
  if (store.kind !== "test") return <>{head}<section className="card stack">
    <h2>{t("This is a real shop")}</h2>
    <p>{t("Invented products belong in a test shop, so they never mix with real sales.")}</p>
    <div className="row"><Link className="button" href="/stores/new?kind=empty">{t("Add a test shop")}</Link></div>
  </section></>;
  const [data, costs] = await Promise.all([
    attempt<{ products: Product[]; orders: number }>(`/stores/${store.id}/test/products`), attempt<SavedCosts>(`/stores/${store.id}/costs`)]);
  if (data instanceof GatewayError) return <>{head}<Problem error={data} /></>;
  const view = (await searchParams).view === "orders" ? "orders" : "products";
  return <>{head}
    <nav className="modes" aria-label={t("Pages in this section")}>
      <Link href="/products" aria-current={view === "products" ? "page" : undefined}>{t("Products")} · {data.products.length}</Link>
      <Link href="/products?view=orders" aria-current={view === "orders" ? "page" : undefined}>{t("Orders")} · {data.orders}</Link>
    </nav>
    <div className="stack" key={store.id}>
      {view === "products" ? <Products store={store.id} products={data.products} orders={data.orders} ai={store.capabilities.ai} />
        : !data.products.length ? <section className="card stack"><h2>{t("Add a product first.")}</h2><p>{t("Orders need something to sell.")}</p>
          <div className="row"><Link className="button" href="/products">{t("Add products")}</Link></div></section> : <>
          <MonthOfOrders store={store.id} orders={data.orders} />
          <Till store={store.id} products={data.products} />
          {!(costs instanceof GatewayError) && <p className="muted small">
            {t("Costs per order in this shop: delivery {carrier}, packaging {packaging}, payment fee {payment}.", {
              carrier: t.money(costs.order_costs.carrier), packaging: t.money(costs.order_costs.packaging), payment: t.percent(costs.order_costs.payment_bps / 10_000) })}{" "}
            <Link href="/costs/orders">{t("Change them")}</Link></p>}</>}
    </div></>;
}
