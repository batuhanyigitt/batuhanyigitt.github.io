"use client";

import { useEffect, useState } from "react";
import { useT } from "@/components/i18n";
import type { Horizon, Result } from "@/lib/simulation";

const TIME = 2600; // milliseconds for the whole way

/** The money of the shop month by month. The lines draw themselves from today to the end. */
export function CashChart({ result, horizon, currency, label }: { result: Result; horizon: Horizon; currency: string; label: (month: number) => string }) {
  const t = useT();
  const [done, setDone] = useState(1); // 1 on the server and for people who switched motion off
  const [active, setActive] = useState<number | null>(null);
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const begin = performance.now();
    let frame = requestAnimationFrame(function step(now: number) {
      const share = Math.min(1, Math.max(0, now - begin) / TIME);
      setDone(share);
      if (share < 1) frame = requestAnimationFrame(step);
    });
    return () => cancelAnimationFrame(frame);
  }, []);

  const months = result.months.slice(0, horizon + 1), paths = result.paths.slice(0, 24).map((path) => path.slice(0, horizon + 1));
  const top = Math.max(1, ...months.map((item) => item.high)), bottom = Math.min(0, ...months.map((item) => item.low));
  const range = top - bottom, raw = range / 4, size = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 5, 10].map((factor) => factor * size).find((value) => value >= raw) ?? size * 10;
  const low = Math.floor(bottom / step) * step, high = Math.ceil(top / step) * step;
  const ticks = Array.from({ length: Math.round((high - low) / step) + 1 }, (_, index) => low + index * step);
  const x = (month: number) => (month / horizon) * 1000, y = (value: number) => 1000 - ((value - low) / (high - low)) * 1000;
  const line = (values: number[]) => values.map((value, month) => `${month ? "L" : "M"}${x(month).toFixed(1)} ${y(value).toFixed(1)}`).join("");
  const at = done * horizon, before = Math.min(horizon - 1, Math.floor(at)), rest = at - before;
  const here = months[before].middle + (months[before + 1].middle - months[before].middle) * rest;
  const shown = active === null ? null : months[active];
  const id = `reveal-${result.id}`;

  return <figure className="chart cash">
    <figcaption>{t("Your money, month by month")} <span className="muted">· {currency}</span></figcaption>
    <div className="chart-plot" role="img" tabIndex={0} aria-label={t("The usual course: from {from} today to {to} after {n} months.", { from: t.round(months[0].middle, currency), to: t.round(months[horizon].middle, currency), n: horizon })}
      onPointerMove={(event) => { const box = event.currentTarget.getBoundingClientRect(); setActive(Math.min(horizon, Math.max(0, Math.round(((event.clientX - box.left) / box.width) * horizon)))); }}
      onPointerLeave={() => setActive(null)} onBlur={() => setActive(null)}
      onKeyDown={(event) => { if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return; event.preventDefault(); setActive(Math.min(horizon, Math.max(0, (active ?? 0) + (event.key === "ArrowRight" ? 1 : -1)))); }}>
      {ticks.map((value) => <div key={value} className={value === 0 ? "chart-line zero" : "chart-line"} style={{ bottom: `${((value - low) / (high - low)) * 100}%` }}><span>{t.round(value, "").trim()}</span></div>)}
      <svg viewBox="0 0 1000 1000" preserveAspectRatio="none" aria-hidden="true">
        <defs><clipPath id={id}><rect x="0" y="0" width={done * 1000} height="1000" /></clipPath></defs>
        <g clipPath={`url(#${id})`}>
          <path className="cash-area" d={line(months.map((item) => item.high)) + [...months].reverse().map((item, index) => `L${x(horizon - index).toFixed(1)} ${y(item.low).toFixed(1)}`).join("") + "Z"} />
          {paths.map((path, index) => <path key={index} className={path.some((value) => value < 0) ? "cash-run gone" : "cash-run"} d={line(path)} />)}
          <path className="cash-line" d={line(months.map((item) => item.middle))} />
        </g>
        {active !== null && <path className="cash-cross" d={`M${x(active)} 0V1000`} />}
      </svg>
      <span className="cash-dot" style={{ left: `${done * 100}%`, top: `${y(here) / 10}%` }} />
      {shown && active !== null && <div className="chart-tip" style={active <= horizon / 2 ? { left: `${(active / horizon) * 100}%` } : { right: `${(1 - active / horizon) * 100}%` }}>
        <strong>{t.round(shown.middle, currency)}</strong><span>{label(active)}</span>
        <span>{t("Likely {low} to {high}", { low: t.round(shown.low, currency), high: t.round(shown.high, currency) })}</span>
        {active > 0 && <span>{t.n(shown.orders, "{n} order", "{n} orders")} · {t("result of the month {amount}", { amount: t.round(shown.profit, currency) })}</span>}</div>}
    </div>
    <div className="cash-months" aria-hidden="true">{months.map((_, month) => <span key={month} style={{ left: `${(month / horizon) * 100}%` }}>{horizon > 6 && month % 2 ? "" : label(month)}</span>)}</div>
  </figure>;
}
