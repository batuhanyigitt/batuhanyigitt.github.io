"use client";

import { useActionState, useState, useTransition } from "react";
import { useT } from "@/components/i18n";
import { changeStore, deleteStore, openStore, type StoreState } from "./actions";

export type StoreRow = { id: number; name: string; organization: string; kind: "woocommerce" | "test"; domain: string | null;
  owner: boolean; current: boolean };

function EditStore({ store }: { store: StoreRow }) {
  const t = useT();
  const [state, submit, pending] = useActionState<StoreState, FormData>(changeStore.bind(null, store.id), {});
  return <details><summary>{t("Edit")}</summary>
    <form action={submit} className="form">
      <label className="field">{t("Shop name")}<input name="name" type="text" required maxLength={200} defaultValue={state.name ?? store.name} /></label>
      <label className="field">{t("Shop address (optional)")}
        <input name="domain" type="text" maxLength={253} defaultValue={state.domain ?? store.domain ?? ""} placeholder="sklep.pl" /></label>
      {state.error && <p className="alert" role="alert">{state.error}</p>}
      <div className="row"><button className="secondary" disabled={pending}>{t("Save")}</button></div>
    </form>
  </details>;
}

export function StoreList({ stores }: { stores: StoreRow[] }) {
  const t = useT();
  const [error, setError] = useState<string>();
  const [pending, start] = useTransition();
  const many = new Set(stores.map(store => store.organization)).size > 1;

  function remove(store: StoreRow) {
    if (!confirm(t("Delete {name} with all its products and orders? This cannot be undone.", { name: store.name }))) return;
    start(async () => setError((await deleteStore(store.id)).error));
  }

  return <section className="stack" aria-label={t("Your stores")}>
    {error && <p className="alert" role="alert">{error}</p>}
    <ul className="shops">{stores.map(store => <li key={store.id} className={store.current ? "card current" : "card"}>
      <div className="row between"><h2>{store.name}</h2>{store.current ? <span className="badge good">{t("Open now")}</span>
        : <button type="button" className="secondary" disabled={pending} onClick={() => start(() => openStore(store.id))}>{t("Open")}</button>}</div>
      <p className="muted">{[store.kind === "test" ? t("Test shop") : t("WooCommerce shop"), store.domain, many && store.organization].filter(Boolean).join(", ")}</p>
      {store.owner && <div className="row between"><EditStore key={store.name + store.domain} store={store} />
        {store.kind === "test" && <button type="button" className="link-button" disabled={pending} onClick={() => remove(store)}>{t("Delete")}</button>}</div>}
    </li>)}</ul>
  </section>;
}
