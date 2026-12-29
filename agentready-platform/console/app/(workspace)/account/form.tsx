"use client";

import { useState } from "react";
import { useAction } from "@/components/action";
import { useT } from "@/components/i18n";
import { changePassword } from "./actions";

export function PasswordForm({ email }: { email: string }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  const [different, setDifferent] = useState(false);
  return <form className="card form" onSubmit={event => {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const next = String(fields.get("next"));
    setDifferent(next !== fields.get("again"));
    if (next !== fields.get("again")) return;
    run(() => changePassword(String(fields.get("current")), next), () => { form.reset(); return t("The password is changed. Other devices are signed out."); });
  }}>
    <h2>{t("Change your password")}</h2>
    <input type="text" name="username" autoComplete="username" value={email} readOnly hidden />
    <label className="field">{t("Password now")}<input name="current" type="password" required autoComplete="current-password" maxLength={256} /></label>
    <label className="field">{t("New password, at least 12 characters")}<input name="next" type="password" required minLength={12} maxLength={256} autoComplete="new-password" /></label>
    <label className="field">{t("The new password again")}<input name="again" type="password" required minLength={12} maxLength={256} autoComplete="new-password" /></label>
    {different && <p className="alert" role="alert">{t("The two new passwords are different.")}</p>}
    {notice}
    <div className="row"><button className="primary" disabled={pending}>{t("Change password")}</button></div>
  </form>;
}
