import { AiOff } from "@/components/ai-off";
import { NoStore, PageHead, Problem } from "@/components/blocks";
import { attempt, can, GatewayError, OPERATIONS, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { Writer } from "./form";

export const generateMetadata = () => titled(msg("Write a text"));

export default async function WriterPage() {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  // Product names are only a help while typing, so the page works without them.
  const plan = store.role === "owner" && store.currency === "PLN" ? await attempt<{ products: { label: string }[] }>(`/stores/${store.id}/plan`) : null;
  const products = plan && !(plan instanceof GatewayError) ? plan.products.map(row => row.label).filter(Boolean).slice(0, 100) : [];
  return <>
    <PageHead title={t("Write a text")} lead={t("Product descriptions, Google texts, posts and newsletters from facts that you give.")} />
    {!can(store, ...OPERATIONS) ? <Problem error={new GatewayError(403, "forbidden", "")} />
      : !store.capabilities.ai ? <AiOff owner={store.role === "owner"}>{t("Type a few facts about a product and get a description, a text for Google, a post or a newsletter.")}</AiOff>
        : <Writer key={store.id} store={store.id} products={[...new Set(products)]} />}
  </>;
}
