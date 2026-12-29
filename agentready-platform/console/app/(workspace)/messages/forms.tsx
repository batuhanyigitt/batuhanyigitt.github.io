"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useAction } from "@/components/action";
import { useT } from "@/components/i18n";
import { addExamples, answer } from "./actions";

/** `to` is the address that the e-mail goes to. Without it the answer is only saved, and the page says so before. */
export function AnswerForm({ id, draft, to, from, why }: { id: string; draft: string | null; to: string | null; from: string; why: string }) {
  const t = useT();
  const router = useRouter();
  const [text, setText] = useState("");
  const { pending, run, notice } = useAction();
  return <section className="card stack" aria-labelledby="answer-h">
    <div className="row between"><h2 id="answer-h">{t("Your answer")}</h2>
      {draft && <button type="button" className="secondary" onClick={() => setText(draft)}>{t("Use the suggested answer")}</button>}</div>
    <form className="stack" onSubmit={(event) => { event.preventDefault(); run(() => answer(id, text), () => router.refresh()); }}>
      <label className="field"><span className="muted small">{to ? t("Goes by e-mail to {to}. When the customer writes back, it comes to {from}.", { to, from }) : why}</span>
        <textarea rows={8} required minLength={2} maxLength={5000} value={text} onChange={(event) => setText(event.target.value)}
          aria-labelledby="answer-h" placeholder={t("Write your answer here.")} /></label>
      <div className="row"><button className="primary" disabled={pending || text.trim().length < 2}>
        {pending ? t("Sending…") : to ? t("Send the answer") : t("Save the answer")}</button></div>
      {notice}
    </form>
  </section>;
}

export function SavedAnswer({ sent, to, why, subject, text, own }: { sent: boolean; to: string; why: string; subject: string; text: string; own: boolean }) {
  const t = useT();
  const [copied, setCopied] = useState(false);
  if (sent) return <p className="note">{t("The answer went to {to} by e-mail.", { to })}</p>;
  return <section className="card stack"><p>{t("The answer is saved here.")} {why}</p>
    <div className="row">
      {own && to && <a className="button" href={`mailto:${encodeURIComponent(to)}?${new URLSearchParams({ subject, body: text }).toString().replaceAll("+", "%20")}`}>{t("Send it from my mailbox")}</a>}
      <button type="button" className="secondary" onClick={async () => { await navigator.clipboard.writeText(text); setCopied(true); }}>{copied ? t("Copied") : t("Copy the answer")}</button>
    </div></section>;
}

export function AddExamples() {
  const t = useT();
  const router = useRouter();
  const { pending, run, notice } = useAction();
  return <section className="card stack"><div className="row between">
    <div><strong>{t("Want to practise?")}</strong><p className="muted">{t("Get 6 messages from invented customers and answer them. Only this demo account has this button.")}</p></div>
    <button type="button" className="secondary" disabled={pending} onClick={() => run(addExamples, () => router.refresh())}>{pending ? t("Adding…") : t("Add example messages")}</button></div>
    {notice}</section>;
}
