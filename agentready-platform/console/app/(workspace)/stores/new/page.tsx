import Link from "next/link";
import { PageHead } from "@/components/blocks";
import { ExampleShop } from "@/components/example";
import { workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { roomFor } from "@/lib/plans";
import { NameStore } from "./name-form";
import { StoreSteps } from "./steps";

export const generateMetadata = () => titled(msg("Add a store"));

export default async function NewStorePage({ searchParams }: { searchParams: Promise<{ kind?: string }> }) {
  const t = await getT();
  const { me } = await workspace();
  const owned = me.organizations.filter((org) => org.role === "owner");
  const asked = (await searchParams).kind;
  const kind = asked === "woocommerce" || asked === "empty" ? asked : null;
  const head = <PageHead back={{ href: "/stores", label: t("← Stores") }} title={t("Add a store")}
    lead={kind === "woocommerce" ? t("Give the shop a name. Then you connect it with one code.") : kind ? t("Give the test shop a name. It is ready at once.") : t("What do you want to add?")} />;
  if (!owned.length) return <>{head}<p className="note">{t("Only an owner can add a store.")}</p></>;
  const free = owned.filter((org) => roomFor(org) !== 0);
  const locked = !free.length;
  if (kind && !(kind === "woocommerce" && locked)) return <>{head}<div className="stack">
    <StoreSteps at={2} /><NameStore kind={kind} organizations={(kind === "woocommerce" ? free : owned).map(({ id, name }) => ({ id, name }))} /></div></>;
  const shops = owned[0].plan.shops ?? 0;
  return <>{head}<div className="stack">
    <StoreSteps at={1} />
    <div className="kinds">
      {locked ? <section className="kind locked" aria-labelledby="own-h"><h2 id="own-h">{t("My WooCommerce shop")}</h2>
        <p>{t.n(shops, "Your plan has room for {n} shop, and you use it already. Another shop needs a bigger plan.", "Your plan has room for {n} shops, and you use them all. Another shop needs a bigger plan.")}</p>
        <Link className="button" href="/plan">{t("See the plans")}</Link></section>
        : <Link className="kind own" href="/stores/new?kind=woocommerce"><h2>{t("My WooCommerce shop")}</h2>
          <p>{t("Real products and real orders. You install a small plugin in WordPress and paste one code. About five minutes.")}</p><span className="button">{t("Add my shop")}</span></Link>}
      <Link className="kind" href="/stores/new?kind=empty"><h2>{t("An empty test shop")}</h2>
        <p>{t("You invent the products and the orders. Nothing to install, and it costs nothing.")}</p><span className="button secondary">{t("Make a test shop")}</span></Link>
    </div>
    <ExampleShop organization={owned[0].id} />
    <p className="muted">{t("You see only the stores of your own company. Nobody else sees yours, unless you invite them.")}</p>
  </div></>;
}
