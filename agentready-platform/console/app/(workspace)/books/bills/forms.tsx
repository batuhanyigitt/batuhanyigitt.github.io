"use client";

import { useState } from "react";
import { grosz, pln, useAction } from "@/components/action";
import { useT } from "@/components/i18n";
import { BILL_KINDS } from "@/lib/tax-forms";
import { addBill, deleteBill, markBill, type NewBill } from "../actions";

export type Bill = { id: number; name: string; category: string; amount: number; vat: number; gross: number; starts: string; due: string; paid_on: string | null; incoming: boolean; late: number };

/** One form for both directions. `start` holds what the adviser read in a pasted bill. */
export function BillForm({ store, today, later, vatPayer, start, done }: { store: number; today: string; later: string; vatPayer: boolean; start?: Partial<NewBill>; done?: () => void }) {
  const t = useT();
  const [incoming, setIncoming] = useState(start?.category === "income");
  const [amount, setAmount] = useState(String(pln(start?.amount)));
  const [vat, setVat] = useState(start?.vat ?? (vatPayer ? 23 : 0));
  const { pending, run, notice } = useAction();
  const net = grosz(amount) ?? 0;
  return <div className="stack">
    <div className="modes" role="group" aria-label={t("Which way does the money go?")}>
      <button type="button" aria-pressed={!incoming} onClick={() => setIncoming(false)}>{t("I have to pay")}</button>
      <button type="button" aria-pressed={incoming} onClick={() => setIncoming(true)}>{t("Somebody has to pay me")}</button></div>
    <form className="campaign-controls" onSubmit={event => {
      event.preventDefault();
      const form = event.currentTarget, fields = new FormData(form);
      const bill = { name: String(fields.get("name")), category: incoming ? "income" : String(fields.get("category")), amount: net, vat, starts: String(fields.get("starts")),
        due: String(fields.get("due")), paid: fields.get("paid") === "on" };
      run(() => addBill(store, bill), () => { form.reset(); setAmount(""); done?.(); return t("Saved."); });
    }}>
      <label className="field">{incoming ? t("Who has to pay, and for what?") : t("Who sent the bill, and for what?")}<input name="name" type="text" required maxLength={120} defaultValue={start?.name} placeholder={t("Packaging supplier, invoice 12")} /></label>
      {!incoming && <label className="field">{t("Type")}<select name="category" defaultValue={start?.category ?? "goods"}>{Object.entries(BILL_KINDS).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}</select></label>}
      <label className="field">{t("Amount without VAT (PLN)")}<input type="number" required min="0.01" max="99999999" step="0.01" value={amount} onChange={event => setAmount(event.target.value)} /></label>
      <label className="field">{t("VAT on the bill")}<select value={vat} onChange={event => setVat(Number(event.target.value))}>{[23, 8, 5, 0].map(value => <option key={value} value={value}>{value}%</option>)}</select></label>
      <label className="field">{t("Date on the bill")}<input name="starts" type="date" required defaultValue={start?.starts ?? today} /></label>
      <label className="field">{t("Pay by")}<input name="due" type="date" required defaultValue={start?.due ?? later} /></label>
      <label className="choice"><input name="paid" type="checkbox" /> {incoming ? t("The money is already here") : t("Already paid")}</label>
      <button className="primary" disabled={pending}>{t("Save")}</button>
    </form>
    {net > 0 && <p className="muted">{t("With VAT: {amount}.", { amount: t.money(net + Math.round((net * vat) / 100)) })}</p>}
    {notice}</div>;
}

export function BillActions({ store, bill }: { store: number; bill: Bill }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  const paid = !!bill.paid_on;
  return <div className="row">
    <button type="button" className={paid ? "link-button dark" : "secondary"} disabled={pending} onClick={() => run(() => markBill(store, bill.id, !paid), () => undefined)}>
      {paid ? t("Not paid yet") : bill.incoming ? t("It arrived") : t("Paid")}</button>
    <button type="button" className="link-button dark" disabled={pending} onClick={() => { if (confirm(t("Delete {name}? It also disappears from earlier reports.", { name: bill.name }))) run(() => deleteBill(store, bill.id), () => undefined); }}>{t("Delete")}</button>
    {notice}</div>;
}
