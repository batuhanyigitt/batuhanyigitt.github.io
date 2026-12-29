import { NoStore, PageHead, Problem } from "@/components/blocks";
import { GatewayError, workspace } from "@/lib/gateway";
import AskForm from "./ask-form";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";

export const generateMetadata = () => titled(msg("Knowledge base"));

export default async function KnowledgePage({ searchParams }: { searchParams: Promise<{ q?: string; view?: string }> }) {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const params = await searchParams;
  const question = typeof params.q === "string" ? params.q.slice(0, 2000) : "";
  const view = params.view === "customer" ? "customer" : "team";
  const teamClearance = store.role === "support_agent" ? "support_agent" : "staff";

  return (
    <>
      <PageHead title={t("Knowledge base")}
        lead={t("Ask about this store's policies, manuals and procedures. Every answer cites its passage, and only documents your role may read are searched.")} />
      {store.capabilities.knowledge
        ? <AskForm initialQuestion={question} initialView={view} teamClearance={teamClearance} />
        : <Problem error={new GatewayError(409, "not_connected", msg("The knowledge base is not connected for this store yet."))} />}
    </>
  );
}
