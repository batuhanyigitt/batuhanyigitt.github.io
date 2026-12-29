"use client";

import { useState } from "react";

/** Choices most people never change. The section opens by itself when a hidden field needs a correction. */
export function More({ summary, open = false, children }: { summary: string; open?: boolean; children: React.ReactNode }) {
  const [shown, show] = useState(open);
  return <details className="more" open={shown} onToggle={event => show(event.currentTarget.open)} onInvalidCapture={() => show(true)}>
    <summary>{summary}</summary>{children}</details>;
}
