"use client";

import { Fragment, useMemo, useState } from "react";
import { Badge } from "@/components/badge";
import { Count } from "@/components/count";
import { useT } from "@/components/i18n";
import { Slider } from "@/components/slider";
import { msg } from "@/lib/i18n";
import { changed, lossReason, revenue, totals, type Change, type Numbers, type Order, type Reason } from "@/lib/numbers";

const REASONS: Record<Reason, string> = {
  price: msg("The goods cost almost as much as the customer paid."), delivery: msg("You paid more for the delivery than the customer did."),
  refund: msg("The money went back to the customer."), costs: msg("Delivery, packaging and fees together were more than you earned on the goods."),
};
const FIXES: Record<Reason, string> = {
  price: msg("Raise the price or buy cheaper."), delivery: msg("Raise the delivery price or the limit for free delivery."),
  refund: msg("Look at what was returned and why."), costs: msg("Sell two pieces together, or set a smallest order."),
};

export function OrderBoard({ data }: { data: Numbers }) {
  const t = useT();
  const money = (value: number) => t.money(Math.round(value), data.currency);
  const [change, setChange] = useState<Change>({});
  const [show, setShow] = useState<"new" | "loss" | "best">("new");
  const [open, setOpen] = useState<string | null>(null);
  const [limit, setLimit] = useState(20);
  const orders = useMemo(() => data.orders.map((order) => changed(order, change)), [data.orders, change]);
  const before = useMemo(() => totals(data.orders), [data.orders]);
  const now = totals(orders), touched = Object.values(change).some((value) => value !== undefined);
  const each = (value: number) => value / Math.max(1, now.orders);
  const rows = show === "new" ? orders : show === "loss" ? orders.filter((order) => order.profit < 0).sort((a, b) => a.profit - b.profit) : [...orders].sort((a, b) => b.profit - a.profit);
  const why = orders.filter((order) => order.profit < 0).reduce((all, order) => { const reason = lossReason(order); return { ...all, [reason]: (all[reason] ?? 0) + 1 }; }, {} as Partial<Record<Reason, number>>);
  const set = (key: keyof Change) => (value: number) => setChange({ ...change, [key]: value });
  const top = Math.max(50, Math.ceil(before.carrier / before.orders / 50) / 2 * 4);
  const parts: [string, number][] = [[t("Purchase of goods"), now.goods], [t("Delivery company"), now.carrier], [t("Packaging"), now.packaging], [t("Payment fees"), now.payment]];
  const paid = Math.max(1, now.revenue);

  return <>
    <div className="grid narrow">
      <section className="card stat"><h2>{t("Left after costs")}</h2><span className={now.profit < 0 ? "value down" : "value"}><Count value={now.profit} format={money} /></span>
        <span className="hint">{touched ? t("Now it is {amount}", { amount: money(before.profit) }) : t.n(now.orders, "{n} order", "{n} orders")}</span></section>
      <section className="card stat"><h2>{t("One order leaves")}</h2><span className={now.profit < 0 ? "value down" : "value"}><Count value={each(now.profit)} format={money} /></span>
        <span className="hint">{t("from {amount} that the customer pays, without VAT", { amount: money(each(now.revenue)) })}</span></section>
      <section className="card stat"><h2>{t("Orders at a loss")}</h2><span className="value"><Count value={now.losing} format={(value) => String(Math.round(value))} /></span>
        <span className="hint">{now.losing ? t("Together they lost {amount}.", { amount: money(now.lost) }) : t("Every order earned something.")}</span></section>
    </div>

    <section className="card stack" aria-labelledby="split-h"><h2 id="split-h">{t("Where 100 {currency} of sales go", { currency: data.currency })}</h2>
      <ul className="split">{parts.map(([name, value]) => <li key={name}><span>{name}</span><i style={{ width: `${Math.min(100, (value / paid) * 100)}%` }} /><b>{((value / paid) * 100).toFixed(1)}</b></li>)}
        <li className={now.profit < 0 ? "loss" : "kept"}><span>{t("Left for you")}</span><i style={{ width: `${Math.min(100, (Math.abs(now.profit) / paid) * 100)}%` }} /><b>{((now.profit / paid) * 100).toFixed(1)}</b></li></ul>
    </section>

    <section className="card stack" aria-labelledby="try-h">
      <div className="row between"><h2 id="try-h">{t("Try other costs and prices")}</h2>{touched && <button type="button" className="link-button" onClick={() => setChange({})}>{t("Back to the real numbers")}</button>}</div>
      <div className="sliders">
        <Slider label={t("Your prices")} unit="%" min={-30} max={30} value={change.prices ?? 0} onChange={set("prices")} hint={t("+10 means 10% dearer")} />
        <Slider label={t("What you pay for goods")} unit="%" min={-30} max={30} value={change.goods ?? 0} onChange={set("goods")} hint={t("-5 means 5% cheaper")} />
        <Slider label={t("Delivery cost of an order")} unit={data.currency} scale={100} step={0.5} min={0} max={top} value={change.carrier ?? before.carrier / before.orders} onChange={set("carrier")} />
        <Slider label={t("Packaging of an order")} unit={data.currency} scale={100} step={0.1} min={0} max={15} value={change.packaging ?? before.packaging / before.orders} onChange={set("packaging")} />
        <Slider label={t("Payment fee")} unit="%" step={0.1} min={0} max={10} value={change.payment ?? (before.payment * 100) / Math.max(1, before.sales + before.shipping)} onChange={set("payment")} />
      </div>
      {touched && <p className="result" role="status">{now.profit >= before.profit ? t("{amount} more for the same orders.", { amount: money(now.profit - before.profit) }) : t("{amount} less for the same orders.", { amount: money(before.profit - now.profit) })}</p>}
      <p className="muted small">{t("Nothing changes in your shop. The number of orders stays the same here, although a dearer product may sell less.")}</p>
    </section>

    {now.losing > 0 && <section className="card stack" aria-labelledby="why-h"><h2 id="why-h">{t("Why orders lose money")}</h2>
      <ul className="todo">{(Object.entries(why) as [Reason, number][]).sort((a, b) => b[1] - a[1]).map(([reason, count]) =>
        <li key={reason}><span><strong>{t.n(count, "{n} order", "{n} orders")}</strong> · {t(REASONS[reason])}</span><span className="muted">{t(FIXES[reason])}</span></li>)}</ul></section>}

    <section className="stack tight" aria-labelledby="orders-h"><h2 id="orders-h">{t("Your orders")}</h2>
      <div className="filters">{([["new", t("Newest")], ["loss", `${t("With a loss")} (${now.losing})`], ["best", t("Best")]] as const).map(([key, name]) =>
        <button key={key} type="button" aria-pressed={show === key} onClick={() => { setShow(key); setLimit(20); setOpen(null); }}>{name}</button>)}</div>
      <div className="table-wrap"><table className="cards">
        <thead><tr><th>{t("Order")}</th><th>{t("Date")}</th><th className="num">{t("Sales without VAT")}</th><th className="num">{t("Expenses")}</th><th className="num">{t("Left")}</th></tr></thead>
        <tbody>{rows.slice(0, limit).map((order) => <Fragment key={order.id}>
          <tr><td><button type="button" className="link-button" aria-expanded={open === order.id} onClick={() => setOpen(open === order.id ? null : order.id)}>{order.id} {open === order.id ? "▴" : "▾"}</button></td>
            <td data-label={t("Date")}>{t.day(order.day)}</td><td className="num" data-label={t("Sales without VAT")}>{money(revenue(order))}</td>
            <td className="num" data-label={t("Expenses")}>{money(revenue(order) - order.profit)}</td>
            <td className="num" data-label={t("Left")}>{order.profit < 0 ? <Badge tone="bad">{money(order.profit)}</Badge> : money(order.profit)}</td></tr>
          {open === order.id && <tr className="opened"><td colSpan={5}><Detail order={order} data={data} /></td></tr>}</Fragment>)}
          {!rows.length && <tr><td colSpan={5} className="muted">{t("No order lost money.")}</td></tr>}</tbody></table></div>
      {rows.length > limit && <div><button type="button" className="secondary" onClick={() => setLimit(limit + 50)}>{t("Show more orders")}</button></div>}
    </section>
  </>;
}

function Detail({ order, data }: { order: Order; data: Numbers }) {
  const t = useT();
  const money = (value: number) => t.money(value, data.currency);
  const steps: [string, number][] = [[t("Products sold"), order.sales], [t("Delivery paid by shoppers"), order.shipping], [t("Money returned"), -order.refunds], [t("Purchase of goods"), -order.goods],
    [t("Delivery company"), -order.carrier], [t("Packaging"), -order.packaging], [t("Payment fees"), -order.payment]];
  return <div className="stack detail">
    {order.profit < 0 && <p><strong>{t(REASONS[lossReason(order)])}</strong> {t(FIXES[lossReason(order)])}</p>}
    <p>{order.lines.map(([product, qty]) => `${qty} × ${data.products[product].name || t("Product")}`).join(", ")}</p>
    <dl className="sum">{steps.filter(([, value]) => value).map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{money(value)}</dd></div>)}
      <div className="last"><dt>{t("Left")}</dt><dd>{money(order.profit)}</dd></div></dl></div>;
}
