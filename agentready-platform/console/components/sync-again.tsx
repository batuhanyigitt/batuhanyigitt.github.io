"use client";

import { useAction } from "@/components/action";
import { useT } from "@/components/i18n";
import { syncAgain } from "@/app/(workspace)/reviews/[id]/actions";

export function SyncAgain() {
  const t = useT();
  const { pending, run, notice } = useAction();
  return <div className="stack"><button type="button" className="secondary" disabled={pending}
    onClick={() => run(syncAgain, () => t("Sent again. This page follows by itself."))}>{pending ? t("Sending…") : t("Send it again")}</button>{notice}</div>;
}
