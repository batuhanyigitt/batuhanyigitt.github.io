import Link from "next/link";
import { NoStore, PageHead, Problem } from "@/components/blocks";
import { HowTo } from "@/components/how-to";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { readStoreOrders, type ConnectorStatus, type SavedCosts } from "../../readiness/actions";
import { CampaignDemo } from "../../readiness/forms";

export const generateMetadata = () => titled(msg("Can I afford a sale?"));

export default async function CampaignCheckPage() {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const head = <><PageHead title={t("Can I afford a sale?")}
    lead={t("Choose a discount. You see what your past orders would have earned with it. Nothing changes in your shop.")} /></>;
  const [status, costs] = await Promise.all([
    attempt<ConnectorStatus>(`/stores/${store.id}/connector`), attempt<SavedCosts>(`/stores/${store.id}/costs`)]);
  if (costs instanceof GatewayError) return <>{head}<Problem error={costs} /></>;
  if (status instanceof GatewayError) return <>{head}<Problem error={status} /></>;
  const initial = status.orders ? await readStoreOrders(store.id, 30) : {};
  const test = store.kind === "test";
  return <>{head}
    {!!status.orders && <div style={{ marginBottom: 16 }}><HowTo page="check" /></div>}
    {!status.orders && <section className="card stack" style={{ marginBottom: 16 }}><h2>{t("No orders yet")}</h2>
      <p>{test ? t("Create test orders first. It takes one click.") : t("Connect your shop first. The discount is tried on your own orders.")}</p>
      <div className="row"><Link className="button" href={test ? "/products?view=orders" : "/connection"}>{test ? t("Create test orders") : t("Connect the shop")}</Link></div></section>}
    <CampaignDemo key={store.id} store={store.id} costs={costs} initial={initial} connection={status} test={test} ai={store.capabilities.ai} /></>;
}
