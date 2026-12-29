"use client";

import { grosz, pln, useAction } from "@/components/action";
import { useT } from "@/components/i18n";
import { saveSettings, type Settings } from "../actions";

/** `short` asks only for the first number. */
export function CashForm({ store, settings, short = false }: { store: number; settings: Settings; short?: boolean }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  const amount = (name: string) => ({ name, type: "number", step: "0.01", max: "99999999" });
  return <form className="campaign-controls" onSubmit={event => {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const values = Object.fromEntries((["cash", "reserve", "owner_pay"] as const).flatMap(name => fields.has(name) ? [[name, grosz(fields.get(name)) ?? 0]] : []));
    run(() => saveSettings(store, { ...values, ...(fields.has("payout_days") ? { payout_days: Number(fields.get("payout_days")) } : {}) }), () => t("Saved."));
  }}>
    <label className="field">{t("Money in the bank and in the till today (PLN)")}<input {...amount("cash")} required defaultValue={pln(settings.cash)} /></label>
    {!short && <><label className="field">{t("Always keep at least (PLN)")}<input {...amount("reserve")} min="0" defaultValue={pln(settings.reserve)} /></label>
      <label className="field">{t("You take for yourself each month (PLN)")}<input {...amount("owner_pay")} min="0" defaultValue={pln(settings.owner_pay)} /></label>
      <label className="field">{t("Days until the money of an order arrives")}<input name="payout_days" type="number" min="0" max="60" required defaultValue={settings.payout_days} /></label></>}
    <button className="primary" disabled={pending}>{t("Save")}</button>
    {notice}
  </form>;
}
