"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { useAction } from "@/components/action";
import { useT } from "@/components/i18n";
import { msg, type Translate } from "@/lib/i18n";
import { BillForm } from "../books/bills/forms";
import { askShop, keep, type Counted, type Save, type Turn } from "./actions";

const TITLES: Record<string, string> = { price: msg("Another price"), discount: msg("A discount"), orders_change: msg("More or fewer orders"), monthly_cost: msg("A new monthly cost"),
  purchase: msg("One big purchase"), loan: msg("A loan"), days: msg("These days"), break_even: msg("From which order do you earn?") };
/** The parts of a result, in the order in which they are read. m: money, d: a day, p: percent, n: a number. */
const PARTS: [string, string, "m" | "d" | "p" | "n"][] = [
  ["first_day", msg("From"), "d"], ["last_day", msg("To"), "d"], ["price_now", msg("Price now"), "m"], ["price_new", msg("New price"), "m"], ["percent", msg("Change"), "p"],
  ["profit_now", msg("Profit in 30 days now"), "m"], ["profit_new", msg("Profit in 30 days then"), "m"], ["change", msg("Difference"), "m"], ["buyers_you_can_lose_percent", msg("Buyers you can lose"), "p"],
  ["more_orders_needed_percent", msg("More sales needed for the same profit"), "p"], ["orders", msg("Orders"), "n"], ["orders_now", msg("Orders a month now"), "n"], ["orders_new", msg("Orders a month then"), "n"],
  ["sales", msg("Sales without VAT"), "m"], ["profit", msg("Profit"), "m"], ["other_costs", msg("Other costs"), "m"], ["kept", msg("Left after all costs"), "m"],
  ["instalment", msg("You pay back each month"), "m"], ["cost", msg("The loan costs you"), "m"], ["result_now", msg("A usual month now"), "m"], ["result_after", msg("A usual month then"), "m"],
  ["more_orders", msg("More orders a month to earn the same"), "n"], ["back_in_months", msg("Months until your profit pays it back"), "n"], ["low_now", msg("Lowest money in the bank now"), "m"],
  ["low", msg("Lowest money in the bank then"), "m"], ["fixed", msg("Fixed costs each month"), "m"], ["order_profit", msg("Profit of an average order"), "m"], ["needed", msg("Orders you need each month"), "n"]];

/** The calculation behind an answer, so that the owner sees where a figure comes from. */
function CountedCard({ item, t }: { item: Counted; t: Translate }) {
  const show = (value: string | number, kind: string) => kind === "m" ? t.money(Number(value)) : kind === "d" ? t.day(String(value)) : kind === "p" ? `${value}%` : String(value);
  return <section className="counted"><h3>{t(TITLES[item.kind] ?? "")}{item.result.product ? `: ${item.result.product}` : ""}</h3>
    <dl>{PARTS.flatMap(([name, label, kind]) => { const value = item.result[name]; return value === null || value === undefined ? [] : [<div key={name}><dt>{t(label)}</dt><dd>{show(value, kind)}</dd></div>]; })}</dl></section>;
}

/** Nothing is written down before the owner looks at it and presses the button. */
function SaveCard({ store, save, today, later }: { store: number; save: Save; today: string; later: string }) {
  const t = useT();
  const [kept, setKept] = useState(false);
  const { pending, run, notice } = useAction();
  const real = (day: string, otherwise: string) => /^\d{4}-\d{2}-\d{2}$/.test(day) ? day : otherwise;
  if (kept) return <p className="note" role="status">{t("Saved.")} <Link href={save.kind === "goal" || save.kind === "monthly_cost" ? "/costs" : "/books/bills"}>{t("See it")}</Link></p>;
  if (save.kind === "bill" || save.kind === "money_to_receive") return <section className="counted" style={{ maxWidth: "none" }}><h3>{t("Look at it and press Save")}</h3>
    <BillForm store={store} today={today} later={later} vatPayer done={() => setKept(true)} start={{ name: save.name, category: save.kind === "bill" ? save.category : "income",
      amount: Math.round(save.amount_without_vat * 100), vat: save.vat_percent, starts: real(save.bill_date, today), due: real(save.pay_by, later) }} /></section>;
  const amount = t.money(Math.round(save.amount_without_vat * 100));
  return <section className="counted stack"><p><strong>{save.kind === "goal" ? t("Profit goal: {amount} a month", { amount }) : t("Monthly cost: {name}, {amount} without VAT", { name: save.name, amount })}</strong></p>
    <div className="row"><button type="button" className="primary" disabled={pending} onClick={() => run(() => keep(store, save, today), () => setKept(true))}>{t("Save")}</button></div>{notice}</section>;
}

export function Chat({ store, today, later }: { store: number; today: string; later: string }) {
  const t = useT();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [asked, setAsked] = useState("");
  const field = useRef<HTMLTextAreaElement>(null);
  const { pending, run, notice } = useAction();
  const examples = [t("What should I do first this week?"), t("What if I raise all prices by 5%?"), t("Can I pay an employee 3,000 PLN a month?"), t("How much VAT do I pay next, and when?"),
    t("What happens to my profit with a 15% discount?"), t("Write down a bill: packaging supplier, 460 PLN without VAT, 23% VAT, pay by 15 January")];

  function ask(question: string) {
    if (!question.trim() || pending) return;
    setAsked(question);
    run(() => askShop(store, question, turns), data => {
      setTurns(current => [...current, { question, ...data }]);
      if (field.current) field.current.value = "";
    });
  }

  return <section className="card stack" aria-labelledby="ask-h"><h2 id="ask-h">{t("Ask anything about your shop")}</h2>
    <div className="chat" aria-live="polite">
      {turns.map((turn, index) => <div key={index} className="stack"><p className="said">{turn.question}</p>{turn.calculated.map((item, place) => <CountedCard key={place} item={item} t={t} />)}<p className="answered">{turn.answer}</p>
        {turn.save && <SaveCard store={store} save={turn.save} today={today} later={later} />}</div>)}
      {pending && <div className="stack"><p className="said">{asked}</p><p className="muted">{t("Counting on your numbers…")}</p></div>}
    </div>
    {turns.length === 0 && !pending && <div className="row">{examples.map(example => <button key={example} type="button" className="secondary example-ask" onClick={() => ask(example)}>{example}</button>)}</div>}
    <form className="stack" onSubmit={event => { event.preventDefault(); ask(field.current?.value ?? ""); }}>
      <label className="field">{t("Your question, in any language. You can also paste a bill.")}
        <textarea ref={field} name="question" rows={3} required minLength={3} maxLength={3000} /></label>
      <div className="row"><button className="primary" disabled={pending}>{pending ? t("Counting…") : t("Ask")}</button>
        {turns.length > 0 && <button type="button" className="link-button dark" onClick={() => setTurns([])}>{t("Start again")}</button>}</div>
    </form>
    {notice}
    <p className="muted small">{t("The panel does the counting, AI only explains it. An answer with a figure that is not in your data is refused. Questions are not stored.")}</p>
  </section>;
}
