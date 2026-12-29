"use client";

import { useState, useTransition } from "react";
import { useT } from "@/components/i18n";
import type { Result } from "@/lib/api";
import { TOPIC_LABELS } from "@/lib/format";
import { draftReply, saveRules, type Draft } from "./actions";

export function ReplyForm({ store, rules }: { store: number; rules: boolean }) {
  const t = useT();
  const [state, setState] = useState<Result<Draft>>({});
  const [copied, setCopied] = useState(false);
  const [pending, start] = useTransition();
  const draft = state.data;
  return <section className="card stack" aria-labelledby="message-h">
    <h2 id="message-h">{t("Message from the customer")}</h2>
    <form className="stack" onSubmit={event => {
      event.preventDefault();
      const message = String(new FormData(event.currentTarget).get("message"));
      setCopied(false);
      start(async () => {
        try {
          setState(await draftReply(store, message));
        } catch {
          setState({ error: t("The platform did not answer in time. Try again.") });
        }
      });
    }}>
      <label className="field">{t("Paste the message in any language")}
        <textarea name="message" rows={6} required minLength={5} maxLength={5000} /></label>
      <p className="muted small">{t("Names, e-mails, phone numbers and addresses are hidden before the message leaves the platform.")}
        {!rules && " " + t("Write your shop rules below, so the draft can use them.")}</p>
      <div className="row"><button className="primary" disabled={pending}>{pending ? t("Writing…") : t("Write a draft")}</button></div>
    </form>
    {state.error && <p className="alert" role="alert">{state.error}</p>}
    {draft && <div className="stack" aria-live="polite">
      <div className="row"><span className="badge">{t(TOPIC_LABELS[draft.topic] ?? draft.topic)}</span>
        {draft.urgent && <span className="badge bad">{t("Urgent")}</span>}<span>{draft.summary}</span></div>
      <label className="field">{t("Draft · edit it before you send it")}
        <textarea key={draft.reply} id="draft" rows={10} defaultValue={draft.reply} /></label>
      <div className="row"><button type="button" className="secondary" onClick={() => {
        const field = document.getElementById("draft") as HTMLTextAreaElement;
        navigator.clipboard?.writeText(field.value).then(() => setCopied(true), () => field.select());
      }}>{copied ? t("Copied") : t("Copy")}</button><span className="muted small">{t("Nothing is sent from here.")}</span></div>
      {draft.missing && <p className="note">{t("A rule that would help: {rule}", { rule: draft.missing })}</p>}
      <details><summary>{t.n(Object.keys(draft.sources).length, "{n} shop rule used", "{n} shop rules used")}</summary>
        {Object.entries(draft.sources).map(([id, text]) => <p key={id} className="passage">{text}</p>)}</details>
      <details><summary>{t("What the AI provider received")}</summary><p className="passage">{draft.sent}</p></details>
    </div>}
  </section>;
}

export function RulesForm({ store, body, editable }: { store: number; body: string; editable: boolean }) {
  const t = useT();
  const [notice, setNotice] = useState<{ error?: string; saved?: boolean }>({});
  const [pending, start] = useTransition();
  return <section className="card stack" aria-labelledby="rules-h">
    <h2 id="rules-h">{t("Your shop rules")}</h2>
    <p>{t("Returns, delivery times, payment, complaints. One short paragraph for each rule. A draft may promise only what is written here or in the knowledge base.")}</p>
    <form className="stack" onSubmit={event => {
      event.preventDefault();
      const text = String(new FormData(event.currentTarget).get("body"));
      start(async () => {
        try {
          const result = await saveRules(store, text);
          setNotice({ error: result.error, saved: !result.error });
        } catch {
          setNotice({ error: t("The platform did not answer in time. Try again.") });
        }
      });
    }}>
      <label className="field">{t("Rules")}<textarea name="body" rows={8} maxLength={20000} defaultValue={body} readOnly={!editable}
        placeholder={t("Returns: 14 days from delivery. The customer pays for the return parcel.\n\nDelivery: orders paid before 12:00 leave the same day.")} /></label>
      {editable && <div className="row"><button className="secondary" disabled={pending}>{t("Save rules")}</button></div>}
      {notice.error && <p className="alert" role="alert">{notice.error}</p>}
      {notice.saved && <p className="note" role="status">{t("Saved.")}</p>}
    </form>
  </section>;
}
