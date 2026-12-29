"use client";

import { useState } from "react";
import { grosz, useAction } from "@/components/action";
import { useT } from "@/components/i18n";
import { addCampaign, deleteCampaign, simulateCampaign } from "./actions";

export function CampaignForm({ store, from, until }: { store: number; from: string; until: string }) {
  const t = useT();
  const [kind, setKind] = useState("percent");
  const { pending, run, notice } = useAction();
  return <form className="campaign-controls" onSubmit={event => {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const value = Number(fields.get("value") ?? 0);
    run(() => addCampaign(store, { name: String(fields.get("name")), kind, value: kind === "fixed" ? Math.round(value * 100) : value,
      ad_spend: grosz(fields.get("ad_spend")) ?? 0, starts: String(fields.get("starts")), ends: String(fields.get("ends")) }),
    () => { form.reset(); setKind("percent"); return t("Saved."); });
  }}>
    <label className="field">{t("Campaign name")}<input name="name" type="text" required maxLength={120} placeholder={"Black Week" /* i18n-ignore */} /></label>
    <label className="field">{t("Offer")}<select value={kind} onChange={event => setKind(event.target.value)}>
      <option value="percent">{t("Percent off")}</option><option value="fixed">{t("PLN off the basket")}</option>
      <option value="free_shipping">{t("Free delivery")}</option><option value="other">{t("Something else")}</option></select></label>
    {(kind === "percent" || kind === "fixed") && <label className="field">{kind === "fixed" ? t("Coupon value (PLN)") : t("Coupon value (%)")}
      <input key={kind} name="value" type="number" required min={kind === "fixed" ? 0.01 : 1} max={kind === "fixed" ? 99999 : 100} step={kind === "fixed" ? 0.01 : 1} /></label>}
    <label className="field">{t("First day")}<input name="starts" type="date" required defaultValue={from} /></label>
    <label className="field">{t("Last day")}<input name="ends" type="date" required defaultValue={until} /></label>
    <label className="field">{t("Ads for this campaign, without VAT (PLN)")}<input name="ad_spend" type="number" min="0" max="99999999" step="0.01" placeholder="0" /></label>
    <button className="primary" disabled={pending}>{t("Save campaign")}</button>
    {notice}
  </form>;
}

export function CampaignTools({ store, id, name, simulate }: { store: number; id: number; name: string; simulate: boolean }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  return <div className="stack no-print">
    {simulate && <form className="row" onSubmit={event => {
      event.preventDefault();
      const extra = Number(new FormData(event.currentTarget).get("extra"));
      run(() => simulateCampaign(store, id, extra), data => t.n(data.orders, "{n} order created.", "{n} orders created."));
    }}>
      <label className="field">{t("More orders than usual (%)")}<input name="extra" type="number" required min="-90" max="300" step="1" defaultValue={30} /></label>
      <button className="secondary" disabled={pending}>{pending ? t("Creating…") : t("Try it with test orders")}</button>
    </form>}
    {simulate && <p className="muted small">{t("Replaces the test orders of the campaign days with orders that use this offer.")}</p>}
    {notice}
    <div className="row"><button type="button" className="link-button dark" disabled={pending} onClick={() => {
      if (confirm(t("Delete the campaign {name}? Orders stay.", { name }))) run(() => deleteCampaign(store, id), () => undefined);
    }}>{t("Delete")}</button></div>
  </div>;
}
