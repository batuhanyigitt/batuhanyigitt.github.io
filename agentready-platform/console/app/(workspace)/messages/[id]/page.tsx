import Link from "next/link";
import { notFound } from "next/navigation";
import { Badge, NoStore, PageHead, Problem } from "@/components/blocks";
import { validId } from "@/lib/format";
import { attempt, can, GatewayError, OPERATIONS, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { faceOf } from "@/lib/areas";
import { orderState } from "@/lib/reviews";
import { AnswerForm, SavedAnswer } from "../forms";

export const generateMetadata = () => titled(msg("Message"));

type Message = {
  ticket_id: number; order_id: number | null; subject: string; body: string; status: "new" | "triaged" | "failed"; category: string | null;
  priority: string | null; summary: string | null; suspicious_content: boolean | null; draft_reply: string | null; warnings: string[]; policy_source?: string;
  customer_name: string; customer_email: string; created_at: string | null;
  reply: string | null; answered_at: string | null; answered_by: string | null; reply_sent: boolean; email_on: boolean;
  order: { order_id: number; status: string; route: string | null; currency: string; total: string; items: { name: string; quantity: number }[];
    review: { id: number; status: "pending" | "approved" | "rejected" } | null } | null;
};

const INVENTED = /@example\.(com|org|net)$|\.(example|test|invalid|localhost)$/i;

export default async function MessagePage({ params }: { params: Promise<{ id: string }> }) {
  const t = await getT();
  const { me, store } = await workspace();
  if (!store) return <NoStore />;
  const id = validId((await params).id);
  if (!id) notFound();
  const message = await attempt<Message>(`/stores/${store.id}/tickets/${id}`);
  if (message instanceof GatewayError) {
    if (message.status === 404) notFound();
    return <><p><Link href="/messages">{t("← Messages")}</Link></p><Problem error={message} /></>;
  }
  const name = message.customer_name || t("A customer");
  const invented = INVENTED.test(message.customer_email);
  const reaches = message.email_on && !!message.customer_email && !invented;
  const why = invented ? t("This is an example customer, so no e-mail leaves.")
    : !message.customer_email ? t("We do not know the e-mail address of this customer, so no e-mail leaves.")
      : t("Sending e-mail is not set up on this platform, so no e-mail leaves by itself. After saving you can send the answer from your own mailbox.");
  const draft = message.draft_reply?.replace("[agent name]", me.user.name) ?? null;
  const answerTo = `Re: ${message.subject}`; // i18n-ignore: the same in every language
  const { order } = message;

  return (
    <>
      <PageHead back={{ href: message.answered_at ? "/messages?show=answered" : "/messages", label: t("← Messages") }} title={message.subject}>
        <span className="row">{message.priority === "high" && !message.answered_at && <Badge tone="bad">{t("Urgent")}</Badge>}
          <Badge tone={message.answered_at ? "good" : "warn"}>{message.answered_at ? t("Answered") : t("Waiting for your answer")}</Badge></span>
      </PageHead>
      <div className="stack">
        <section className="card talk" aria-label={t("Conversation")}>
          <div className="from"><span className="face" data-area={faceOf(name)} aria-hidden="true">{name.slice(0, 1).toUpperCase()}</span>
            <div className="bubble"><p className="small"><strong>{name}</strong> <span className="muted">{[message.customer_email, t.when(message.created_at)].filter(Boolean).join(" · ")}</span></p>
              <p className="said-text">{message.body}</p></div></div>
          {message.reply && <div className="from ours"><div className="bubble">
            <p className="small"><strong>{t("Your answer")}</strong> <span className="muted">{message.answered_by} · {t.when(message.answered_at)}</span></p>
            <p className="said-text">{message.reply}</p></div></div>}
        </section>
        {message.suspicious_content && <p className="alert">{t("This message tries to give orders to a computer program. Read it carefully before you answer.")}</p>}
        {order && <section className="card row between" aria-label={t("Order")}>
          <div><strong>{t("Order #{order_id}", { order_id: order.order_id })}</strong> <Badge tone={orderState(order).tone}>{t(orderState(order).text)}</Badge>
            <p className="muted">{order.items.map((item) => `${item.quantity} × ${item.name}`).join(", ")} · {order.total} {order.currency}</p></div>
          {can(store, ...OPERATIONS) && <Link href={`/orders/${order.order_id}`}>{t("Open the order →")}</Link>}
        </section>}
        {message.answered_at
          ? <SavedAnswer sent={message.reply_sent} to={message.customer_email} why={why} subject={answerTo} text={message.reply ?? ""} own={!invented} />
          : <AnswerForm key={id} id={id} draft={draft} to={reaches ? message.customer_email : null} from={me.user.email} why={why} />}
        {store.capabilities.knowledge && !message.answered_at && <p><Link href={`/knowledge?${new URLSearchParams({ q: message.subject, view: "customer" })}`}>{t("What do our shop rules say about this? →")}</Link></p>}
      </div>
    </>
  );
}
