"use client";

import { useAction } from "@/components/action";
import { useT } from "@/components/i18n";
import { forgetOpener } from "../readiness/actions";

export type Opener = { wp_user: number; wp_name: string; name: string; email: string; created_at: string };

/** Who comes in from WordPress without a password. Taking it back works at once. */
export function Openers({ store, items }: { store: number; items: Opener[] }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  if (!items.length) return <p className="muted">{t("Nobody is remembered yet. Everybody signs in with a password.")}</p>;
  return <div className="stack"><p className="muted">{t("These WordPress users open the panel without a password. Whoever controls your WordPress could use that too, so remove people who left.")}</p>
    <div className="table-wrap"><table className="cards"><thead><tr><th>{t("In WordPress")}</th><th>{t("In the panel")}</th><th>{t("Since")}</th><th>{t("Actions")}</th></tr></thead>
      <tbody>{items.map(item => <tr key={item.wp_user}><td><strong>{item.wp_name || `#${item.wp_user}`}</strong></td><td data-label={t("In the panel")}>{item.name}<br />{item.email}</td><td data-label={t("Since")}>{t.when(item.created_at)}</td>
        <td data-label=""><button type="button" className="link-button dark" disabled={pending} onClick={() => run(() => forgetOpener(store, item.wp_user), () => undefined)}>{t("Remove")}</button></td></tr>)}</tbody></table></div>{notice}</div>;
}
