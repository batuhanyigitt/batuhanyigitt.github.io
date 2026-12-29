import Link from "next/link";
import { NoStore, PageHead, Problem } from "@/components/blocks";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { readStoreOrders, type SavedCosts } from "../../readiness/actions";
import { MissingCosts, OrderCostsForm, ProductCosts } from "../../readiness/forms";

export const generateMetadata = () => titled(msg("Costs of an order"));

export default async function OrderCostsPage() {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const head = <><PageHead title={t("Costs of an order")}
    lead={t("What you pay for the products, the delivery company, packaging and payments. Every profit is calculated from these.")} /></>;
  const [costs, inspection] = await Promise.all([attempt<SavedCosts>(`/stores/${store.id}/costs`), readStoreOrders(store.id, 90)]);
  if (costs instanceof GatewayError) return <>{head}<Problem error={costs} /></>;
  const missing = inspection.report?.missing_costs ?? [];
  return <>{head}<div className="stack" key={store.id}>
    {missing.length > 0 && <MissingCosts key={missing.length} store={store.id} missing={missing} labels={inspection.report?.labels} />}
    <OrderCostsForm store={store.id} costs={costs.order_costs} />
    {store.kind === "test" ? <p>{t("The purchase price of each product is on the products page.")} <Link href="/products">{t("Products and orders")}</Link></p>
      : <section className="card stack"><h2>{t("Purchase prices of your products")}</h2><ProductCosts store={store.id} costs={costs} labels={inspection.report?.labels} /></section>}
  </div></>;
}
