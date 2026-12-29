import type { Me, Store } from "./gateway";
import { msg } from "./i18n.ts";

/** The six parts of the panel, each with its own colour, and the settings. */
export type AreaId = "orders" | "money" | "books" | "sell" | "check" | "ai" | "settings";
export type PageLink = { href: string; label: string; text: string; count?: "reviews" | "messages" };
export type Area = { id: AreaId; label: string; pages: PageLink[] };

type Rule = PageLink & { on: boolean };

/** Every page that this store has and this role may open, in one place: the menu, the tabs, the search and the home page read it. */
export function areasOf(me: Me, store: Store | null): Area[] {
  const role = store?.role;
  const owner = role === "owner";
  const operations = owner || role === "operator";
  const orders = !!store?.capabilities.orders;
  const pln = owner && store?.currency === "PLN";
  const test = store?.kind === "test";
  const plan = me.organizations.find((org) => org.id === store?.organization_id)?.plan.state ?? "none";
  const all: { id: AreaId; label: string; pages: Rule[] }[] = [
    { id: "orders", label: msg("Orders and messages"), pages: [
      { on: operations && orders, href: "/orders", label: msg("Orders"), text: msg("Every order, with its name and address checked.") },
      { on: operations && orders, href: "/reviews", label: msg("Waiting for you"), text: msg("Unusual orders. Send them or cancel them."), count: "reviews" },
      { on: orders, href: "/messages", label: msg("Messages"), text: msg("What customers wrote, with a suggested answer."), count: "messages" },
    ] },
    { id: "money", label: msg("Money"), pages: [
      { on: pln, href: "/profit", label: msg("Profit"), text: msg("What stays with you after every cost.") },
      { on: pln, href: "/profit/months", label: msg("Months and forecast"), text: msg("The last year, and what the next months may bring.") },
      { on: pln, href: "/profit/sales", label: msg("Sales check"), text: msg("Products that sell better or worse than before.") },
      { on: pln, href: "/costs", label: msg("Costs and goal"), text: msg("Rent, ads and wages, and how much you want to earn.") },
      { on: pln, href: "/costs/orders", label: msg("Costs of an order"), text: msg("Goods, delivery, packaging and payment fees.") },
    ] },
    { id: "books", label: msg("Accounting"), pages: [
      { on: pln, href: "/books", label: msg("Income and costs"), text: msg("Each month on one sheet, down to what is left for you.") },
      { on: pln, href: "/books/cash", label: msg("Cash flow"), text: msg("Will the money in the bank be enough? Up to a year ahead.") },
      { on: pln, href: "/books/bills", label: msg("Bills"), text: msg("What you have to pay, and who has to pay you.") },
      { on: pln, href: "/books/taxes", label: msg("VAT and taxes"), text: msg("How much to put aside, and until when to pay it.") },
      { on: pln, href: "/books/figures", label: msg("Key figures"), text: msg("Break-even, margins and stock, in plain words.") },
      { on: pln, href: "/books/afford", label: msg("Can I afford it?"), text: msg("A new employee, a big purchase or a loan. Count first.") },
    ] },
    { id: "sell", label: msg("Sell more"), pages: [
      { on: owner && test, href: "/products", label: msg("Products and test orders"), text: msg("Change the products of the test shop and make orders.") },
      { on: pln, href: "/pricing", label: msg("Prices"), text: msg("The lowest price without a loss, for each product.") },
      { on: pln, href: "/pricing?view=stock", label: msg("Stock"), text: msg("What runs out soon and how much to order.") },
      { on: pln, href: "/campaigns/check", label: msg("Before a sale"), text: msg("Try a discount or a coupon before you start it.") },
      { on: pln, href: "/campaigns", label: msg("After a sale"), text: msg("Did the sale bring money, or only orders?") },
      { on: pln, href: "/grow", label: msg("Find a product"), text: msg("Ideas for new products, and where to buy them.") },
      { on: pln, href: "/grow/check", label: msg("Check a product"), text: msg("Is a new product worth it? Count before you buy.") },
      { on: pln, href: "/grow/together", label: msg("Sell together"), text: msg("Products that people buy in one basket.") },
      { on: pln, href: "/grow/ads", label: msg("Ad budget"), text: msg("The most an ad may cost for one sale.") },
    ] },
    { id: "check", label: msg("Try and check"), pages: [
      { on: owner, href: "/simulation", label: msg("Store simulation"), text: msg("Twelve situations: a good year, a bad year, a crisis.") },
      { on: owner, href: "/calculator", label: msg("Order profitability"), text: msg("Profit or loss, order by order.") },
      { on: owner, href: "/calculator/shipping", label: msg("Free shipping"), text: msg("From which amount can delivery be free?") },
      { on: owner, href: "/calculator/analysis", label: msg("30-day analysis"), text: msg("What changed last month, and what to do next.") },
      { on: operations, href: "/readiness", label: msg("Storefront readiness"), text: msg("Can buyers and AI assistants read your product page?") },
      { on: owner, href: "/analyzer", label: msg("Store analyzer"), text: msg("What any shop shows to the public. Yours, or another one.") },
    ] },
    { id: "ai", label: msg("AI assistant"), pages: [
      { on: pln, href: "/ask", label: msg("Your adviser"), text: msg("The next steps that bring money, and an answer to any question.") },
      { on: !!store, href: "/reply", label: msg("Reply to a customer"), text: msg("Paste a message and get an answer that follows your rules.") },
      { on: operations, href: "/writer", label: msg("Write a text"), text: msg("Product descriptions, posts and newsletters.") },
      { on: !!store?.capabilities.knowledge, href: "/knowledge", label: msg("Knowledge base"), text: msg("Ask about returns, delivery and your other shop rules.") },
    ] },
    { id: "settings", label: msg("Settings"), pages: [
      { on: me.organizations.some((org) => org.role === "owner"), href: "/stores", label: msg("Stores"), text: msg("Add a store, or open another one.") },
      { on: pln && !test, href: "/connection", label: msg("Shop connection"), text: msg("The WordPress plugin and its key.") },
      { on: owner, href: "/ai", label: msg("AI connection"), text: msg("The key of your AI provider.") },
      { on: owner, href: "/people", label: msg("People"), text: msg("Invite your team and choose what they may do.") },
      { on: owner && plan !== "none", href: "/plan", label: msg("Plan"), text: msg("What your plan includes, and how to change it.") },
      { on: true, href: "/account", label: msg("My account"), text: msg("Your password and your language.") },
      { on: operations, href: "/activity", label: msg("Activity"), text: msg("Who decided what, and when.") },
      { on: operations && orders, href: "/runs", label: msg("Runs and evaluations"), text: msg("Background jobs, for technical people.") },
    ] },
  ];
  return all.map(({ id, label, pages }) => ({ id, label, pages: pages.flatMap(({ on, ...page }) => on ? [page] : []) }))
    .filter((area) => area.pages.length > 0);
}

/** The page of an address: the longest one that it starts with, so /costs/orders is not /costs. */
export function here(areas: Area[], path: string, view: string | null): { area: Area; page: PageLink } | null {
  let best: { area: Area; page: PageLink } | null = null;
  for (const area of areas) for (const page of area.pages) {
    const [own, query] = page.href.split("?");
    if (path !== own && !path.startsWith(`${own}/`)) continue;
    const size = own.length + (query && query === `view=${view}` ? 100 : 0);
    if (query && size === own.length) continue;
    const [bestOwn, bestQuery] = best?.page.href.split("?") ?? [""];
    if (size > bestOwn.length + (bestQuery ? 100 : 0)) best = { area, page };
  }
  return best;
}

/** The same person always has the same colour. */
export const faceOf = (name: string): AreaId => (["orders", "money", "sell", "check", "ai"] as const)[[...name].reduce((sum, letter) => sum + letter.charCodeAt(0), 0) % 5];
