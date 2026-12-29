"use client";

import { useRef } from "react";
import { switchStore } from "@/app/actions";
import { useT } from "@/components/i18n";

export type StoreOption = { id: number; name: string; organization: string };

/** Which store is open. Only a person with more than one store sees a choice, and only their own stores are in it. */
export function StoreSwitcher({ stores, current }: { stores: StoreOption[]; current: number }) {
  const t = useT();
  const form = useRef<HTMLFormElement>(null);
  if (stores.length < 2) return <p className="store-name">{stores[0]?.name}</p>;
  const organizations = [...new Set(stores.map((store) => store.organization))];
  const options = (organization: string) => stores.filter((store) => store.organization === organization).map((store) => (
    <option key={store.id} value={store.id}>{store.name}</option>));
  return (
    <form ref={form} action={switchStore} className="store-switch">
      <select aria-label={t("Store")} name="store" defaultValue={current} onChange={() => form.current?.requestSubmit()}>
        {organizations.length < 2 ? options(organizations[0]) : organizations.map((organization) => <optgroup key={organization} label={organization}>{options(organization)}</optgroup>)}
      </select>
      <noscript><button className="link-button" type="submit">{t("Switch")}</button></noscript>
    </form>
  );
}
