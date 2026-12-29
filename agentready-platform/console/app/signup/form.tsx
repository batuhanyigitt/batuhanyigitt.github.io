"use client";

import { useState } from "react";
import { openAccount } from "@/app/actions";
import { useAction } from "@/components/action";
import { useT } from "@/components/i18n";

export function SignUpForm() {
  const t = useT();
  const { pending, run, notice } = useAction();
  const [sent, setSent] = useState("");
  if (sent) return <p className="note" role="status" style={{ marginTop: 16 }}>
    {t("One step is left: open the e-mail we sent to {email} and choose a password. Look also in the spam folder.", { email: sent })}</p>;
  return <form className="form" style={{ marginTop: 16 }} onSubmit={event => {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const person = { email: String(fields.get("email")).trim(), name: String(fields.get("name")), shop: String(fields.get("shop")) };
    run(() => openAccount(person), () => setSent(person.email));
  }}>
    <label className="field">{t("Your name")}<input name="name" type="text" required maxLength={200} autoComplete="name" autoFocus /></label>
    <label className="field">{t("Name of your shop")}<input name="shop" type="text" required maxLength={200} autoComplete="organization" /></label>
    <label className="field">{t("E-mail address")}<input name="email" type="email" required maxLength={254} autoComplete="email" /></label>
    {notice}
    <button className="primary" disabled={pending}>{t("Start the free trial")}</button>
  </form>;
}
