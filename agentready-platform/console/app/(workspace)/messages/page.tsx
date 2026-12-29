import Link from "next/link";
import { Badge, Filters, NoStore, PageHead, Problem } from "@/components/blocks";
import { validId } from "@/lib/format";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { faceOf } from "@/lib/areas";
import { AddExamples } from "./forms";

export const generateMetadata = () => titled(msg("Messages"));

type Message = {
  ticket_id: number; order_id: number | null; subject: string; category: string | null; priority: string | null; customer_name: string;
  created_at: string | null; answered_at: string | null; answered_by: string | null; suspicious_content: boolean | null;
};
type MessagesPage = { items: Message[]; next_before_id: number | null };

export default async function MessagesPage({ searchParams }: { searchParams: Promise<{ show?: string; before?: string }> }) {
  const t = await getT();
  const { me, store } = await workspace();
  if (!store) return <NoStore />;
  const params = await searchParams;
  const answered = params.show === "answered";
  const before = validId(params.before);
  const query = new URLSearchParams({ limit: "25", answered: String(answered), ...(before ? { before_id: before } : {}) });
  const [page, count] = await Promise.all([attempt<MessagesPage>(`/stores/${store.id}/tickets?${query}`),
    attempt<{ waiting: number }>(`/stores/${store.id}/tickets/waiting`)]);
  const waiting = count instanceof GatewayError ? null : count.waiting;

  return (
    <>
      <PageHead title={t("Messages")}
        lead={waiting ? t.n(waiting, "{n} customer waits for your answer. Open the message and answer here.", "{n} customers wait for your answer. Open a message and answer here.")
          : t("Messages from your customers. Open a message and answer here.")} />
      <Filters current={answered ? "answered" : null} items={[
        { href: "/messages", label: t("Waiting for your answer") + (waiting ? ` (${waiting})` : ""), value: null },
        { href: "/messages?show=answered", label: t("Answered"), value: "answered" },
      ]} />
      {page instanceof GatewayError ? <Problem error={page} /> : <div className="stack">
        {page.items.length > 0 && <ul className="inbox">{page.items.map((message) => {
          const urgent = message.priority === "high" || message.priority === "urgent";
          const name = message.customer_name || t("A customer");
          return <li key={message.ticket_id} className={!answered && urgent ? "urgent" : undefined}>
            <Link href={`/messages/${message.ticket_id}`}>
              <span className="face" data-area={faceOf(name)} aria-hidden="true">{name.slice(0, 1).toUpperCase()}</span>
              <span className="what"><strong>{message.subject}</strong>
                <span className="muted small">{[name, message.order_id && t("Order #{order_id}", { order_id: message.order_id }), t.when(message.created_at)].filter(Boolean).join(" · ")}</span>
                <span className="row">{urgent && !answered && <Badge tone="bad">{t("Urgent")}</Badge>}
                  {message.category && message.category !== "other" && <Badge>{t.label(message.category)}</Badge>}
                  {message.suspicious_content && <Badge tone="warn">{t("Suspicious content")}</Badge>}</span></span>
              <span className="go">{answered ? t("Read") : t("Answer")} →</span>
            </Link></li>;
        })}</ul>}
        {page.items.length === 0 && <section className="card"><p>{answered ? t("You have not answered any message yet.") : t("Nobody is waiting. All messages are answered.")}</p></section>}
        {page.next_before_id && <p><Link href={`/messages?${new URLSearchParams({ ...(answered ? { show: "answered" } : {}), before: String(page.next_before_id) })}`}>{t("Older messages →")}</Link></p>}
        {!answered && me.user.email.endsWith("@demo.example") && <AddExamples />}
      </div>}
    </>
  );
}
