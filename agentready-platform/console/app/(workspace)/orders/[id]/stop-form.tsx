"use client";

import { useActionState } from "react";
import { useT } from "@/components/i18n";
import { stop } from "../../reviews/[id]/actions";

export function StopForm({ id }: { id: string }) {
  const t = useT();
  const [state, submit, pending] = useActionState(stop.bind(null, id), { error: null });
  return <form action={submit} className="form">
    <div className="field"><label htmlFor="stop-reason">{t("What is wrong?")}</label>
      <input type="text" id="stop-reason" name="reason" required minLength={5} maxLength={300} defaultValue={state.reason ?? ""}
        placeholder={t("For example: there is no such street in this town.")} /></div>
    <div className="row"><button className="danger" disabled={pending}>{t("Stop this order")}</button>
      {pending && <span role="status" className="muted">{t("Saving…")}</span>}</div>
    {state.error && <p className="alert" role="alert">{state.error}</p>}
  </form>;
}
