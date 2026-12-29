"use client";

import { useRouter } from "next/navigation";
import { useDeferredValue, useEffect, useMemo, useRef, useState } from "react";
import { Count } from "@/components/count";
import { useT } from "@/components/i18n";
import { Slider } from "@/components/slider";
import { msg } from "@/lib/i18n";
import { breakEven, HORIZONS, monthly, perOrder, simulate, SITUATIONS, START, type Horizon, type Outcome, type Plan, type Result } from "@/lib/simulation";
import { useAction } from "@/components/action";
import { addCosts, saveNumbers } from "./actions";
import { CashChart } from "./cash-chart";

const TEXTS: Record<string, [string, string]> = {
  same: [msg("Everything stays the same"), msg("The usual ups and downs, and nothing special.")],
  season: [msg("A strong season"), msg("35% more orders for three months.")],
  raise: [msg("You raise your prices"), msg("7% dearer, and 7% fewer orders.")],
  viral: [msg("A product goes viral"), msg("Twice as many orders for a month, and more later.")],
  ads: [msg("Dearer ads"), msg("The same orders cost 50% more in ads.")],
  courier: [msg("Dearer delivery"), msg("The delivery company takes 35% more.")],
  returns: [msg("Many returns"), msg("Two and a half times as many orders come back.")],
  soldout: [msg("Your best seller is sold out"), msg("40% fewer orders for two months.")],
  supplier: [msg("The supplier raises prices"), msg("Goods cost 12% more from the second month.")],
  war: [msg("A price war"), msg("You sell 12% cheaper and get 8% more orders.")],
  weak: [msg("Weak demand"), msg("25% fewer orders all year.")],
  crisis: [msg("A crisis"), msg("45% fewer orders for five months, then a slow return.")],
};

function Odds({ end }: { end: Outcome }) {
  return <span className="odds-bar" aria-hidden="true"><i className="gain" style={{ flexGrow: end.gain }} /><i className="loss" style={{ flexGrow: end.loss }} /><i className="broke" style={{ flexGrow: end.broke }} /></span>;
}

