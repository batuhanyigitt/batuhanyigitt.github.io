"use client";

import { useAction } from "@/components/action";
import { useT } from "@/components/i18n";
import { managePayment, pay } from "./actions";

export function ChoosePlan({ organization, plan, primary }: { organization: number; plan: string; primary: boolean }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  return <div className="stack"><button type="button" className={primary ? "primary" : "secondary"} disabled={pending}
    onClick={() => run(() => pay(organization, plan), data => window.location.assign(data.url))}>
    {pending ? t("Opening…") : t("Choose this plan")}</button>{notice}</div>;
}

export function ManagePayment({ organization }: { organization: number }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  return <div className="stack"><div className="row"><button type="button" className="secondary" disabled={pending}
    onClick={() => run(() => managePayment(organization), data => window.location.assign(data.url))}>
    {pending ? t("Opening…") : t("Manage payment")}</button></div>{notice}</div>;
}
