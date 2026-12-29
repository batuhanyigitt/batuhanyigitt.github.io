import { NoStore, PageHead, Problem } from "@/components/blocks";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import type { Automation } from "../readiness/actions";
import { AutomationPanel, ProspectForm } from "../readiness/forms";

export const generateMetadata = () => titled(msg("Store analyzer"));

export default async function AnalyzerPage() {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const head = <PageHead title={t("Store analyzer")} lead={t("Check product prices, shipping and returns. Get a report with sources and ideas to test.")} />;
  if (store.role !== "owner") return <>{head}<p className="note">{t("Your role in this store cannot open this page.")}</p></>;
  const automation = await attempt<Automation>(`/stores/${store.id}/automation`);
  return <>
    {head}
    <ProspectForm key={store.id} />
    {automation instanceof GatewayError ? <Problem error={automation} /> : <AutomationPanel key={store.id} store={store.id} data={automation} />}
  </>;
}
