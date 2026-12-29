import Link from "next/link";
import { AreaIcon } from "@/components/icons";
import type { AreaId } from "@/lib/areas";
import type { Translate } from "@/lib/i18n";

export type Problem = { kind: string; count?: number; names?: string[]; amount?: number; days?: number };

function sentence({ kind, count = 0, names = [], amount = 0, days = 0 }: Problem, costs: string, t: Translate): [string, string, string] | null {
  const values = { names: names.join(", "), amount: t.money(amount), days };
  switch (kind) {
    case "messages": return [t.n(count, "{n} customer waits for your answer", "{n} customers wait for your answer") + ".", t("Open the messages"), "/messages"];
    case "reviews": return [t.n(count, "{n} order waits for your decision. Do not send it before.", "{n} orders wait for your decision. Do not send them before."), t("See these orders"), "/reviews"];
    case "losing_products": return [t.n(count, "{n} product loses money: {names}.", "{n} products lose money: {names}.", values)
      + " " + t("Together {amount} in 30 days.", values), t("See prices and earnings"), "/pricing"];
    case "losing_orders": return [t.n(count, "{n} order of the last 7 days lost {amount}.", "{n} orders of the last 7 days lost {amount} together.", values), t("See these orders"), "/profit?days=7#worst-h"];
    case "out_of_stock": return [t.n(count, "{n} product that sells well is sold out: {names}.", "{n} products that sell well are sold out: {names}.", values), t("See the stock"), "/pricing?view=stock"];
    case "stock_soon": return [t.n(count, "{n} product will sell out soon: {names}.", "{n} products will sell out soon: {names}.", values)
      + " " + t("The first one in about {days} days.", values), t("See the stock"), "/pricing?view=stock"];
    case "falling_sales": return [t.n(count, "{n} product sells less than before: {names}.", "{n} products sell less than before: {names}.", values), t("See what to do"), "/profit/sales"];
    case "goal": return [days ? t("You are behind this month's goal. You need {amount} a day for the {days} days left.", values)
      : t("{amount} is missing to this month's goal, and the month ends today.", values), t("See the goal"), "/costs"];
    case "campaign": return [t("The campaign {names} left you with {amount} less than the days before it.", values), t("See the campaign"), "/campaigns"];
    case "missing_costs": return [t.n(count, "{n} order is not counted, because a product in it has no cost.", "{n} orders are not counted, because a product in them has no cost.")
      + " " + t("Missing: {products}.", { products: values.names }), t("Enter the costs"), costs];
    case "no_new_orders": return [t("No new order for {days} days. Check the connection with WordPress.", values), t("Check the connection"), "/connection"];
    default: return null;
  }
}

/** The colour of a line says which part of the panel solves it. */
const AREA: Record<string, AreaId> = { messages: "orders", reviews: "orders", losing_products: "sell", out_of_stock: "sell", stock_soon: "sell", campaign: "sell", no_new_orders: "settings" };

export function Attention({ items, costs, t }: { items: Problem[]; costs: string; t: Translate }) {
  return <section className="card stack" aria-labelledby="attention-h">
    <h2 id="attention-h">{t("To do now")}</h2>
    {items.length === 0 && <p>{t("Nothing right now. Prices, stock and orders look fine.")}</p>}
    {items.length > 0 && <ul className="actions">{items.map((item) => {
      const found = sentence(item, costs, t), area = AREA[item.kind] ?? "money";
      return found && <li key={item.kind + (item.names ?? []).join()} data-area={area}><Link href={found[2]}>
        <span className="chip"><AreaIcon id={item.kind === "messages" ? "message" : area} /></span><span><span className="says">{found[0]}</span><strong>{found[1]}</strong></span></Link></li>;
    })}</ul>}
  </section>;
}
