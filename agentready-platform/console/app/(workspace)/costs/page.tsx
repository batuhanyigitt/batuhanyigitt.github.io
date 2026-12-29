import Link from "next/link";
import { NoStore, PageHead, Problem } from "@/components/blocks";
import { GoalProgress, type Month } from "@/components/goal";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { ExpenseForm, ExpenseList, GoalForm, type Expense } from "./forms";

export const generateMetadata = () => titled(msg("Costs and goal"));

export default async function CostsPage() {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const head = <><PageHead title={t("Costs and goal")}
    lead={t("Ads, rent and subscriptions belong to no single order. Add them here, and the profit page shows what is really left.")} /></>;
  const data = await attempt<{ items: Expense[]; month: Month; this_month: { total: number } }>(`/stores/${store.id}/expenses`);
  if (data instanceof GatewayError) return <>{head}<Problem error={data} /></>;
  const today = data.month.first.slice(0, 8) + String(data.month.day).padStart(2, "0");
  return <>{head}<div className="stack" key={store.id}>
    <section className="card stack" aria-labelledby="goal-h"><h2 id="goal-h">{t("Goal for this month")}</h2>
      {data.month.goal !== null ? <GoalProgress month={data.month} t={t} />
        : <p>{t("This month so far: {amount} after all costs.", { amount: t.money(data.month.profit) })}</p>}
      <GoalForm key={data.month.goal} store={store.id} goal={data.month.goal} /></section>
    <section className="card stack" aria-labelledby="add-h"><h2 id="add-h">{t("Add a cost")}</h2>
      <ExpenseForm store={store.id} today={today} />
      <p className="muted small">{t("Do not add product, delivery, packaging or payment costs here: they are already counted for each order.")}</p></section>
    {data.items.length > 0 && <section aria-labelledby="list-h"><h2 id="list-h">{t("Your costs")}</h2>
      <p style={{ marginBottom: 12 }}>{t("This month so far: {amount}.", { amount: t.money(data.this_month.total) })} <Link href="/profit">{t("See the profit")}</Link></p>
      <ExpenseList store={store.id} items={data.items} /></section>}
  </div></>;
}
