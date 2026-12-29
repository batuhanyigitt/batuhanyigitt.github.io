"use client";

import { useT } from "@/components/i18n";

export function PrintButton() {
  const t = useT();
  return <button type="button" className="secondary no-print" onClick={() => window.print()}>{t("Print or save as PDF")}</button>;
}
