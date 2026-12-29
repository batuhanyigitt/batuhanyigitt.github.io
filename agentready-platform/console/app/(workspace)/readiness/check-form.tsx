"use client";

import { useActionState } from "react";
import { useT } from "@/components/i18n";
import { checkShop, type FormState } from "./actions";

const EMPTY: FormState = { error: null, message: null };

/** The address and the permission together, then the check starts at once. */
export function CheckForm({ domain, name }: { domain: string | null; name: string }) {
  const t = useT();
  const [state, submit, pending] = useActionState(checkShop, EMPTY);
  return <form action={submit} className="form">
    <div className="field"><label htmlFor="domain">{t("Address of your shop")}</label>
      <input id="domain" name="domain" type="text" inputMode="url" autoCapitalize="none" placeholder="myshop.com" defaultValue={state.domain ?? domain ?? ""} required maxLength={253} /></div>
    <div className="field"><label htmlFor="authorized_by">{t("Who allows this check?")}</label>
      <input id="authorized_by" name="authorized_by" type="text" defaultValue={state.authorizedBy ?? name} required minLength={2} maxLength={200} /></div>
    <label className="choice"><input type="checkbox" name="confirmed" required /><span>{t("This is my shop, or its owner allowed me in writing to check it.")}</span></label>
    <div className="row"><button className="primary" disabled={pending}>{pending ? t("Checking…") : t("Check my shop")}</button></div>
    {state.error && <p className="alert" role="alert">{state.error}</p>}
  </form>;
}

export function AgainButton() {
  const t = useT();
  const [state, submit, pending] = useActionState(checkShop, EMPTY);
  return <form action={submit} className="row"><button className="primary" disabled={pending}>{pending ? t("Checking…") : t("Check again")}</button>
    {state.error && <span className="alert" role="alert">{state.error}</span>}{state.message && <span className="muted" role="status">{state.message}</span>}</form>;
}
