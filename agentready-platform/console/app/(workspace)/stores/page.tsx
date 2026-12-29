import Link from "next/link";
import { PageHead } from "@/components/blocks";
import { workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { roomFor } from "@/lib/plans";
import { StoreList } from "./forms";

export const generateMetadata = () => titled(msg("Stores"));

export default async function StoresPage() {
  const t = await getT();
  const { me, store: current } = await workspace();
  const owned = me.organizations.filter((org) => org.role === "owner");
  const stores = me.organizations.flatMap((org) => org.stores.map((store) => ({ id: store.id, name: store.name,
    organization: org.name, kind: store.kind, domain: store.domain, owner: org.role === "owner", current: store.id === current?.id })));
  const limited = owned.find((org) => org.plan.shops !== null);
  const left = limited ? roomFor(limited) ?? 0 : null;
  return <>
    <PageHead title={t("Stores")} lead={t("Each store keeps its own products, orders and numbers. You see only your own stores.")}>
      {owned.length > 0 && <Link className="button" href="/stores/new">{t("Add a store")}</Link>}</PageHead>
    <div className="stack">
      {limited && left !== null && <p className="note">{left > 0 ? t.n(left, "Your plan has room for {n} more WooCommerce shop.", "Your plan has room for {n} more WooCommerce shops.")
        : t("Your plan has no room for another WooCommerce shop.")}{" "}{t("Test shops are free.")}{" "}<Link href="/plan">{t("See the plans")}</Link></p>}
      {stores.length > 0 ? <StoreList stores={stores} /> : <section className="card"><p>{t("No store yet")}</p></section>}
    </div>
  </>;
}
