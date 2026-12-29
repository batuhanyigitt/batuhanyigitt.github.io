"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useT } from "@/components/i18n";
import type { Plan } from "@/lib/gateway";

const STILL_OPEN = ["/plan", "/account", "/people", "/stores"];

/** After the plan has ended only the pages stay open that let people pay, leave, or look after their account. */
export function PlanGate({ state, owner, days, children }: { state: Plan["state"]; owner: boolean; days: number | null; children: React.ReactNode }) {
  const t = useT();
  const path = usePathname();
  if (state === "ended" && !STILL_OPEN.some(open => path === open || path.startsWith(open + "/")))
    return <div className="card stack"><h1 style={{ margin: 0 }}>{t("Your plan has ended")}</h1>
      <p>{t("Your data is still here. As soon as a plan is on, everything opens again.")}</p>
      {owner ? <div className="row"><Link className="button primary" href="/plan">{t("Choose a plan")}</Link></div>
        : <p className="muted">{t("Ask an owner of your team to choose a plan.")}</p>}</div>;
  const notice = !owner || path === "/plan" ? null
    : state === "late" ? <p className="alert" role="status" style={{ marginBottom: 16 }}>{t("The last card payment failed.")}{" "}<Link href="/plan">{t("Check your card")}</Link></p>
    : state === "trial" && days !== null && days <= 5 ? <p className="note" role="status" style={{ marginBottom: 16 }}>
      {t.n(days, "Your free trial ends in {n} day.", "Your free trial ends in {n} days.")}{" "}<Link href="/plan">{t("Choose a plan")}</Link></p> : null;
  return <>{notice}{children}</>;
}
