"use client";

import { useMemo, useState } from "react";
import { Badge } from "@/components/badge";
import { Count } from "@/components/count";
import { useT } from "@/components/i18n";
import { More } from "@/components/more";
import { Slider } from "@/components/slider";
import { delivery, totals, type Numbers, type Rule } from "@/lib/numbers";

/** Round limits that split the baskets of this shop, whatever its currency and its prices. */
function limits(baskets: number[]): number[] {
  const sorted = [...baskets].sort((a, b) => a - b);
  const found = [0.25, 0.4, 0.55, 0.7, 0.8, 0.9, 0.96].map((part) => sorted[Math.floor(part * (sorted.length - 1))] / 100).filter((value) => value >= 1).map((value) => {
    const step = 10 ** Math.floor(Math.log10(value)) / 2;
    return Math.max(step, Math.round(value / step) * step);
  });
  // 80, 90 and 100 say the same thing: each limit is at least a quarter above the one before.
  return found.reduce((kept, value) => (!kept.length || value >= kept[kept.length - 1] * 1.25 ? [...kept, value] : kept), [] as number[]).map((value) => value * 100);
}

export function ShippingBoard({ data }: { data: Numbers }) {
  const t = useT();
  const money = (value: number) => t.money(Math.round(value), data.currency), round = (value: number) => t.round(value, data.currency);
  const [vat, setVat] = useState(23), [more, setMore] = useState(20), [near, setNear] = useState(30);
  const gross = 1 + vat / 100;
  const now = useMemo(() => totals(data.orders), [data.orders]);
  const options = useMemo(() => limits(data.orders.map((order) => order.sales * gross)), [data.orders, gross]);
  const [fee, setFee] = useState(() => { const paid = data.orders.filter((order) => order.shipping > 0); return paid.length ? Math.round((paid.reduce((sum, order) => sum + order.shipping, 0) / paid.length) * 1.23 / 10) * 10 : 1500; });
  const [from, setFrom] = useState<number | null>(() => options[Math.floor(options.length / 2)] ?? 20000);
  const count = (rule: Rule) => delivery(data.orders, rule, { vat, more, near });
  const mine = count({ from, fee });
  const rows = [{ from: null, name: t("No free delivery") }, ...options.map((value) => ({ from: value, name: t("Free from {amount}", { amount: round(value) }) })), { from: 0, name: t("Always free") }]
    .map((row) => ({ ...row, ...count({ from: row.from, fee }) }));
  const best = Math.max(...rows.map((row) => row.profit)), widest = Math.max(1, ...rows.map((row) => Math.abs(row.profit)));

  return <>
    <section className="card stack" aria-labelledby="rule-h"><h2 id="rule-h">{t("Your delivery rule")}</h2>
      <div className="sliders">
        <Slider label={t("Free delivery from")} unit={data.currency} scale={100} step={5} min={0} max={Math.max(100, ...options.map((value) => (value / 100) * 1.5))} value={from ?? 0} onChange={setFrom} hint={t("Basket with VAT. 0 means always free.")} />
        <Slider label={t("Delivery price below this amount")} unit={data.currency} scale={100} step={0.5} min={0} max={40} value={fee} onChange={setFee} hint={t("What the customer pays, with VAT")} />
      </div>
      <div className="row"><button type="button" className="secondary" aria-pressed={from === null} onClick={() => setFrom(from === null ? options[0] ?? 20000 : null)}>{t("No free delivery at all")}</button></div>
      <p className={mine.change < 0 ? "result loss" : "result gain"} role="status">{mine.change >= 0 ? t("You would earn {amount} more than now on the same orders.", { amount: money(mine.change) }) : t("You would earn {amount} less than now on the same orders.", { amount: money(-mine.change) })}</p>
      <div className="grid narrow">
        <div className="stat"><span className="hint">{t("Left after costs")}</span><span className="value"><Count value={mine.profit} format={money} /></span><span className="hint">{t("Now it is {amount}", { amount: money(now.profit) })}</span></div>
        <div className="stat"><span className="hint">{t("Orders with free delivery")}</span><span className="value"><Count value={mine.free} format={(value) => String(Math.round(value))} /></span><span className="hint">{t("of {n} orders", { n: now.orders })}</span></div>
        <div className="stat"><span className="hint">{t("Customers who add a product")}</span><span className="value"><Count value={mine.tempted} format={(value) => String(Math.round(value))} /></span><span className="hint">{mine.tempted ? t("an estimate, worth {amount}", { amount: money(mine.extra) }) : t("nobody is near this limit")}</span></div>
      </div>
      <More summary={t("More choices")}><div className="sliders">
        <Slider label={t("Customers near the limit who add a product")} unit="%" min={0} max={60} value={more} onChange={setMore} hint={t("Nobody knows this before a test. 10 to 30% is a careful guess.")} />
        <Slider label={t("“Near the limit” means at most this much below it")} unit="%" min={5} max={50} value={near} onChange={setNear} />
        <Slider label={t("VAT on your products")} unit="%" min={0} max={27} value={vat} onChange={setVat} />
      </div></More>
    </section>

    <section className="card stack" aria-labelledby="compare-h"><h2 id="compare-h">{t("Compare the limits")}</h2>
      <p className="muted">{t("What is left from the same {n} orders with each rule, when the delivery costs the customer {fee}. Press one to try it.", { n: now.orders, fee: money(fee) })}</p>
      <ul className="bars">{rows.map((row) => <li key={String(row.from)}><button type="button" aria-pressed={row.from === from} onClick={() => setFrom(row.from)}>
        <span className="name">{row.name} {row.profit === best && <Badge tone="good">{t("Best")}</Badge>}</span>
        <span className="track"><i className={row.profit < 0 ? "loss" : undefined} style={{ width: `${(Math.abs(row.profit) / widest) * 100}%` }} /></span>
        <span className="num"><strong>{money(row.profit)}</strong><small className="muted">{row.change >= 0 ? "+" : "−"}{money(Math.abs(row.change))}</small></span></button></li>)}</ul>
      <p className="muted small">{t("The calculation takes your past orders as they were. A dearer delivery may also scare some customers away, so change the limit in small steps.")}</p>
    </section>
  </>;
}
