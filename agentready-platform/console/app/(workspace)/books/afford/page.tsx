import { NoStore, PageHead, Problem } from "@/components/blocks";
import { GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { AffordForm } from "./form";

export const generateMetadata = () => titled(msg("Can I afford it?"));

export default async function AffordPage({ searchParams }: { searchParams: Promise<{ kind?: string }> }) {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const { kind } = await searchParams;
  return <><PageHead title={t("Can I afford it?")} lead={t("Try a new employee, a bigger room, a machine or a loan on your own numbers, before you sign anything.")} />
    {store.role !== "owner" ? <Problem error={new GatewayError(403, "forbidden", "")} /> : store.currency !== "PLN" ? <Problem error={new GatewayError(422, "unsupported_currency", msg("Profit reports require a PLN store."))} />
      : <AffordForm key={store.id} store={store.id} first={kind === "loan" || kind === "once" ? kind : "monthly"} />}</>;
}
