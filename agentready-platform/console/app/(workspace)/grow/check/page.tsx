import { NoStore, PageHead, Problem } from "@/components/blocks";
import { HowTo } from "@/components/how-to";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import type { Idea, Usual } from "../types";
import { Checker } from "./form";

export const generateMetadata = () => titled(msg("Check a product"));

export default async function CheckPage({ searchParams }: { searchParams: Promise<{ name?: string }> }) {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const { name } = await searchParams;
  const chosen = typeof name === "string" ? name.slice(0, 120) : "";
  const head = <><PageHead title={t("Check a product")}
    lead={t("Before you order: what stays from each piece, and how much you can spend on ads and still earn.")} /></>;
  const data = await attempt<{ items: Idea[]; usual: Usual }>(`/stores/${store.id}/ideas`);
  if (data instanceof GatewayError) return <>{head}<Problem error={data} /></>;
  return <>{head}<div className="stack">
    <HowTo page="product" />
    <Checker key={`${store.id}-${chosen}`} store={store.id} name={chosen} usual={data.usual} items={data.items} />
  </div></>;
}
