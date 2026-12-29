import { Badge } from "@/components/badge";
import { ADDRESS, FLAGS, FROM_SHOP, SHOP_REASONS, SHOP_STATUS } from "@/lib/reviews";
import { SyncAgain } from "@/components/sync-again";
import { msg } from "@/lib/i18n";
import { getT } from "@/lib/locale";

export type People = {
  customer: { name: string; email: string; phone: string; billing_address: string; shipping_address: string };
  delivery: { name: string; street: string; postcode: string; city: string; country: string } | null;
  customer_note: string;
};
export type Flag = { code: string; detail?: string };

/** Who ordered and where the parcel goes: what a person compares before sending it. */
export async function WhoAndWhere({ order }: { order: People }) {
  const t = await getT();
  const { customer, delivery } = order;
  return <>
    <dl className="facts wide">
      <div><dt>{t("Parcel goes to")}</dt><dd>{delivery
        ? <address>{delivery.name}<br />{delivery.street || "—"}<br />{delivery.postcode} {delivery.city}<br />{delivery.country}</address>
        : customer.shipping_address || customer.billing_address || t("No delivery address")}</dd></div>
      <div><dt>{t("Customer")}</dt><dd>{customer.name || "—"}<br />{customer.email || t("No e-mail")}<br />{customer.phone || t("No phone number")}</dd></div>
      <div><dt>{t("Billing address")}</dt><dd>{customer.billing_address || "—"}</dd></div>
    </dl>
    <h3>{t("What the customer wrote")}</h3>
    {order.customer_note ? <p className="draft">{order.customer_note}</p> : <p className="muted">{t("No note.")}</p>}
  </>;
}

/** One reason to look at an order, in plain sentences. */
export async function Reason({ flag }: { flag: Flag }) {
  const t = await getT();
  const known = FLAGS[flag.code];
  const problems = flag.code === "ADDRESS_CHECK" ? (flag.detail ?? "").split(", ").filter((reason) => ADDRESS[reason]) : [];
  return <li><strong>{t(known?.name ?? flag.code)}</strong>
    {problems.length > 0 && <><br />{problems.map((reason) => t(ADDRESS[reason])).join(" ")}</>}
    {known && <><br /><span className="muted">{t(known.look)}</span></>}
    {flag.detail && !problems.length && flag.code !== "NAME_CHECK" && <><br /><span className="muted small">{flag.detail}</span></>}</li>;
}

export async function Checks({ checks, passed }: { checks: (Flag & { ok: boolean })[]; passed: Record<string, string> }) {
  const t = await getT();
  return <ul className="checks">{checks.map((check) => check.ok
    ? <li key={check.code}><Badge tone="good">{t("OK")}</Badge> <span>{t(passed[check.code] ?? check.code)}</span></li>
    : <li key={check.code} className="found"><Badge tone="bad">{t("Look")}</Badge> <ul className="plain"><Reason flag={check} /></ul></li>)}</ul>;
}

export type Decided = { status: string; by: string | null; reason: string | null; at: string | null; woo_note: { state: string } };
const SYNC: Record<string, string> = {
  pending: msg("WooCommerce gets this decision in a few seconds. This page follows by itself."),
  failed: msg("WooCommerce does not have this decision yet, because it did not accept it."),
  missing: msg("This order is not in your WooCommerce shop, so the decision is recorded here only."),
  off: msg("This shop does not accept decisions from here yet, so change the order in WooCommerce too."),
};

/** Who decided, why, and whether WooCommerce already says the same. */
export async function Decision({ decision, status, paid, mayAct }: { decision: Decided; status: string; paid: boolean; mayAct: boolean }) {
  const t = await getT();
  const shop = decision.by === FROM_SHOP, state = decision.woo_note.state, same = shop || state === "written";
  return <>
    <p><strong>{decision.status === "approved" ? t("Approved") : t("Rejected")}</strong>{" "}
      {t("by {decided_by} · {decided_at}", { decided_by: decision.by ?? "—", decided_at: t.when(decision.at) })}</p>
    {decision.reason && <p className="muted">{SHOP_REASONS.includes(decision.reason) ? t(decision.reason) : decision.reason}</p>}
    <div className={state === "failed" ? "sync failed" : same ? "sync done" : "sync"}>
      <span className="sync-mark" aria-hidden="true">{same ? "✓" : state === "failed" ? "!" : "…"}</span>
      <div><strong>{FROM_SHOP}: {t(SHOP_STATUS[status] ?? status)}</strong>
        <p>{same ? shop ? t("The decision was made in WooCommerce. Both sides say the same.") : t("WooCommerce has this decision. Both sides say the same.") : t(SYNC[state] ?? SYNC.off)}</p></div>
      {state === "failed" && !shop && mayAct && <SyncAgain />}
    </div>
    {status === "cancelled" && <p className="muted">{t("The products are back in stock.")}{" "}
      {paid && t("Did the customer already pay? A cancelled order does not send the money back. Open the order in WooCommerce and choose Refund.")}</p>}
  </>;
}
