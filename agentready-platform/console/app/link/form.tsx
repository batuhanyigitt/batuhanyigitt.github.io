"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { choosePassword, lookAtLink, type LinkInfo } from "@/app/actions";
import { useAction } from "@/components/action";
import { Entry } from "@/components/entry";
import { useT } from "@/components/i18n";

/** The secret part of the link is after the # sign: the browser never sends it by itself, so no server log has it. */
const secret = () => window.location.hash.slice(1);

export function LinkForm() {
  const t = useT();
  const { pending, run, notice } = useAction();
  const [info, setInfo] = useState<LinkInfo | "gone">();
  const [different, setDifferent] = useState(false);
  useEffect(() => {
    let here = true;
    lookAtLink(secret()).then(found => { if (here) setInfo(found.data ?? "gone"); }, () => { if (here) setInfo("gone"); });
    return () => { here = false; };
  }, []);

  if (!info) return <Entry title={t("One moment…")}>{null}</Entry>;
  if (info === "gone") return <Entry title={t("This link does not work any more")}>
    <p style={{ marginTop: 12 }}>{t("It was used already, or it is too old. Nothing is lost: ask for a new one.")}</p>
    <p className="row" style={{ marginTop: 16 }}><Link className="button" href="/forgot">{t("Get a new link")}</Link>
      <Link href="/login">{t("Sign in")}</Link></p></Entry>;
  const lead = info.kind === "invite" && info.organization ? t("Hello {name}! You can now work in {organization}.", { name: info.name, organization: info.organization })
    : info.kind === "signup" ? t("Hello {name}! After this your free trial starts.", { name: info.name }) : t("Hello {name}!", { name: info.name });
  return <Entry title={t("Choose your password")} lead={lead}>
    <form className="form" style={{ marginTop: 16 }} onSubmit={event => {
      event.preventDefault();
      const fields = new FormData(event.currentTarget);
      const password = String(fields.get("next"));
      setDifferent(password !== fields.get("again"));
      if (password === fields.get("again")) run(() => choosePassword(secret(), password), () => {});
    }}>
      <label className="field">{t("You sign in with")}<input name="username" type="text" autoComplete="username" value={info.email} readOnly /></label>
      <label className="field">{t("New password, at least 12 characters")}<input name="next" type="password" required minLength={12} maxLength={256} autoComplete="new-password" autoFocus /></label>
      <label className="field">{t("The new password again")}<input name="again" type="password" required minLength={12} maxLength={256} autoComplete="new-password" /></label>
      {different && <p className="alert" role="alert">{t("The two new passwords are different.")}</p>}
      {notice}
      <button className="primary" disabled={pending}>{pending ? t("Signing in…") : t("Save and sign in")}</button>
    </form></Entry>;
}
