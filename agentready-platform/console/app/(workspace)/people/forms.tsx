"use client";

import { useState } from "react";
import { useAction } from "@/components/action";
import { useT } from "@/components/i18n";
import { ROLE_LABELS } from "@/lib/format";
import { addPerson, changeRole, newPassword, removePerson } from "./actions";

export type Person = { id: number; name: string; email: string; role: string; last_sign_in: string | null };

type Made = { name: string; token: string; mailed: boolean };

/** The link lets exactly one person choose a password. It is shown once. */
function OneTimeLink({ name, token, mailed }: Made) {
  const t = useT();
  const [copied, setCopied] = useState(false);
  const link = `${window.location.origin}/link#${token}`;
  return <div className="note stack" role="status">
    <p>{mailed ? t("{name} got an e-mail with this link. You can also send it yourself.", { name }) : t("Send this link to {name}. With it they choose their own password.", { name })}</p>
    <p className="row"><input aria-label={t("One-time link")} type="text" value={link} readOnly onFocus={event => event.target.select()} style={{ flex: 1, minWidth: 220 }} />
      <button type="button" className="secondary" onClick={() => navigator.clipboard.writeText(link).then(() => setCopied(true), () => setCopied(false))}>{copied ? t("Copied") : t("Copy the link")}</button></p>
    <p className="small">{t("It works once and is not shown again. Send it only to this person.")}</p></div>;
}

export function AddPerson({ organization }: { organization: number }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  const [made, setMade] = useState<Made>();
  return <div className="stack">
    <form className="campaign-controls" onSubmit={event => {
      event.preventDefault();
      const form = event.currentTarget;
      const fields = new FormData(form);
      const name = String(fields.get("name"));
      setMade(undefined);
      run(() => addPerson(organization, { name, email: String(fields.get("email")), role: String(fields.get("role")), language: t.locale }), data => {
        form.reset();
        if (data.token) setMade({ name, token: data.token, mailed: data.mailed });
        else return t("Added. This person already has an account and signs in with the same password.");
      });
    }}>
      <label className="field">{t("Name")}<input name="name" type="text" required maxLength={200} autoComplete="off" /></label>
      <label className="field">{t("E-mail")}<input name="email" type="email" required maxLength={254} autoComplete="off" /></label>
      <label className="field">{t("Role")}<select name="role" defaultValue="support_agent">
        {["support_agent", "operator", "owner"].map(role => <option key={role} value={role}>{t(ROLE_LABELS[role])}</option>)}</select></label>
      <button className="primary" disabled={pending}>{pending ? t("Adding…") : t("Add person")}</button>
    </form>
    {notice}
    {made && <OneTimeLink key={made.token} {...made} />}
  </div>;
}

export function Team({ organization, people, me }: { organization: number; people: Person[]; me: number }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  const [made, setMade] = useState<Made>();
  return <div className="stack">
    <div className="table-wrap"><table className="cards">
      <thead><tr><th>{t("Person")}</th><th>{t("Role")}</th><th>{t("Last sign-in")}</th><th>{t("Actions")}</th></tr></thead>
      <tbody>{people.map(person => <tr key={person.id}>
        <td><strong>{person.name}</strong><br /><span className="muted small">{person.email}</span></td>
        <td data-label={t("Role")}>{person.id === me ? <>{t(ROLE_LABELS[person.role])} · {t("you")}</> : <select aria-label={t("Role of {name}", { name: person.name })} value={person.role} disabled={pending}
          onChange={event => run(() => changeRole(organization, person.id, event.target.value), () => t("Saved."))}>
          {["support_agent", "operator", "owner"].map(role => <option key={role} value={role}>{t(ROLE_LABELS[role])}</option>)}</select>}</td>
        <td data-label={t("Last sign-in")}>{t.when(person.last_sign_in)}</td>
        <td data-label={t("Actions")}>{person.id === me ? "—" : <div className="row">
          <button type="button" className="link-button dark" disabled={pending} onClick={() => {
            setMade(undefined);
            run(() => newPassword(organization, person.id), data => setMade({ name: person.name, token: data.token, mailed: false }));
          }}>{t("New password")}</button>
          <button type="button" className="link-button dark" disabled={pending} onClick={() => {
            if (confirm(t("Remove {name} from the team? They lose access at once.", { name: person.name }))) run(() => removePerson(organization, person.id), () => t("Removed."));
          }}>{t("Remove")}</button></div>}</td>
      </tr>)}</tbody>
    </table></div>
    {notice}
    {made && <OneTimeLink key={made.token} {...made} />}
  </div>;
}
