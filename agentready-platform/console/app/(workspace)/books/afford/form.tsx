"use client";

import Link from "next/link";
import { useState } from "react";
import { grosz, useAction } from "@/components/action";
import { useT } from "@/components/i18n";
import { msg } from "@/lib/i18n";
import { canIAfford, type Afford } from "../actions";

const KINDS: Record<Afford["kind"], { name: string; amount: string; example: string }> = {
  monthly: { name: msg("A new monthly cost"), amount: msg("How much each month? (PLN)"), example: msg("For example an employee, a warehouse or more ads.") },
  once: { name: msg("One big purchase"), amount: msg("How much does it cost? (PLN)"), example: msg("For example a machine, a new website or a large order of stock.") },
  loan: { name: msg("A loan"), amount: msg("How much do you borrow? (PLN)"), example: msg("The bank's offer has the yearly interest and the number of months.") } };
const ANSWERS: Record<Afford["answer"], { text: string; tone: string }> = {
  yes: { text: msg("Yes. Your profit carries it, and the money in the bank stays above your limit."), tone: "gain" },
  profit_only: { text: msg("Your profit carries it. Type the money in the bank to see whether that is enough too."), tone: "" },
  tight: { text: msg("It works, but it gets tight. One weak month could be a problem."), tone: "" },
  no_profit: { text: msg("Not now. It costs more than a usual month leaves you."), tone: "loss" },
  no_cash: { text: msg("Not now. Your profit carries it, but the money in the bank would run out."), tone: "loss" },
  short_already: { text: msg("Not now. The money in the bank gets too low even without it."), tone: "loss" } };

export function AffordForm({ store, first }: { store: number; first: Afford["kind"] }) {
  const t = useT();
  const [kind, setKind] = useState(first);
  const [result, setResult] = useState<Afford | null>(null);
  const { pending, run, notice } = useAction();
  const day = (value: string) => `${t.day(value)} ${value.slice(0, 4)}`;
  const facts: [string, string][] = !result ? [] : [
    ...(result.loan ? [[t("You pay back each month"), t.money(result.loan.instalment)], [t("The loan costs you"), t.money(result.loan.cost)]] as [string, string][] : []),
    [t("A usual month now"), t.money(result.result_now)], ...(result.kind === "once" ? [] : [[t("A usual month then"), t.money(result.result_after)]] as [string, string][]),
    ...(result.more_orders ? [[t("More orders a month to earn the same"), t("{n} more, now {orders}", { n: result.more_orders, orders: result.orders_now })]] as [string, string][] : []),
    ...(result.back_in_months ? [[t("Your profit pays it back in"), t.n(result.back_in_months, "{n} month", "{n} months")]] as [string, string][] : []),
    ...(result.known ? [[t("Lowest money in the bank now"), `${t.money(result.low_now)}, ${day(result.low_now_on)}`], [t("Lowest money in the bank then"), `${t.money(result.low)}, ${day(result.low_on)}`]] as [string, string][] : [])];
  return <div className="stack">
    <section className="card stack" aria-label={t("What do you think about?")}>
      <div className="modes" role="group" aria-label={t("What do you think about?")}>{(Object.keys(KINDS) as Afford["kind"][]).map(value => <button key={value} type="button" aria-pressed={value === kind} onClick={() => { setKind(value); setResult(null); }}>{t(KINDS[value].name)}</button>)}</div>
      <p className="muted">{t(KINDS[kind].example)}</p>
      <form className="campaign-controls" onSubmit={event => {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        run(() => canIAfford(store, kind, grosz(fields.get("amount")) ?? 0, Number(fields.get("percent") ?? 0), Number(fields.get("months") ?? 12)), data => setResult(data));
      }}>
        <label className="field">{t(KINDS[kind].amount)}<input key={kind} name="amount" type="number" required min="1" max="99999999" step="0.01" /></label>
        {kind === "loan" && <><label className="field">{t("Interest a year (%)")}<input name="percent" type="number" required min="0" max="100" step="0.01" defaultValue="10" /></label>
          <label className="field">{t("For how many months?")}<input name="months" type="number" required min="1" max="360" defaultValue="24" /></label></>}
        <button className="primary" disabled={pending}>{pending ? t("Counting…") : t("Count")}</button>
      </form>{notice}</section>
    {result && <section className="card stack" aria-live="polite" aria-labelledby="answer-h"><h2 id="answer-h" className={`result ${ANSWERS[result.answer].tone}`}>{t(ANSWERS[result.answer].text)}</h2>
      <dl className="facts wide">{facts.map(([name, value]) => <div key={name}><dt>{name}</dt><dd><strong>{value}</strong></dd></div>)}</dl>
      <p className="muted small">{t("Counted for the next 12 months, with orders as in your last months. Profit is before income tax.")} {!result.known && <Link href="/books/cash">{t("Type the money in the bank")}</Link>}</p></section>}
  </div>;
}
