import { AdviceList, type Advice } from "@/components/advice";
import { AiOff } from "@/components/ai-off";
import { NoStore, PageHead, Problem } from "@/components/blocks";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { NoOrders } from "../books/no-orders";
import { Chat } from "./chat";

export const generateMetadata = () => titled(msg("Your adviser"));

export default async function AskPage() {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const head = <PageHead title={t("Your adviser")} lead={t("It looks through your whole shop, tells you which step brings the most money, and counts any “what if” before you do it.")} />;
  const advice = await attempt<Advice>(`/stores/${store.id}/adviser`);
  if (advice instanceof GatewayError) return <>{head}<Problem error={advice} /></>;
  if (advice.empty) return <>{head}<NoOrders store={store} t={t} /></>;
  const later = new Date(Date.parse(advice.today) + 14 * 86_400_000).toISOString().slice(0, 10);
  return <>{head}<div className="stack" key={store.id} style={{ gap: 28 }}>
    <section className="stack" aria-labelledby="next-h"><h2 id="next-h" className="result">{advice.a_month > 0 ? t("These steps are worth {amount} more profit a month.", { amount: t.money(advice.a_month) })
      : advice.steps.length ? t("This is what to do next.") : t("Nothing to do right now. Prices, stock and bills look fine.")}</h2>
      <AdviceList advice={advice} costs={store.kind === "test" ? "/products" : "/costs/orders"} t={t} />
      <p className="muted small">{t("Counted from your last 30 days, if the number of buyers stays the same. This part works without AI.")}</p></section>
    {store.capabilities.ai ? <Chat store={store.id} today={advice.today} later={later} />
      : <AiOff owner>{t("Then you can also ask in your own words: “What if I raise my prices by 5%?”, “Can I hire someone?”, “How much VAT do I pay?” It counts the answer on your numbers, and writes down a bill that you paste.")}</AiOff>}
  </div></>;
}
