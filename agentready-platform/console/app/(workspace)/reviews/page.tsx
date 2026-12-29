import Link from "next/link";
import { Badge, Filters, NoStore, PageHead, Problem } from "@/components/blocks";
import { HowTo } from "@/components/how-to";
import { validId } from "@/lib/format";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { ACTIONS, byUrgency, FLAGS } from "@/lib/reviews";

export const generateMetadata = () => titled(msg("Orders waiting for you"));

type Review = { review_id: number; order_id: number; status: string; ai_status: string; created_at: string | null; decided_at: string | null;
  flag_codes: string[]; suggested_action: string | null; currency?: string; total?: string; paid?: boolean };
type ReviewPage = { items: Review[]; next_after_id: number | null };
type Stats = { decision_count: number; comparable_count: number; agreed_count: number; agreement_rate: number | null };

const STATUSES = ["pending", "approved", "rejected"] as const;

export default async function ReviewsPage({ searchParams }: { searchParams: Promise<{ status?: string; after?: string; why?: string; advice?: string }> }) {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const params = await searchParams;
  const status = params.status === "all" ? null : STATUSES.find((value) => value === params.status) ?? "pending";
  const after = validId(params.after);
  const why = params.why && FLAGS[params.why] ? params.why : null;
  const advice = params.advice && ACTIONS[params.advice] ? params.advice : null;
  // The open orders are sorted by urgency, so they come together. The others stay in pages.
  const query = new URLSearchParams({ limit: status === "pending" ? "100" : "25", ...(status ? { status } : {}), ...(after ? { after_id: after } : {}) });
  const [page, stats] = await Promise.all([
    attempt<ReviewPage>(`/stores/${store.id}/reviews?${query}`),
    attempt<Stats>(`/stores/${store.id}/stats`),
  ]);
  const link = (changes: Record<string, string | null>) => {
    const next = Object.entries({ status: status ?? "all", why, advice, ...changes }).filter((entry): entry is [string, string] => !!entry[1]);
    return `/reviews?${new URLSearchParams(next)}`;
  };
  const all = page instanceof GatewayError ? [] : page.items;
  const shown = all.filter(row => (!why || row.flag_codes.includes(why)) && (!advice || row.suggested_action === advice));
  if (status === "pending") shown.sort(byUrgency);
  const count = (test: (row: Review) => boolean) => all.filter(test).length;

  return <>
    <PageHead title={t("Orders waiting for you")}
      lead={t("Unusual orders wait here. You get a suggestion, you decide, and every decision is recorded.")} />
    <div className="stack">
      <HowTo page="reviews" />
      <div><Filters current={status ?? "all"} items={[...STATUSES.map((value) => ({ href: `/reviews?status=${value}`, label: t.label(value), value })),
        { href: "/reviews?status=all", label: t("All"), value: "all" }]} />
        {all.length > 1 && <form className="campaign-controls" method="get">
          <input type="hidden" name="status" value={status ?? "all"} />
          <label className="field">{t("Why it was stopped")}<select name="why" defaultValue={why ?? ""}><option value="">{t("All")}</option>
            {Object.entries(FLAGS).map(([code, flag]) => <option key={code} value={code}>{`${t(flag.name)} (${count(row => row.flag_codes.includes(code))})`}</option>)}</select></label>
          <label className="field">{t("Suggestion")}<select name="advice" defaultValue={advice ?? ""}><option value="">{t("All")}</option>
            {Object.entries(ACTIONS).map(([code, action]) => <option key={code} value={code}>{`${t(action.name)} (${count(row => row.suggested_action === code)})`}</option>)}</select></label>
          <button className="secondary">{t("Show")}</button>
        </form>}</div>
      {page instanceof GatewayError ? <Problem error={page} /> : !shown.length
        ? <section className="card"><p>{status === "pending" && !all.length ? t("No order is waiting for you.") : t("Nothing here.")}{" "}
          {(why || advice) && <Link href={link({ why: null, advice: null })}>{t("Show all of them")}</Link>}</p></section>
        : <><div className="table-wrap"><table className="cards">
          <thead><tr><th>{t("Order")}</th><th className="num">{t("Amount")}</th><th>{t("Why it was stopped")}</th><th>{t("Suggestion")}</th><th>{status === "pending" ? t("Waiting since") : t("Decided")}</th>
            {status !== "pending" && <th>{t("Status")}</th>}</tr></thead>
          <tbody>{shown.map((row) => {
            const action = row.suggested_action ? ACTIONS[row.suggested_action] : undefined;
            return <tr key={row.review_id}>
              <td><Link href={`/reviews/${row.review_id}`} style={{ whiteSpace: "nowrap" }}><strong>{t("Order #{order_id}", { order_id: row.order_id })}</strong></Link></td>
              <td className="num" data-label={t("Amount")}>{row.total ? `${row.total} ${row.currency}` : "—"}</td>
              <td data-label={t("Why it was stopped")}>{row.flag_codes.map(code => t(FLAGS[code]?.name ?? code)).join(", ") || "—"}</td>
              <td data-label={t("Suggestion")}>{action ? <Badge tone={action.tone}>{t(action.name)}</Badge> : row.ai_status === "pending" ? t("Being prepared") : "—"}</td>
              <td data-label={status === "pending" ? t("Waiting since") : t("Decided")}>{t.when(status === "pending" ? row.created_at : row.decided_at)}</td>
              {status !== "pending" && <td data-label={t("Status")}><Badge tone={row.status === "pending" ? "warn" : row.status === "approved" ? "good" : "bad"}>{t.label(row.status)}</Badge></td>}
            </tr>;
          })}</tbody></table></div>
          {page.next_after_id && <p className="pager"><Link href={link({ after: String(page.next_after_id) })}>{t("More reviews →")}</Link></p>}</>}
      {!(stats instanceof GatewayError) && stats.decision_count > 0 && <p className="muted small">{t("{count} decisions so far. You agreed with the suggestion in {rate} of the orders that had one.", { count: stats.decision_count, rate: t.percent(stats.agreement_rate) })}</p>}
    </div>
  </>;
}
