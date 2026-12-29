import { AiOff } from "@/components/ai-off";
import { NoStore, PageHead, Problem } from "@/components/blocks";
import { attempt, can, GatewayError, OPERATIONS, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { ReplyForm, RulesForm } from "./forms";

export const generateMetadata = () => titled(msg("Reply to a customer"));

export default async function ReplyPage() {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const rules = await attempt<{ body: string }>(`/stores/${store.id}/rules`);
  return <>
    <PageHead title={t("Reply to a customer")}
      lead={t("Paste a customer message and get a draft that follows your shop rules. You read it, change it and send it yourself.")} />
    {rules instanceof GatewayError ? <Problem error={rules} /> : <div className="stack" key={store.id}>
      {store.capabilities.ai ? <ReplyForm store={store.id} rules={!!rules.body || store.capabilities.knowledge} />
        : <AiOff owner={store.role === "owner"}>{t("Paste a message from a customer and get a reply that follows your shop rules. You can already write the rules below.")}</AiOff>}
      <RulesForm store={store.id} body={rules.body} editable={can(store, ...OPERATIONS)} />
    </div>}
  </>;
}
