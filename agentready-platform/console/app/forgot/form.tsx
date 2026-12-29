"use client";

import { useState } from "react";
import { askForLink } from "@/app/actions";
import { useAction } from "@/components/action";
import { useT } from "@/components/i18n";

export function ForgotForm() {
  const t = useT();
  const { pending, run, notice } = useAction();
  const [sent, setSent] = useState("");
  if (sent) return <p className="note" role="status" style={{ marginTop: 16 }}>
    {t("If {email} has an account, a link is on its way. It works for 1 hour. Look also in the spam folder.", { email: sent })}</p>;
  return <form className="form" style={{ marginTop: 16 }} onSubmit={event => {
    event.preventDefault();
    const email = String(new FormData(event.currentTarget).get("email")).trim();
    run(() => askForLink(email), () => setSent(email));
  }}>
    <label className="field">{t("E-mail address")}<input name="email" type="email" required maxLength={254} autoComplete="username" autoFocus /></label>
    {notice}
    <button className="primary" disabled={pending}>{t("Send me a link")}</button>
  </form>;
}
