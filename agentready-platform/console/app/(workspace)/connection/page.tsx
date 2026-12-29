import Link from "next/link";
import { NoStore, PageHead, Problem } from "@/components/blocks";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import type { ConnectorStatus } from "../readiness/actions";
import { StoreSteps } from "../stores/new/steps";
import { ConnectStore } from "./connect";
import { Openers, type Opener } from "./openers";

export const generateMetadata = () => titled(msg("Shop connection"));

export default async function ConnectionPage() {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const head = <PageHead title={t("Connect {store}", { store: store.name })}
    lead={t("The WordPress plugin sends orders, prices and stock. It never sends names, addresses or e-mails of customers.")} />;
  if (store.role !== "owner") return <>{head}<p className="note">{t("Your role in this store cannot open this page.")}</p></>;
  if (store.kind === "test") return <>{head}<p className="note">{t("A test shop needs no connection.")} <Link href="/products">{t("Products and test orders")}</Link></p></>;
  const status = await attempt<ConnectorStatus>(`/stores/${store.id}/connector`);
  if (status instanceof GatewayError) return <>{head}<Problem error={status} /></>;
  const openers = status.last_used_at ? await attempt<{ items: Opener[] }>(`/stores/${store.id}/openers`) : null;
  return <>{head}<div className="stack" key={store.id}>
    {!status.last_used_at && <StoreSteps at={3} />}
    <ConnectStore store={store.id} domain={store.domain} first={status} />
    {openers && !(openers instanceof GatewayError) && <section className="card stack" aria-labelledby="open-h"><h2 id="open-h">{t("Opening the panel from WordPress")}</h2>
      <p>{t("In WordPress open WooCommerce, AgentReady. You see a short summary there, and the button “Open the panel”.")}</p><Openers store={store.id} items={openers.items} /></section>}</div></>;
}
