"use client";

import { useState, useTransition } from "react";
import { useT } from "@/components/i18n";
import type { Result } from "@/lib/api";

type Notice = { error?: string; message?: string };

/** An empty field is "not known", which is different from zero. */
export const grosz = (value: FormDataEntryValue | null) => (String(value ?? "").trim() ? Math.round(Number(value) * 100) : null);
export const pln = (value: number | null | undefined) => (typeof value === "number" ? value / 100 : "");

/** Runs one action at a time and shows its message next to the button that started it. */
export function useAction() {
  const t = useT();
  const [pending, start] = useTransition();
  const [notice, setNotice] = useState<Notice>({});
  function run<T>(action: () => Promise<Result<T>>, done: (data: T) => string | void) {
    setNotice({});
    start(async () => {
      try {
        const result = await action();
        setNotice(result.error ? { error: result.error } : { message: done(result.data as T) || undefined });
      } catch {
        setNotice({ error: t("The platform did not answer in time. Try again.") });
      }
    });
  }
  return { pending, run, notice: notice.error ? <p className="alert" role="alert">{notice.error}</p>
    : notice.message ? <p className="note" role="status">{notice.message}</p> : null };
}
