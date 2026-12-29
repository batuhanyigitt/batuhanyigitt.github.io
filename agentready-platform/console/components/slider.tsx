"use client";

import { useId } from "react";

/** One number to try: drag it or type it. `scale` turns the stored value into the one people read (100 for amounts). */
export function Slider({ label, value, onChange, min, max, step = 1, scale = 1, unit, hint }: { label: string; value: number; onChange: (value: number) => void;
  min: number; max: number; step?: number; scale?: number; unit: string; hint?: string }) {
  const id = useId();
  const digits = step >= 1 ? 0 : step >= 0.1 ? 1 : 2;
  const read = Number((value / scale).toFixed(digits));
  const set = (text: string) => { const next = Number(text); if (text !== "" && Number.isFinite(next)) onChange(Math.min(Math.max(next, min), max * 10) * scale); };
  return <div className="slider">
    <label htmlFor={id}>{label}</label>
    <span className="slider-value"><input id={id} type="number" min={min} step={step} value={read} onChange={(event) => set(event.target.value)} /> {unit}</span>
    <input type="range" aria-hidden="true" tabIndex={-1} min={min} max={Math.max(max, read)} step={step} value={read} onChange={(event) => set(event.target.value)}
      style={{ "--part": `${((read - min) / Math.max(1e-9, Math.max(max, read) - min)) * 100}%` } as React.CSSProperties} />
    {hint && <span className="muted small">{hint}</span>}
  </div>;
}
