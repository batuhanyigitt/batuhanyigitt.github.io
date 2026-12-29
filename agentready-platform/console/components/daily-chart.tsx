"use client";

import { useState } from "react";
import { useT } from "@/components/i18n";

/** A column with `low` and `high` is a forecast. */
export type Column = { label: string; tick: string; profit: number; revenue: number; orders: number; low?: number; high?: number };

/** Round steps that cover the lowest and the highest value, always with zero. */
export function axis(low: number, high: number): number[] {
  const range = Math.max(high - low, 1);
  const size = 10 ** Math.floor(Math.log10(range / 3));
  const step = [1, 2, 5, 10].map(factor => factor * size).find(value => range / value <= 4) ?? size * 10;
  const ticks = [];
  for (let value = Math.floor(low / step); value <= Math.ceil(high / step); value++) ticks.push(value * step);
  return ticks;
}

/** Profit per day: columns above zero are a profit, columns below zero are a loss. */
export function DailyChart({ columns, title, currency = "PLN" }: { columns: Column[]; title: string; currency?: string }) {
  const t = useT();
  const [active, setActive] = useState<number | null>(null);
  const ticks = axis(Math.min(0, ...columns.map(item => item.low ?? item.profit)), Math.max(0, ...columns.map(item => item.high ?? item.profit)));
  const low = ticks[0];
  const span = ticks[ticks.length - 1] - low;
  const at = (value: number) => ((value - low) / span) * 100;
  const shown = active === null ? null : columns[active];
  const every = Math.ceil(columns.length / 6);
  const whole = new Intl.NumberFormat(t.locale === "pl" ? "pl-PL" : "en-GB", { maximumFractionDigits: 0 });
  const move = (step: number) => setActive(Math.min(columns.length - 1, Math.max(0, (active ?? (step > 0 ? -1 : columns.length)) + step)));

  return <figure className="chart">
    <figcaption>{title} <span className="muted">· {currency}</span></figcaption>
    <div className="chart-plot" role="img" tabIndex={0} onMouseLeave={() => setActive(null)} onBlur={() => setActive(null)}
      aria-label={t("{title}. The table below has every value.", { title })}
      onKeyDown={event => {
        if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
        event.preventDefault();
        move(event.key === "ArrowRight" ? 1 : -1);
      }}>
      {ticks.map(value => <div key={value} className={value === 0 ? "chart-line zero" : "chart-line"} style={{ bottom: `${at(value)}%` }}>
        <span>{whole.format(value / 100)}</span></div>)}
      <div className="chart-columns">
        {columns.map((item, index) => <div key={item.label} className={index === active ? "chart-slot active" : "chart-slot"}
          onMouseEnter={() => setActive(index)} onClick={() => setActive(index)}>
          {item.profit !== 0 && <span className={`chart-bar${item.profit < 0 ? " loss" : ""}${item.low === undefined ? "" : " guess"}`}
            style={{ bottom: `${at(Math.min(0, item.profit))}%`, height: `${(Math.abs(item.profit) / span) * 100}%`, "--n": index } as React.CSSProperties} />}
          {item.low !== undefined && item.high !== undefined && <span className="chart-range"
            style={{ bottom: `${at(item.low)}%`, height: `${((item.high - item.low) / span) * 100}%` }} />}
        </div>)}
      </div>
      {shown && active !== null && <div className="chart-tip" style={active < columns.length / 2
        ? { left: `${((active + 1) / columns.length) * 100}%` } : { right: `${(1 - active / columns.length) * 100}%` }}>
        <strong>{shown.low === undefined ? t.money(shown.profit, currency) : t("About {amount}", { amount: t.money(shown.profit, currency) })}</strong>
        <span>{shown.label}</span>
        {shown.low !== undefined && shown.high !== undefined && <span>{t("Likely {low} to {high}", { low: t.money(shown.low, currency), high: t.money(shown.high, currency) })}</span>}
        <span>{t("Sales {amount}", { amount: t.money(shown.revenue, currency) })} · {t.n(shown.orders, "{n} order", "{n} orders")}</span>
      </div>}
    </div>
    <div className="chart-days" aria-hidden="true">
      {columns.map((item, index) => <span key={item.label}>{index % every === 0 ? item.tick : ""}</span>)}
    </div>
  </figure>;
}
