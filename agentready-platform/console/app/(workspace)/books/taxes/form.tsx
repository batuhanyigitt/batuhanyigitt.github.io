"use client";

import { useState } from "react";
import { grosz, pln, useAction } from "@/components/action";
import { useT } from "@/components/i18n";
import { FORMS } from "@/lib/tax-forms";
import { saveSettings, type Settings } from "../actions";

const LUMP = [20, 30, 55, 85, 100, 120, 125, 140, 150, 170];

export function TaxForm({ store, settings }: { store: number; settings: Settings }) {
  const t = useT();
  const [payer, setPayer] = useState(settings.vat_payer);
  const [form, setForm] = useState<string>(settings.tax_form ?? "none");
  const { pending, run, notice } = useAction();
  return <form className="campaign-controls" onSubmit={event => {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    run(() => saveSettings(store, { vat_payer: payer, tax_form: form, ...(payer ? { vat_every: fields.get("vat_every"), goods_vat: Number(fields.get("goods_vat")) } : {}),
      ...(form === "lump" ? { lump_permille: Number(fields.get("lump")) } : {}), ...(form !== "none" && form !== "company" ? { zus: grosz(fields.get("zus")) ?? 0 } : {}) }), () => t("Saved."));
  }}>
    <label className="field">{t("Do you pay VAT?")}<select value={payer ? "yes" : "no"} onChange={event => setPayer(event.target.value === "yes")}><option value="yes">{t("Yes")}</option><option value="no">{t("No, I am exempt")}</option></select></label>
    {payer && <><label className="field">{t("How often?")}<select name="vat_every" defaultValue={settings.vat_every}><option value="month">{t("Every month")}</option><option value="quarter">{t("Every quarter")}</option></select></label>
      <label className="field">{t("VAT on the goods you buy")}<select name="goods_vat" defaultValue={settings.goods_vat}>{[23, 8, 5, 0].map(value => <option key={value} value={value}>{value}%</option>)}</select></label></>}
    <label className="field">{t("Form of income tax")}<select value={form} onChange={event => setForm(event.target.value)}><option value="none">{t("I do not know yet")}</option>{Object.entries(FORMS).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}</select></label>
    {form === "lump" && <label className="field">{t("Your lump-sum rate (3% for a shop)")}<select name="lump" defaultValue={settings.lump_permille}>{LUMP.map(value => <option key={value} value={value}>{t.percent(value / 1000)}</option>)}</select></label>}
    {form !== "none" && form !== "company" && <label className="field">{t("ZUS each month, without health insurance (PLN)")}<input name="zus" type="number" min="0" max="99999" step="0.01" defaultValue={pln(settings.zus)} /></label>}
    <button className="primary" disabled={pending}>{t("Save")}</button>
    {notice}
  </form>;
}
