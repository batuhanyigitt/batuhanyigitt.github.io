"use client";

import { useState } from "react";
import { useT } from "@/components/i18n";
import { axis } from "@/components/daily-chart";

export type Point = { day: string; balance: number };

/** The money in the bank on each day. Below zero the line changes its colour, and the lowest day has a dot. */
export function BalanceChart({ points, weak, low, title }: { points: Point[]; weak: Point[]; low: Point; title: string }) {
  const t = useT();
  const [active, setActive] = useState<number | null>(null);
  const all = [...points, ...weak].map(point => point.balance);
  const ticks = axis(Math.min(0, ...all), Math.max(0, ...all));
  const bottom = ticks[0], span = ticks[ticks.length - 1] - bottom;
  const x = (index: number) => (index / Math.max(1, points.length - 1)) * 100;
  const y = (value: number) => 100 - ((value - bottom) / span) * 100;
  // The money changes on a day and stays until the next change, so the line goes in steps.
  const path = (list: Point[]) => list.map((point, index) => `${index ? `H${x(index)}V` : `M0 `}${y(point.balance)}`).join("");
  const zero = y(0), line = path(points), area = `${line}V${zero}H0Z`;
  const lowest = points.findIndex(point => point.day === low.day);
  const shown = active === null ? null : points[active];
  const whole = new Intl.NumberFormat(t.locale === "pl" ? "pl-PL" : "en-GB", { maximumFractionDigits: 0 });
  const starts = points.flatMap((point, index) => index === 0 || point.day.endsWith("-01") ? [index] : []).filter((index, place, list) => index === 0 ? (list[1] ?? 99) > points.length / 12 : place % Math.ceil(list.length / 6) === 0 || list.length < 8);
  const at = (event: React.MouseEvent) => {
    const box = event.currentTarget.getBoundingClientRect();
    setActive(Math.min(points.length - 1, Math.max(0, Math.round(((event.clientX - box.left) / box.width) * (points.length - 1)))));
  };

  return <figure className="chart">
    <figcaption>{title} <span className="muted">· PLN</span></figcaption>
    <div className="chart-plot line-plot" role="img" tabIndex={0} aria-label={t("{title}. The table below has every value.", { title })}
      onMouseMove={at} onClick={at} onMouseLeave={() => setActive(null)} onBlur={() => setActive(null)}
      onKeyDown={event => {
        if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
        event.preventDefault();
        const step = event.key === "ArrowRight" ? 1 : -1;
        setActive(Math.min(points.length - 1, Math.max(0, (active ?? (step > 0 ? -1 : points.length)) + step)));
      }}>
      {ticks.map(value => <div key={value} className={value === 0 ? "chart-line zero" : "chart-line"} style={{ bottom: `${100 - y(value)}%` }}><span>{whole.format(value / 100)}</span></div>)}
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        <defs><clipPath id="above"><rect x="-1" y="-10" width="102" height={zero + 10} /></clipPath><clipPath id="under"><rect x="-1" y={zero} width="102" height={120 - zero} /></clipPath></defs>
        <path className="fill" d={area} clipPath="url(#above)" /><path className="fill under" d={area} clipPath="url(#under)" />
        <path className="weak" d={path(weak)} />
        <path className="sure" d={line} clipPath="url(#above)" /><path className="below" d={line} clipPath="url(#under)" />
      </svg>
      {active !== null && <span className="line-cross" style={{ left: `${x(active)}%` }} />}
      {lowest >= 0 && <span className={low.balance < 0 ? "line-dot below" : "line-dot"} style={{ left: `${x(lowest)}%`, bottom: `${100 - y(low.balance)}%` }} />}
      {shown && active !== null && <div className="chart-tip" style={active < points.length / 2 ? { left: `${x(active)}%` } : { right: `${100 - x(active)}%` }}>
        <strong>{t.money(shown.balance)}</strong><span>{t.day(shown.day)}</span>
        {weak[active] && <span>{t("With 20% fewer orders: {amount}", { amount: t.money(weak[active].balance) })}</span>}</div>}
    </div>
    <div className="line-days" aria-hidden="true">{starts.map(index => <span key={index} style={{ left: `${x(index)}%` }}>{index === 0 ? t("Today") : t.month(points[index].day, true)}</span>)}</div>
    <ul className="keys"><li><i />{t("If nothing changes")}</li><li><i className="weak" />{t("With 20% fewer orders")}</li></ul>
  </figure>;
}
