"use client";

import { useActionState } from "react";
import { signIn } from "../actions";
import { useT } from "@/components/i18n";

export default function SignInForm() {
  const t = useT();
  const [state, submit, pending] = useActionState(signIn, { error: null });
  return (
    <form action={submit} className="form" style={{ marginTop: 20 }}>
      <div className="field">
        <label htmlFor="email">{t("E-mail address")}</label>
        <input id="email" name="email" type="email" autoComplete="username" required autoFocus
          defaultValue={state.email ?? ""} />
      </div>
      <div className="field">
        <label htmlFor="password">{t("Password")}</label>
        <input id="password" name="password" type="password" autoComplete="current-password" required />
      </div>
      {state.error && <p className="alert" role="alert">{state.error}</p>}
      <button className="primary" type="submit" disabled={pending}>{pending ? t("Signing in…") : t("Sign in")}</button>
    </form>
  );
}
