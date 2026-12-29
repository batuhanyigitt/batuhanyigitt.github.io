"use client";

import { useEffect, useRef, useState } from "react";

/** A number that runs to its new value when the inputs change. The first value stands still, so nothing jumps on load. */
export function Count({ value, format }: { value: number; format: (value: number) => string }) {
  const [shown, show] = useState(value);
  const from = useRef(value);
  useEffect(() => {
    const start = from.current, begin = performance.now();
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let frame = 0;
    const step = (now: number) => {
      const part = still ? 1 : Math.min(1, (now - begin) / 450), next = start + (value - start) * (1 - (1 - part) ** 3);
      from.current = next;
      show(part === 1 ? value : next);
      if (part < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [value]);
  return <>{format(shown)}</>;
}
