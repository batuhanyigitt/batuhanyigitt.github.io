"use client";

import { useActionState, useRef } from "react";
import { decide } from "./actions";
import { useT } from "@/components/i18n";
import { msg } from "@/lib/i18n";

const READY = [msg("The note explains it."), msg("I asked the customer and the answer is fine."), msg("We know this customer."), msg("The customer did not answer."), msg("The address or the payment looks wrong.")];

export default function DecisionForm({ id, order = null }: { id: string; order?: string | null }) {
  const t = useT();
  const text = useRef<HTMLTextAreaElement>(null);
  const [state, submit, pending] = useActionState(decide.bind(null, id, order), { error: null });
  return (
    <form action={submit} className="form">
      <div className="chips"><span className="muted small">{t("Ready reasons:")}</span>
        {READY.map(item => <button key={item} type="button" onClick={() => { if (text.current) text.current.value = t(item); }}>{t(item)}</button>)}</div>
      <div className="field">
        <label htmlFor="reason">{t("Reason (kept in the audit history and on the WooCommerce order note)")}</label>
        <textarea ref={text} id="reason" name="reason" rows={3} required minLength={5} maxLength={1000}
          defaultValue={state.reason ?? ""} />
      </div>
      <div className="row">
        <button className="primary" type="submit" name="decision" value="approve" disabled={pending}>{t("Approve, send it")}</button>
        <button className="danger" type="submit" name="decision" value="reject" disabled={pending}>{t("Reject and cancel it")}</button>
        {pending && <span role="status" className="muted">{t("Saving…")}</span>}
      </div>
      <p className="muted small">{t("WooCommerce follows at once: an approved order goes back to “Processing”, a rejected one becomes “Cancelled”. The customer gets no e-mail about it.")}</p>
      {state.error && <p className="alert" role="alert">{state.error}</p>}
    </form>
  );
}
