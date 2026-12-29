import { Badge, NoStore, PageHead, Problem } from "@/components/blocks";
import { TOPIC_LABELS } from "@/lib/format";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg, type Translate } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";

export const generateMetadata = () => titled(msg("Activity"));

type Decisions = {
  items: { id: number; order_id: number | null; actor: string; action: string; ai_suggestion: string | null;
    ai_agreed: boolean | null; created_at: string }[];
};
type Events = { items: { id: number; at: string; action: string; actor: string | null; details: Record<string, unknown> }[] };

const ACTIONS: Record<string, string> = {
  "review.decided": msg("Review decided"),
  "knowledge.asked": msg("Knowledge question"),
  "readiness.authorized": msg("Storefront permission recorded"),
  "readiness.revoked": msg("Storefront permission withdrawn"),
  "readiness.scanned": msg("Storefront checked"),
  "connector.key_created": msg("Store connection key created"),
  "connector.key_revoked": msg("Store disconnected"),
  "connector.orders_deleted": msg("Received store orders deleted"),
  "costs.saved": msg("Product costs saved"),
  "store.created": msg("Store created"),
  "store.changed": msg("Store name or address changed"),
  "test.orders_created": msg("Test orders created"),
  "rules.saved": msg("Shop rules saved"),
  "costs.other_saved": msg("Other cost added"),
  "goal.saved": msg("Profit goal changed"),
  "bill.saved": msg("Bill saved"),
  "accounting.saved": msg("Taxes and money in the bank saved"),
  "auth.opened_from_wordpress": msg("Panel opened from WordPress"),
  "panel.opener_added": msg("A person may open the panel from WordPress"),
  "panel.opener_removed": msg("A person may no longer open the panel from WordPress"),
  "campaign.saved": msg("Campaign saved"),
  "reply.drafted": msg("Reply drafted with AI"),
};

function detail(t: Translate, action: string, details: Record<string, unknown>): string {
  if (action === "review.decided") return t("Review #{id}: {decision}", { id: String(details.review_id), decision: t.label(details.decision === "approve" ? "approved" : "rejected") });
  if (action === "knowledge.asked")
    return `${details.view === "customer" ? t("Customer view") : t("Team view")} · ${t.label(String(details.status))}`;
  if (action === "readiness.authorized") return t("{domain} · by {name}", { domain: String(details.domain), name: String(details.authorized_by) });
  if (action === "readiness.scanned") return `${details.domain}`;
  if (["store.changed", "costs.other_saved", "campaign.saved"].includes(action)) return String(details.name ?? "");
  if (action === "test.orders_created") return t.n(Number(details.orders), "{n} order", "{n} orders");
  if (action === "reply.drafted") return t(TOPIC_LABELS[String(details.topic)] ?? "");
  if (action === "costs.saved")
    return t.n(Number(details.products), "{n} product", "{n} products") + (details.correct_past ? " · " + t("earlier sales corrected") : "");
  return "";
}

export default async function ActivityPage() {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const [decisions, events] = await Promise.all([
    store.capabilities.orders ? attempt<Decisions>(`/stores/${store.id}/audit?limit=25`) : Promise.resolve(null),
    attempt<Events>(`/stores/${store.id}/activity?limit=25`),
  ]);

  return (
    <>
      <PageHead title={t("Activity")}
        lead={t("Append-only history. Order decisions are recorded by CommerceFlow; workspace events by the platform.")} />
      <div className="stack">
        {decisions && (
          <section aria-labelledby="decisions-h">
            <h2 id="decisions-h">{t("Order decisions")}</h2>
            {decisions instanceof GatewayError ? <Problem error={decisions} /> : (
              <div className="table-wrap">
                <table>
                  <thead><tr><th>{t("When")}</th><th>{t("Order")}</th><th>{t("Decision")}</th><th>{t("Operator")}</th><th>{t("AI suggested")}</th><th>{t("Agreed")}</th></tr></thead>
                  <tbody>
                    {decisions.items.map((row) => (
                      <tr key={row.id}>
                        <td>{t.when(row.created_at)}</td>
                        <td>{row.order_id ? `#${row.order_id}` : "—"}</td>
                        <td><Badge tone={row.action.endsWith("approved") ? "good" : "bad"}>{t.label(row.action.split(".")[1])}</Badge></td>
                        <td>{row.actor}</td>
                        <td>{t.label(row.ai_suggestion)}</td>
                        <td>{row.ai_agreed === null ? "—" : row.ai_agreed ? t("Yes") : t("No")}</td>
                      </tr>
                    ))}
                    {decisions.items.length === 0 && <tr><td colSpan={6} className="muted">{t("No decisions yet.")}</td></tr>}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        )}
        <section aria-labelledby="events-h">
          <h2 id="events-h">{t("Workspace events")}</h2>
          {events instanceof GatewayError ? <Problem error={events} /> : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>{t("When")}</th><th>{t("Event")}</th><th>{t("Details")}</th><th>{t("By")}</th></tr></thead>
                <tbody>
                  {events.items.map((row) => (
                    <tr key={row.id}>
                      <td>{t.when(row.at)}</td>
                      <td>{t(ACTIONS[row.action] ?? row.action)}</td>
                      <td>{detail(t, row.action, row.details)}</td>
                      <td>{row.actor ?? "—"}</td>
                    </tr>
                  ))}
                  {events.items.length === 0 && <tr><td colSpan={4} className="muted">{t("No events yet.")}</td></tr>}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
