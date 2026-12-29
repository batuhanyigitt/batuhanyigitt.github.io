"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Badge } from "@/components/badge";
import { Count } from "@/components/count";
import { DailyChart, type Column } from "@/components/daily-chart";
import { useT } from "@/components/i18n";
import { Slider } from "@/components/slider";
import { buyers, byDay, byProduct, byWeekday, daysBetween, discount, totals, type Numbers } from "@/lib/numbers";

const SOON = 7;

export function AnalysisBoard({ data }: { data: Numbers }) {
  const t = useT();
  const money = (value: number) => t.money(Math.round(value), data.currency);
  const [percent, setPercent] = useState(10);
  const days = daysBetween(data.from, data.to);
  const now = useMemo(() => totals(data.orders), [data.orders]);
  const products = useMemo(() => byProduct(data, days), [data, days]);
  const week = useMemo(() => byWeekday(data.orders, data.from, data.to), [data]);
  const again = buyers(data.orders), cut = discount(data.orders, percent), most = Math.max(...week, 0.01);
  const size = days > 62 ? 7 : 1, daily = useMemo(() => byDay(data.orders, data.from, data.to), [data]);
  const columns: Column[] = [];
  for (let end = daily.length; end > 0; end -= size) {
    const part = daily.slice(Math.max(0, end - size), end), first = t.day(part[0].day);
    const sum = (key: "profit" | "revenue" | "orders") => part.reduce((all, item) => all + item[key], 0);
    columns.unshift({ tick: first, label: part.length === 1 ? first : `${first} – ${t.day(part[part.length - 1].day)}`, profit: sum("profit"), revenue: sum("revenue"), orders: sum("orders") });
  }
  const { before } = data;
  const against = (value: number, old: number | undefined) => {
    if (!before || !old) return t("No earlier period to compare with.");
    const share = (value - old) / Math.abs(old);
    return Math.abs(share) < 0.005 ? t("The same as in the {days} days before", { days: data.days }) : share > 0 ? t("▲ {share} more than in the {days} days before", { share: t.percent(share), days: data.days })
      : t("▼ {share} less than in the {days} days before", { share: t.percent(-share), days: data.days });
  };
  const losing = products.filter((row) => row.profit < 0), short = products.filter((row) => row.daysLeft !== null && row.daysLeft <= SOON).sort((a, b) => (a.daysLeft ?? 0) - (b.daysLeft ?? 0));
  const names = (rows: { name: string }[]) => rows.slice(0, 3).map((row) => row.name).join(", ");
  const query = `?source=${data.source}&days=${data.days}`;
  const tasks: [string, string, string][] = [
    ...(short.length ? [[t.n(short.length, "{n} product runs out within a week: {names}. Order it now.", "{n} products run out within a week: {names}. Order them now.", { names: names(short) }), "#products-h", t("See the products")] as [string, string, string]] : []),
    ...(losing.length ? [[t.n(losing.length, "{n} product loses money: {names}. Raise the price or stop the discount.", "{n} products lose money: {names}. Raise the prices or stop the discounts.", { names: names(losing) }), "#products-h", t("See the products")] as [string, string, string]] : []),
    ...(now.losing ? [[t.n(now.losing, "{n} order lost {amount}. See why.", "{n} orders lost {amount} together. See why.", { amount: money(now.lost) }), `/calculator${query}`, t("Open order profitability")] as [string, string, string]] : []),
    ...(before && now.revenue < before.sales * 0.9 ? [[t("You sell less than before. Compare the products with your last orders."), "/profit/sales", t("See what to do")] as [string, string, string]] : []),
  ];

  return <>
    <div className="grid narrow">
      <section className="card stat"><h2>{t("Left after costs")}</h2><span className={now.profit < 0 ? "value down" : "value"}>{money(now.profit)}</span><span className="hint">{against(now.profit, before?.profit)}</span></section>
      <section className="card stat"><h2>{t("Sales without VAT")}</h2><span className="value">{money(now.revenue)}</span><span className="hint">{against(now.revenue, before?.sales)}</span></section>
      <section className="card stat"><h2>{t("Orders")}</h2><span className="value">{now.orders}</span><span className="hint">{against(now.orders, before?.orders)}</span></section>
      <section className="card stat"><h2>{t("Average order")}</h2><span className="value">{money(now.revenue / now.orders)}</span><span className="hint">{again ? t("{repeat} of {all} customers bought again", { repeat: again.repeat, all: again.all }) : t("leaves you {amount}", { amount: money(now.profit / now.orders) })}</span></section>
    </div>
    <section className="card stack" aria-labelledby="next-h"><h2 id="next-h">{t("What to do next")}</h2>
      {tasks.length ? <ul className="todo">{tasks.map(([text, href, action], index) => <li key={text} className={index ? undefined : "first"}><span>{!index && <strong className="first-label">{t("Start with this")}</strong>}{text}</span>
        <Link className={index ? undefined : "button"} href={href}>{action}{index ? " →" : ""}</Link></li>)}</ul> : <p>{t("Nothing urgent. No product loses money and nothing runs out this week.")}</p>}</section>
    <section className="card stack"><DailyChart columns={columns} title={size > 1 ? t("Profit per week") : t("Profit per day")} currency={data.currency} />
      <details><summary>{t("Show as a table")}</summary><div className="table-wrap"><table>
        <thead><tr><th>{t("When")}</th><th className="num">{t("Orders")}</th><th className="num">{t("Sales without VAT")}</th><th className="num">{t("Profit")}</th></tr></thead>
        <tbody>{columns.map((item) => <tr key={item.label}><td>{item.label}</td><td className="num">{item.orders}</td><td className="num">{money(item.revenue)}</td><td className="num">{money(item.profit)}</td></tr>)}</tbody></table></div></details></section>
    {days >= 14 && <section className="card stack" aria-labelledby="week-h"><h2 id="week-h">{t("When customers buy")}</h2>
      <ul className="split">{week.map((value, index) => <li key={index} className={value === most ? "kept" : undefined}><span>{t.weekday(index)}</span><i style={{ width: `${(value / most) * 100}%` }} /><b>{value.toFixed(1)}</b></li>)}</ul>
      <p className="muted small">{t("Average number of orders on each day of the week.")}</p></section>}
    <section aria-labelledby="products-h"><h2 id="products-h">{t("Products")}</h2><div className="table-wrap"><table className="cards">
      <thead><tr><th>{t("Product")}</th><th className="num">{t("Sold")}</th><th className="num">{t("Sales without VAT")}</th><th className="num">{t("Left")}</th><th className="num">{t("Stock lasts")}</th></tr></thead>
      <tbody>{products.slice(0, 30).map((row) => <tr key={row.name}><td>{row.name || t("Product")}</td><td className="num" data-label={t("Sold")}>{row.qty}</td><td className="num" data-label={t("Sales without VAT")}>{money(row.sales)}</td>
        <td className="num" data-label={t("Left")}>{row.profit < 0 ? <Badge tone="bad">{money(row.profit)}</Badge> : money(row.profit)}</td>
        <td className="num" data-label={t("Stock lasts")}>{row.daysLeft === null ? "—" : row.daysLeft <= SOON ? <Badge tone="warn">{t.n(row.daysLeft, "{n} day", "{n} days")}</Badge> : t.n(row.daysLeft, "{n} day", "{n} days")}</td></tr>)}</tbody></table></div></section>
    <section className="card stack" aria-labelledby="cut-h"><h2 id="cut-h">{t("What would a discount cost?")}</h2>
      <div className="sliders"><Slider label={t("Discount on every product")} unit="%" min={0} max={50} value={percent} onChange={setPercent} /></div>
      <p className={cut.after < 0 ? "result loss" : "result"} role="status"><Count value={cut.after} format={money} /> <span className="muted">{t("instead of {amount}, with the same orders", { amount: money(cut.now) })}</span></p>
      <p>{!percent ? t("Move the slider to see the result.") : cut.needed === null ? t("With this discount the orders lose money. More orders would only make it worse.") : t("You need {n}% more orders to earn the same as now.", { n: cut.needed })}</p></section>
  </>;
}