export function SimulationBoard({ store, currency, real, values, saved, curve, days, orders, fullMonths, year, month }: { store: number; currency: string; real: boolean;
  values: Omit<Plan, "cash" | "season"> | null; saved: { cash?: number; estimate?: Partial<Plan> }; curve: number[] | null; days: number; orders: number; fullMonths: number; year: number; month: number }) {
  const t = useT();
  const router = useRouter();
  const [plan, setPlan] = useState<Plan>(() => {
    if (!values) return { ...START, ...saved.estimate };
    // Without an answer we take two months of costs, and ask for the real number.
    return { ...values, season: curve ? 100 : 50, cash: saved.cash ?? (2 * monthly({ ...START, ...values }) || START.cash) };
  });
  const [horizon, setHorizon] = useState<Horizon>(6);
  const [chosen, choose] = useState("same");
  const [play, setPlay] = useState(0);
  const [touched, touch] = useState(false);
  const { pending, run, notice } = useAction();
  const chart = useRef<HTMLElement>(null);
  const money = (value: number) => t.round(value, currency), signed = (value: number) => (value > 0 ? "+" : "") + money(value);
  const calm = useDeferredValue(plan); // a slider moves at once, the 144,000 months follow
  const results = useMemo(() => SITUATIONS.map((situation) => simulate(calm, situation, month % 12, curve)), [calm, curve, month]);
  const result = results.find((item) => item.id === chosen) as Result;
  const now = result.ends[horizon], need = breakEven(calm);
  const good = results.filter((item) => item.ends[horizon].gain >= 0.5).length;
  const worst = [...results].sort((a, b) => b.ends[horizon].broke - a.ends[horizon].broke || a.ends[horizon].middle - b.ends[horizon].middle)[0];
  const set = (key: keyof Plan) => (value: number) => { setPlan({ ...plan, [key]: value }); touch(true); };

  useEffect(() => {
    if (!touched) return;
    const timer = setTimeout(() => void saveNumbers(store, plan.cash, real ? ({ ...START, ...saved.estimate } as Plan) : plan).catch(() => undefined), 1000);
    return () => clearTimeout(timer);
  }, [plan, real, saved.estimate, store, touched]);

  const amount = (key: keyof Plan, label: string, max: number, step = 1, hint?: string) => <Slider key={key} label={label} unit={currency} scale={100} step={step} min={0} max={max} value={plan[key]} onChange={set(key)} hint={hint} />;
  const percent = (key: keyof Plan, label: string, min: number, max: number, step = 1, hint?: string) => <Slider key={key} label={label} unit="%" step={step} min={min} max={max} value={plan[key]} onChange={set(key)} hint={hint} />;
  const cash = <Slider label={t("Money you have today")} unit={currency} scale={100} step={100} min={0} max={Math.max(50000, (monthly(plan) / 100) * 6)} value={plan.cash} onChange={set("cash")}
    hint={real && saved.cash === undefined && !touched ? t("We do not know this. Type the money on the account of your shop.") : t("When it is gone, the shop cannot pay its bills.")} />;

  return <>
    {real ? <section className="card stack" aria-labelledby="known-h">
      <div className="row between"><h2 id="known-h">{t("An average month of your shop")}</h2>
        <button type="button" className="secondary" onClick={async () => { await saveNumbers(store, plan.cash, plan); router.push("/simulation?mode=estimate"); router.refresh(); }}>{t("Change these numbers")}</button></div>
      <p className="muted">{t("Counted from {n} orders of the last {days} days and from the monthly costs that you entered.", { n: orders, days })} {fullMonths < 3 && t("With fewer than three full months the growth and the ups and downs are only a guess.")}</p>
      <dl className="facts">
        {([[t("Orders a month"), String(Math.round(plan.orders))], [t("Average order without VAT"), t.money(plan.basket, currency)], [t("Purchase of goods"), `${plan.goods}%`], [t("Returned"), `${plan.returns}%`],
          [t("Delivery paid by shoppers"), t.money(plan.shipping, currency)], [t("Delivery company"), t.money(plan.delivery, currency)], [t("Packaging"), t.money(plan.packaging, currency)], [t("Payment fee"), `${plan.payment}%`],
          [t("Ads a month"), money(plan.ads)], [t("Rent, software and other"), money(plan.fixed)], [t("Wages"), money(plan.wages)], [t("Growth a month"), `${plan.growth}%`], [t("Usual ups and downs"), `±${plan.swings}%`],
          [t("Seasons"), curve ? t("from your last 12 months") : t("of a usual shop, at half strength")]] as [string, string][]).map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}
      </dl>
      {!values?.ads && !values?.fixed && !values?.wages && <div className="stack">
        <p className="note">{t("Your costs of a month are missing: ads, rent, wages. Without them the result looks better than it is. Type them here.")}</p>
        <div className="sliders">{amount("ads", t("Ads"), 20000, 50)}{amount("fixed", t("Rent, software and other"), 20000, 50)}{amount("wages", t("Wages"), 50000, 100)}</div>
        {currency === "PLN" && monthly(plan) > 0 && <div className="row"><button type="button" className="secondary" disabled={pending} onClick={() => run(() => addCosts(store, plan.ads, plan.fixed, plan.wages), () => router.refresh())}>{t("Save as my costs of every month")}</button>
          <span className="muted small">{t("They then count on all pages. You can change them under “Costs and goal”.")}</span></div>}{notice}</div>}
      <div className="sliders">{cash}</div>
    </section> : <section className="card stack" aria-labelledby="mine-h">
      <div className="row between"><h2 id="mine-h">{t("Your numbers")}</h2><button type="button" className="link-button" onClick={() => { setPlan(START); touch(true); }}>{t("Start again with an example")}</button></div>
      <p className="muted">{t("Drag or type. All amounts are without VAT. The result below changes at once, and your numbers are kept for the next visit.")}</p>
      <h3>{t("Sales")}</h3>
      <div className="sliders"><Slider label={t("Orders a month")} unit="" min={0} max={2000} value={plan.orders} onChange={set("orders")} />{amount("basket", t("Average order"), 1000)}
        {percent("growth", t("Growth a month"), -10, 15, 0.5, t("3% a month is 43% a year"))}{percent("swings", t("Usual ups and downs"), 0, 60, 1, t("How much one month differs from the next"))}{percent("season", t("Strength of the seasons"), 0, 100, 5, t("100% means: December sells 40% more than an average month"))}</div>
      <h3>{t("Costs of one order")}</h3>
      <div className="sliders">{percent("goods", t("Purchase of goods"), 0, 100, 1, t("Of 100 that you sell, how much do the goods cost you?"))}{amount("delivery", t("Delivery company"), 60, 0.5)}{amount("shipping", t("Delivery paid by the customer"), 60, 0.5)}
        {amount("packaging", t("Packaging"), 20, 0.1)}{percent("payment", t("Payment fee"), 0, 10, 0.1)}{percent("returns", t("Orders that come back"), 0, 50)}</div>
      <h3>{t("Costs of a month")}</h3>
      <div className="sliders">{amount("ads", t("Ads"), 20000, 50)}{amount("fixed", t("Rent, software and other"), 20000, 50)}{amount("wages", t("Wages"), 50000, 100)}{cash}</div>
      <div className="live" aria-hidden="true"><span>{t("After {n} months, when everything stays the same", { n: horizon })}</span><strong className={results[0].ends[horizon].middle < 0 ? "down" : undefined}><Count value={results[0].ends[horizon].middle} format={signed} /></strong>
        <Odds end={results[0].ends[horizon]} /></div>
    </section>}

    <section className="card stack" aria-labelledby="result-h" ref={chart}>
      <div className="row between"><h2 id="result-h">{t(TEXTS[chosen][0])}</h2>
        <div className="filters" role="group" aria-label={t("How far ahead")}>{HORIZONS.map((value) => <button key={value} type="button" aria-pressed={value === horizon} onClick={() => setHorizon(value)}>{t.n(value, "{n} month", "{n} months")}</button>)}</div></div>
      <p className="muted">{t(TEXTS[chosen][1])}</p>
      <div className="outcomes" role="status">
        <div className="gain"><strong><Count value={now.gain * 100} format={(value) => `${Math.round(value)}%`} /></strong><span>{t("You earn money")}</span><i style={{ width: `${now.gain * 100}%` }} /></div>
        <div className="loss"><strong><Count value={now.loss * 100} format={(value) => `${Math.round(value)}%`} /></strong><span>{t("A loss, but your money is enough")}</span><i style={{ width: `${now.loss * 100}%` }} /></div>
        <div className="broke"><strong><Count value={now.broke * 100} format={(value) => `${Math.round(value)}%`} /></strong><span>{t("The money runs out")}</span><i style={{ width: `${now.broke * 100}%` }} /></div>
      </div>
      <p className={now.middle < 0 ? "result loss" : "result"}><Count value={now.middle} format={signed} /></p>
      <p className="muted outcome-text">{t("is the usual result after {n} months. In 8 of 10 runs it is between {low} and {high}.", { n: horizon, low: signed(now.low), high: signed(now.high) })}</p>
      <CashChart key={`${chosen}-${play}`} result={result} horizon={horizon} currency={currency} label={(step) => (step ? t.month(`${year + Math.floor((month + step - 1) / 12)}-${String(((month + step - 1) % 12) + 1).padStart(2, "0")}-01`, true) : t("Today"))} />
      <div className="row"><button type="button" className="secondary" onClick={() => setPlay(play + 1)}>▶ {t("Play again")}</button>
        <span className="muted small">{t("The line is the usual course. The pale area holds 8 of 10 runs. Thin lines are single runs.")}</span></div>
    </section>

    <section className="card stack" aria-labelledby="all-h"><h2 id="all-h">{t("All 12 situations after {n} months", { n: horizon })}</h2>
      <p>{t("In {good} of 12 situations you most likely earn money.", { good })} {worst.ends[horizon].broke >= 0.01 ? t("The most dangerous one is “{name}”: the money runs out in {share} of the runs.", { name: t(TEXTS[worst.id][0]), share: t.percent(Math.round(worst.ends[horizon].broke * 100) / 100) })
        : t("The weakest one is “{name}”.", { name: t(TEXTS[worst.id][0]) })}</p>
      <ul className="situations">{results.map((item) => { const end = item.ends[horizon]; const whole = [Math.round(end.gain * 100), Math.round(end.broke * 100)]; const [gain, broke] = whole, loss = 100 - gain - broke;
        return <li key={item.id}><button type="button" aria-pressed={item.id === chosen} onClick={() => { choose(item.id); chart.current?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "nearest" }); }}>
          <span className="name"><strong>{t(TEXTS[item.id][0])}</strong><small className="muted">{t(TEXTS[item.id][1])}</small></span>
          <span className="odds"><Odds end={end} />
            <small>{t("profit {gain}% · loss {loss}% · out of money {broke}%", { gain, loss: Math.max(0, loss), broke })}</small></span>
          <span className={end.middle < 0 ? "num down" : "num"}>{signed(end.middle)}</span></button></li>; })}</ul>
      <p className="legend small"><span className="gain">{t("You earn money")}</span><span className="loss">{t("A loss, but your money is enough")}</span><span className="broke">{t("The money runs out")}</span></p>
    </section>

    <section className="card stack" aria-labelledby="even-h"><h2 id="even-h">{t("How many orders do you need?")}</h2>
      {need === null ? <p className="result loss">{t("An average order leaves nothing, so no number of orders pays the monthly costs. Raise the price or lower the costs of an order first.")}</p>
        : <><p className="result"><Count value={need} format={(value) => String(Math.round(value))} /> <span className="muted">{t("orders a month pay all your costs. You have about {n}.", { n: Math.round(calm.orders) })}</span></p>
          <p className="muted">{t("One order leaves {one}. Ads, rent and wages take {costs} a month.", { one: t.money(Math.round(perOrder(calm)), currency), costs: money(monthly(calm)) })}</p></>}
    </section>

    <details className="card more"><summary>{t("How is this calculated?")}</summary><ul className="steps">
      <li>{t("Every situation runs 1,000 times. In each run the months get their own good or bad luck, as strong as your usual ups and downs.")}</li>
      <li>{t("A month brings its orders, minus goods, delivery, packaging, fees and returns, minus ads, rent and wages.")}</li>
      <li>{t("“The money runs out” means that your money falls below zero in at least one month. Such a run is not counted as a profit or a loss.")}</li>
      <li>{t("Returned goods can be sold again. Delivery, packaging and fees of a returned order are lost.")}</li>
      <li>{t("Taxes, loans and money for more stock are not included. It is an estimate for planning, not a promise and not financial advice.")}</li></ul></details>
  </>;
}
