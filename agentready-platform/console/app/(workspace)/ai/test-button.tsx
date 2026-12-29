"use client";

import { useState, useTransition } from "react";
import { useT } from "@/components/i18n";
import { testAi } from "./actions";

export function TestButton({ store }: { store: number }) {
  const t = useT();
  const [pending, start] = useTransition();
  const [state, setState] = useState<{ error?: string; ok?: boolean }>({});
  return <div className="stack">
    <div className="row"><button type="button" className="secondary" disabled={pending} onClick={() => start(async () => {
      try {
        const result = await testAi(store);
        setState({ error: result.error, ok: !result.error });
      } catch {
        setState({ error: t("The platform did not answer in time. Try again.") });
      }
    })}>{pending ? t("Asking…") : t("Test the connection")}</button></div>
    {state.error && <p className="alert" role="alert">{state.error}</p>}
    {state.ok && <p className="note" role="status">{t("The provider answered. AI works.")}</p>}
  </div>;
}
