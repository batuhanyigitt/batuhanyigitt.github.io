import { Badge, NoStore, PageHead, Problem } from "@/components/blocks";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { daysLeft, PLAN_NAMES, price, type PlanPage } from "@/lib/plans";
import { ChoosePlan, ManagePayment } from "./forms";

export const generateMetadata = () => titled(msg("Plan"));

const STATES: Record<PlanPage["state"], { label: string; tone: "good" | "warn" | "bad" }> = {
  none: { label: msg("No limits"), tone: "good" }, trial: { label: msg("Running"), tone: "good" },
  active: { label: msg("Active"), tone: "good" }, late: { label: msg("Payment failed"), tone: "bad" },
  ended: { label: msg("Ended"), tone: "bad" },
};

export default async function PlanPageView({ searchParams }: { searchParams: Promise<{ paid?: string }> }) {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const { paid } = await searchParams;
  const org = store.organization_id;
  const head = <><PageHead title={t("Plan")} lead={t("Every plan has every feature. Only the number of shops and people differs.")} /></>;
  const plan = await attempt<PlanPage>(`/organizations/${org}/plan`);
  if (plan instanceof GatewayError) return <>{head}<Problem error={plan} /></>;
  const state = STATES[plan.state];
  const until = plan.until ? t.day(plan.until.slice(0, 10)) : "";
  // eslint-disable-next-line react-hooks/purity -- rendered once per request on the server
  const left = plan.state === "trial" && plan.until ? daysLeft(plan.until, Date.now()) : 0;
  return <>{head}<div className="stack">
    {paid === "1" && <p className="note" role="status">{plan.state === "active" ? t("Thank you! Your plan is on.") : t("Thank you! Your bank is confirming the payment. Open this page again in a minute.")}</p>}
    <section className="card stack" aria-labelledby="now-h">
      <div className="row"><h2 id="now-h" style={{ margin: 0 }}>{plan.plan ? t(PLAN_NAMES[plan.plan]) : t("Your plan")}</h2><Badge tone={state.tone}>{t(state.label)}</Badge></div>
      <p>{plan.state === "none" ? t("This company was set up by hand and has no limits.")
        : plan.state === "trial" ? t.n(left, "{n} day left, until {date}. Then the panel stops, and nothing is charged.", "{n} days left, until {date}. Then the panel stops, and nothing is charged.", { date: until })
        : plan.state === "active" ? plan.subscribed ? t("Paid until {date}. It renews by itself.", { date: until }) : t("Paid until {date}.", { date: until })
        : plan.state === "late" ? t("The last card payment failed. Check your card within a week, or the panel stops.")
        : t("It ended on {date}. Your data is still here. Choose a plan to go on.", { date: until })}</p>
      <p className="muted small">{t.n(plan.shops, "{n} shop", "{n} shops")} · {t.n(plan.people, "{n} person", "{n} people")} · {t("Test shops do not count.")}</p>
      {plan.subscribed && plan.cards && <ManagePayment organization={org} />}
    </section>
    {plan.state !== "none" && !(plan.subscribed && plan.state !== "ended") && <section aria-labelledby="plans-h">
      <h2 id="plans-h">{t("Choose a plan")}</h2>
      <div className="grid">{plan.choices.map(choice => {
        const fits = plan.shops <= choice.shops && plan.people <= choice.people;
        const first = plan.choices.find(other => other.price && plan.shops <= other.shops && plan.people <= other.people);
        return <div className="card stack" style={{ alignContent: "start" }} key={choice.plan}>
          <h3 style={{ margin: 0 }}>{t(PLAN_NAMES[choice.plan])}</h3>
          {choice.price && <div className="stat"><span className="value">{price(t.locale, choice.price.amount, choice.price.currency)}</span>
            <span className="hint">{choice.price.interval === "year" ? t("a year") : t("a month")}{choice.price.tax === "exclusive" && ` ${t("plus VAT")}`}</span></div>}
          <ul className="steps"><li>{t.n(choice.shops, "{n} shop", "{n} shops")}</li><li>{t.n(choice.people, "{n} person", "{n} people")}</li></ul>
          {!fits ? <p className="muted small">{t("Too small for the shops and people you have now.")}</p>
            : choice.price && <ChoosePlan organization={org} plan={choice.plan} primary={choice === first} />}
        </div>;
      })}</div>
      {!plan.cards && <p className="note" style={{ marginTop: 16 }}>{plan.contact
        ? <>{t("Write to us which plan you want, and we turn it on:")}{" "}<a href={`mailto:${plan.contact}`}>{plan.contact}</a></>
        : t("Tell the person who set up AgentReady for you which plan you want.")}</p>}
    </section>}
    <p className="muted small">{t("AI answers are not part of the price: you connect your own AI key and pay that provider directly.")}</p>
  </div></>;
}
