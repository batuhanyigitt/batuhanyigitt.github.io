"use client";

import Link from "next/link";
import { useState, useTransition } from "react";
import { useT } from "@/components/i18n";
import type { Result } from "@/lib/api";

export type Explanation = { summary: string; actions: string[] };

/** A short text about figures that are already on the page. The gateway refuses a text with any other figure. */
export function Explain({ on, run }: { on: boolean; run: () => Promise<Result<Explanation>> }) {
  const t = useT();
  const [state, setState] = useState<Result<Explanation>>({});
  const [pending, start] = useTransition();
  if (!on) return <p className="muted small">{t("AI can explain these figures in plain words.")} <Link href="/ai">{t("Turn on AI")}</Link></p>;
  return <div className="stack">
    <div className="row"><button type="button" className="secondary" disabled={pending} onClick={() => start(async () => {
      try {
        setState(await run());
      } catch {
        setState({ error: t("The platform did not answer in time. Try again.") });
      }
    })}>{pending ? t("Writing…") : t("Explain with AI")}</button></div>
    {state.error && <p className="alert" role="alert">{state.error}</p>}
    {state.data && <section className="card" aria-live="polite">
      <h3>{t("In plain words")}</h3>
      <p>{state.data.summary}</p>
      {state.data.actions.length > 0 && <ol className="steps">{state.data.actions.map((action, index) => <li key={index}>{action}</li>)}</ol>}
      <p className="muted small">{t("Written by AI from the figures on this page. Read it as advice, not as a decision.")}</p>
    </section>}
  </div>;
}
