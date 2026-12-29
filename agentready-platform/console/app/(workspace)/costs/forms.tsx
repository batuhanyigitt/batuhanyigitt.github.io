"use client";

import { grosz, pln, useAction } from "@/components/action";
import { useT } from "@/components/i18n";
import { msg } from "@/lib/i18n";
import { addExpense, deleteExpense, saveGoal, stopExpense } from "./actions";

export type Expense = { id: number; name: string; category: string; amount: number; monthly: boolean; starts: string; ends: string | null };
const CATEGORIES: Record<string, string> = { ads: msg("Ads"), software: msg("Software and subscriptions"), rent: msg("Rent and bills"),
  people: msg("Salaries"), other: msg("Other") };

export function GoalForm({ store, goal }: { store: number; goal: number | null }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  return <form className="row" onSubmit={event => {
    event.preventDefault();
    const value = grosz(new FormData(event.currentTarget).get("goal"));
    run(() => saveGoal(store, value), () => (value ? t("Saved.") : t("The goal is removed.")));
  }}>
    <label className="field">{t("Profit you want in one month (PLN, empty: no goal)")}
      <input name="goal" type="number" min="1" max="999999999" step="0.01" defaultValue={pln(goal)} /></label>
    <button className="secondary" disabled={pending}>{t("Save goal")}</button>
    {notice}
  </form>;
}

export function ExpenseForm({ store, today }: { store: number; today: string }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  return <form className="campaign-controls" onSubmit={event => {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    run(() => addExpense(store, { name: String(fields.get("name")), category: String(fields.get("category")), amount: grosz(fields.get("amount")) ?? 0, vat: Number(fields.get("vat")),
      monthly: fields.get("repeat") === "monthly", starts: String(fields.get("starts")) }), () => { form.reset(); return t("Saved."); });
  }}>
    <label className="field">{t("What do you pay for?")}<input name="name" type="text" required maxLength={120} placeholder={"Google Ads" /* i18n-ignore */} /></label>
    <label className="field">{t("Type")}<select name="category">{Object.entries(CATEGORIES).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}</select></label>
    <label className="field">{t("Amount without VAT (PLN)")}<input name="amount" type="number" required min="0.01" max="99999999" step="0.01" /></label>
    <label className="field">{t("VAT on the bill")}<select name="vat" defaultValue="0"><option value="0">{t("None, or I do not know")}</option>{[23, 8, 5].map(value => <option key={value} value={value}>{value}%</option>)}</select></label>
    <label className="field">{t("How often?")}<select name="repeat"><option value="monthly">{t("Every month")}</option><option value="once">{t("Once")}</option></select></label>
    <label className="field">{t("From (date)")}<input name="starts" type="date" required defaultValue={today} /></label>
    <button className="primary" disabled={pending}>{t("Add cost")}</button>
    {notice}
  </form>;
}

export function ExpenseList({ store, items }: { store: number; items: Expense[] }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  return <div className="stack">
    <div className="table-wrap"><table>
      <thead><tr><th>{t("Cost")}</th><th className="num">{t("Amount")}</th><th>{t("When")}</th><th>{t("Actions")}</th></tr></thead>
      <tbody>{items.map(item => <tr key={item.id}>
        <td><strong>{item.name}</strong><br /><span className="muted small">{t(CATEGORIES[item.category])}</span></td>
        <td className="num">{t.money(item.amount)}</td>
        <td>{!item.monthly ? t("Once, {date}", { date: t.day(item.starts) }) : item.ends ? t("Monthly, {from} – {to}", { from: t.day(item.starts), to: t.day(item.ends) })
          : t("Monthly, from {date}", { date: t.day(item.starts) })}</td>
        <td><div className="row">
          {item.monthly && !item.ends && <button type="button" className="link-button dark" disabled={pending}
            onClick={() => run(() => stopExpense(store, item.id), () => t("This cost ends today."))}>{t("Stop")}</button>}
          <button type="button" className="link-button dark" disabled={pending} onClick={() => {
            if (confirm(t("Delete {name}? It also disappears from earlier reports.", { name: item.name }))) run(() => deleteExpense(store, item.id), () => t("Deleted."));
          }}>{t("Delete")}</button>
        </div></td></tr>)}</tbody>
    </table></div>{notice}</div>;
}
