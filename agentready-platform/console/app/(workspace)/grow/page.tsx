import Link from "next/link";
import { NoStore, PageHead, Problem } from "@/components/blocks";
import { HowTo } from "@/components/how-to";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { LookUp, Suggest } from "./finder";

export const generateMetadata = () => titled(msg("Find a product"));

const PLACES: [string, string, string][] = [
  [msg("Your own shop"), msg("The highest margin, and the customer comes back to you."), msg("You have to bring the visitors yourself.")],
  ["Allegro", msg("People there already search for the product."), msg("A fee on each sale, and your price stands next to others.")], // i18n-ignore: name
  ["Amazon", msg("Buyers in Poland and in other countries."), msg("Fees, and strict rules for sellers.")], // i18n-ignore: name
  ["Etsy", msg("Handmade things, gifts and products with a name on them."), msg("Not every kind of product is allowed.")], // i18n-ignore: name
  ["OLX", msg("A quick test, or the last pieces of your stock."), msg("Buyers often ask for a lower price.")], // i18n-ignore: name
  [msg("Instagram, TikTok or Facebook"), msg("Products that look good in a photo or a short film."), msg("You need regular posts or paid ads.")],
  [msg("Companies, such as cafés and offices"), msg("Larger orders that come back every month."), msg("They expect a lower price and often pay later.")],
];

export default async function FindPage() {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const head = <><PageHead title={t("Find a product")}
    lead={t("What you could sell next, where to buy it, where to sell it and who would buy it.")} /></>;
  const report = await attempt<{ products: { sku: string; label: string }[] }>(`/stores/${store.id}/profit?days=30`);
  if (report instanceof GatewayError) return <>{head}<Problem error={report} /></>;
  const sellers = report.products.slice(0, 4).map(row => row.label || row.sku);
  return <>{head}<div className="stack" key={store.id}>
    <HowTo page="find" />
    {store.capabilities.ai && <Suggest store={store.id} />}
    <LookUp sellers={sellers} />
    {!store.capabilities.ai && <p className="note">{t("With AI you also get ready ideas from your own sales: the product, its buyers and where to sell it.")} <Link href="/ai">{t("Connect AI")}</Link></p>}
    <section aria-labelledby="places-h"><h2 id="places-h">{t("Where can you sell it?")}</h2>
      <div className="table-wrap"><table>
        <thead><tr><th>{t("Place")}</th><th>{t("Good for")}</th><th>{t("Watch out")}</th></tr></thead>
        <tbody>{PLACES.map(([name, good, bad]) => <tr key={name}><td><strong>{t(name)}</strong></td><td>{t(good)}</td><td>{t(bad)}</td></tr>)}</tbody>
      </table></div></section>
  </div></>;
}
