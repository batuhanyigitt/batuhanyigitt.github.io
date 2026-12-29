import Link from "next/link";
import type { Store } from "@/lib/gateway";
import type { Translate } from "@/lib/i18n";

/** The books of a shop without orders are empty: the one thing to do is to get orders in. */
export function NoOrders({ store, t }: { store: Store; t: Translate }) {
  const test = store.kind === "test";
  return <section className="card stack"><h2>{t("No orders to calculate yet")}</h2>
    <p>{test ? t("Create test orders first. It takes one click.") : t("Connect your WooCommerce shop, enter the product costs, and the profit appears here.")}</p>
    <div className="row"><Link className="button" href={test ? "/products?view=orders" : "/connection"}>{test ? t("Create test orders") : t("Connect the shop")}</Link></div></section>;
}
