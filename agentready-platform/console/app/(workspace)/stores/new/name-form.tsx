"use client";

import { useActionState } from "react";
import { useT } from "@/components/i18n";
import { addStore, type StoreState } from "../actions";

export function NameStore({ kind, organizations }: { kind: "woocommerce" | "empty"; organizations: { id: number; name: string }[] }) {
  const t = useT();
  const [state, submit, pending] = useActionState<StoreState, FormData>(addStore, {});
  const real = kind === "woocommerce";
  return <form action={submit} className="card form">
    <input type="hidden" name="kind" value={real ? "woocommerce" : "test"} />
    <label className="field">{t("Shop name")}
      <input name="name" type="text" required autoFocus maxLength={200} defaultValue={state.name} placeholder={t("My coffee shop")} /></label>
    {real ? <label className="field">{t("Shop address (optional)")}
      <input name="domain" type="text" inputMode="url" autoCapitalize="none" spellCheck={false} maxLength={253} defaultValue={state.domain} placeholder="sklep.pl" />
      <span className="muted small">{t("With the address, the next page has buttons that open the right place in your WordPress.")}</span></label>
      : <label className="field">{t("Start with")}<select name="sample" defaultValue="coffee">
        <option value="coffee">{t("8 coffee products")}</option><option value="cosmetics">{t("8 cosmetics products")}</option>
        <option value="home">{t("8 home products")}</option><option value="">{t("No products, I add my own")}</option></select></label>}
    {organizations.length > 1 ? <label className="field">{t("Organization")}<select name="organization">
      {organizations.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      : <input type="hidden" name="organization" value={organizations[0].id} />}
    {state.error && <p className="alert" role="alert">{state.error}</p>}
    <div className="row"><button className="primary" disabled={pending}>{pending ? t("Adding…") : real ? t("Next: connect the shop") : t("Make the test shop")}</button></div>
  </form>;
}
