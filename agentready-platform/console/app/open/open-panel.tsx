"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { enterFromWordPress, openFromWordPress, type FromWordPress } from "@/app/actions";
import { useAction } from "@/components/action";
import { Entry } from "@/components/entry";
import { useT } from "@/components/i18n";

/** The secret part of the link is after the # sign: the browser never sends it by itself, so no server log has it. */
const secret = () => window.location.hash.slice(1);

/** The button in WordPress leads here. A person who agreed to it once goes straight to the panel. */
export function OpenPanel() {
  const t = useT();
  const { pending, run, notice } = useAction();
  const [found, setFound] = useState<FromWordPress | { gone: string }>();
  useEffect(() => {
    let here = true;
    openFromWordPress(secret()).then(result => {
      if (!here) return;
      if (result.data?.open) window.location.replace("/"); // not in the history: the link works only once
      else setFound(result.data ?? { gone: result.error ?? "" });
    }, () => { if (here) setFound({ gone: "" }); });
    return () => { here = false; };
  }, []);

  if (!found || ("open" in found && found.open)) return <Entry title={t("Opening your panel…")}>{null}</Entry>;
  if ("gone" in found) return <Entry title={t("This link does not work any more")}>
    <p style={{ marginTop: 12 }}>{found.gone || t("The platform is not reachable right now. Try again in a moment.")}</p>
    <p className="row" style={{ marginTop: 16 }}><Link className="button" href="/login">{t("Sign in")}</Link></p></Entry>;

  const enter = (remember: boolean, fields?: FormData) => run(() => enterFromWordPress(secret(), found.store_id, remember,
    fields && { email: String(fields.get("email")), password: String(fields.get("password")) }), () => window.location.replace("/"));
  const buttons = <><button className="primary" type="submit" name="remember" value="yes" disabled={pending}>{pending ? t("Signing in…") : t("Open, and remember me in WordPress")}</button>
    <button className="link-button" type="submit" name="remember" value="no" disabled={pending}>{t("Open only this time")}</button></>;
  const submitted = (event: React.FormEvent<HTMLFormElement>, fields?: boolean) => {
    event.preventDefault();
    const button = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null;
    enter(button?.value !== "no", fields ? new FormData(event.currentTarget) : undefined);
  };
  return <Entry title={found.store} lead={found.signed_in ? t("You are signed in as {name}.", { name: found.signed_in }) : t("Sign in once with your password.")}>
    <form className="form" style={{ marginTop: 16 }} onSubmit={event => submitted(event, !found.signed_in)}>
      {!found.signed_in && <><label className="field">{t("E-mail address")}<input name="email" type="email" autoComplete="username" required autoFocus /></label>
        <label className="field">{t("Password")}<input name="password" type="password" autoComplete="current-password" required /></label></>}
      <p className="muted small">{t("If you are remembered, the WordPress user {name} opens this panel without a password. Do this only if nobody else uses that WordPress account. An owner can take it back under Settings, Shop connection.", { name: found.wp_name || "?" })}</p>
      {notice}{buttons}
    </form></Entry>;
}
