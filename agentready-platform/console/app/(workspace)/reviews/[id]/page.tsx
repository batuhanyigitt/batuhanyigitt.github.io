import Link from "next/link";
import { notFound } from "next/navigation";
import { Badge, NoStore, PageHead, Problem } from "@/components/blocks";
import { validId } from "@/lib/format";
import { attempt, can, GatewayError, OPERATIONS, workspace } from "@/lib/gateway";
import { ACTIONS, REASONS, SHOP_STATUS } from "@/lib/reviews";
import { Decision, Reason, WhoAndWhere, type Flag, type People } from "@/components/order";
import DecisionForm from "./decision-form";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";

export const generateMetadata = () => titled(msg("Review"));

type Review = {
  review_id: number; order_id: number; status: "pending" | "approved" | "rejected"; ai_status: string;
  created_at: string | null; decided_at: string | null;
  flags: Flag[];
  ai_result: { suggested_action: string; risk_level: string; reasons: string[] } | null;
  decided_by: string | null; decision_reason: string | null;
  woo_note: { state: string; note_id?: number; error?: string; last_error?: string | null };
  woo_hold?: { state: "off" | "pending" | "held" | "failed" | "missing"; error?: string };
  order: People & { status: string; currency: string; total: string };
};

const RISK: Record<string, string> = { low: msg("Risk: low"), medium: msg("Risk: medium"), high: msg("Risk: high") };

/** What the warehouse sees in WooCommerce while the order waits. */
const HOLD: Record<string, string> = {
  held: msg("This order is on hold in WooCommerce. It goes back to “Processing” when you approve it."),
  pending: msg("The order is being put on hold in WooCommerce."),
  failed: msg("The order could not be put on hold in WooCommerce. Put it on hold there yourself, so that nobody sends it."),
  missing: msg("This order is not in your WooCommerce shop. There is nothing to put on hold."),
  off: msg("This order is not on hold in WooCommerce. Tell the person who packs, or put it on hold there."),
};

export default async function ReviewPage({ params }: { params: Promise<{ id: string }> }) {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const id = validId((await params).id);
  if (!id) notFound();
  const review = await attempt<Review>(`/stores/${store.id}/reviews/${id}`);
  if (review instanceof GatewayError && review.status === 404) notFound();

  return (
    <>
      <PageHead back={{ href: "/reviews", label: t("← Orders waiting for you") }} title={t("Review #{id}", { id })} />
      {review instanceof GatewayError ? <Problem error={review} /> : (
        <div className="stack">
          {review.status === "pending" && review.woo_hold && (review.woo_hold.state !== "off" || review.order.status === "processing") &&
            <p className={review.woo_hold.state === "failed" || review.woo_hold.state === "off" ? "alert" : "note"}>{t(HOLD[review.woo_hold.state])}</p>}
          <section className="card stack" aria-labelledby="order-h">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <h2 id="order-h">{t("Order #{order_id}", { order_id: review.order_id })}</h2>
              <Badge tone={review.status === "pending" ? "warn" : review.status === "approved" ? "good" : "bad"}>
                {t.label(review.status)}
              </Badge>
            </div>
            <dl className="facts">
              <div><dt>{t("WooCommerce status")}</dt><dd>{t(SHOP_STATUS[review.order.status] ?? review.order.status)}</dd></div>
              <div><dt>{t("Amount")}</dt><dd>{review.order.total} {review.order.currency}</dd></div>
            </dl>
            <WhoAndWhere order={review.order} />
            <p><Link href={`/orders/${review.order_id}`}>{t("See the products and all checks →")}</Link></p>
          </section>
          <section className="card stack" aria-labelledby="flags-h">
            <h2 id="flags-h">{t("Why it was flagged")}</h2>
            {review.flags.length ? (
              <ul className="steps">
                {review.flags.map((flag, index) => <Reason key={`${flag.code}-${index}`} flag={flag} />)}
              </ul>
            ) : <p className="muted">{t("No rule flags.")}</p>}
          </section>
          <section className="card" aria-labelledby="ai-h">
            <h2 id="ai-h">{t("Suggestion")}</h2>
            {review.ai_result ? (
              <>
                <p className="row">
                  <Badge tone={ACTIONS[review.ai_result.suggested_action]?.tone}>{t(ACTIONS[review.ai_result.suggested_action]?.name ?? review.ai_result.suggested_action)}</Badge>
                  <Badge tone={review.ai_result.risk_level === "high" ? "bad" : review.ai_result.risk_level === "medium"
                    ? "warn" : "good"}>{t(RISK[review.ai_result.risk_level] ?? review.ai_result.risk_level)}</Badge>
                </p>
                <ul style={{ paddingLeft: 18, marginTop: 10 }}>
                  {review.ai_result.reasons.map((reason, index) => <li key={index}>{REASONS.includes(reason) ? t(reason) : reason}</li>)}
                </ul>
                <p className="muted small" style={{ marginTop: 10 }}>
                  {t("Only a suggestion. Names, contacts and addresses are never sent to an AI provider.")}
                </p>
              </>
            ) : <p className="muted">{t("No recommendation yet.")}</p>}
          </section>
          <section className="card" aria-labelledby="decision-h">
            <h2 id="decision-h">{t("Decision")}</h2>
            {review.status === "pending" ? (
              can(store, ...OPERATIONS) ? <DecisionForm id={id} /> : <p className="muted">{t("Waiting for an operator.")}</p>
            ) : (
              <Decision decision={{ status: review.status, by: review.decided_by, reason: review.decision_reason, at: review.decided_at, woo_note: review.woo_note }}
                status={review.order.status} paid mayAct={can(store, ...OPERATIONS)} />
            )}
          </section>
        </div>
      )}
    </>
  );
}
