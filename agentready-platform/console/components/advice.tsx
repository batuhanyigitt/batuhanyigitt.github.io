import Link from "next/link";
import type { Translate } from "@/lib/i18n";
import { FORMS } from "@/lib/tax-forms";

export type Step = { kind: string; amount: number; per: "month" | "once" | "year" | null; urgent: boolean; names?: string[]; count?: number; days?: number; price?: number; new?: number;
  fewer?: number | null; loses?: boolean; on?: string; taxes?: string[]; form?: string };
export type Advice = { steps: Step[]; a_month: number; today: string; empty: boolean };

/** What to do, why, and the page where it is done. */
function words(step: Step, costs: string, t: Translate): { what: string; why: string; href: string } | null {
  const { count = 0, days = 0, price = 0 } = step;
  const names = (step.names ?? []).join(", "), day = step.on ? t.day(step.on) : "", amount = t.money(step.amount);
  switch (step.kind) {
    case "raise_price": return { what: t("Raise the price of {names} from {price} to {next}", { names, price: t.money(price), next: t.money(step.new ?? 0) }), href: "/pricing",
      why: step.loses ? t("Now it loses money.") : typeof step.fewer === "number" ? t("Even with {percent}% fewer buyers you earn the same as now.", { percent: step.fewer }) : t("Now it earns almost nothing.") };
    case "order_stock": return { what: count > 0 ? t.n(count, "Order {n} piece of {names}", "Order {n} pieces of {names}", { names }) : t("Order {names} again", { names }), href: "/pricing?view=stock",
      why: days > 0 ? t.n(days, "It is sold out in about {n} day. This is the profit that you would miss.", "It is sold out in about {n} days. This is the profit that you would miss.") : t("It is sold out, and buyers ask for it. You miss this profit.") };
    case "clear_stock": return { what: t("Sell off {names}", { names }), why: t("Nobody bought it for 30 days. This is the money that lies on the shelf."), href: "/pricing?view=stock" };
    case "delivery_gap": return { what: t("Raise the delivery fee, or the limit for free delivery"), why: t("Sending an order costs you {amount} more than the buyer pays.", { amount: t.money(price) }), href: "/calculator/shipping" };
    case "stop_campaign": return { what: t("Stop the sale {names}", { names }), why: t("So far it brought less than the same days before it."), href: "/campaigns" };
    case "falling_sales": return { what: t("Find out why {names} sells less", { names }), why: t("This profit is missing compared with the days before."), href: "/profit/sales" };
    case "collect": return { what: t("Ask for the money: {names}", { names }), why: t.n(days, "The payment is {n} day late.", "The payment is {n} days late."), href: "/books/bills" };
    case "pay_late": return { what: t("Pay {names}", { names }), why: t.n(days, "You are {n} day late with {amount}.", "You are {n} days late with {amount}.", { amount }), href: "/books/bills" };
    case "tax_due": return { what: t("Pay {taxes} by {day}", { taxes: (step.taxes ?? []).map(kind => ({ vat: t("VAT"), tax: t("Income tax"), zus: t("ZUS and health insurance") })[kind] ?? kind).join(", "), day }),
      why: t("About {amount}. Keep this money aside.", { amount }), href: "/books/taxes" };
    case "cash_short": return { what: step.amount < 0 ? t("On {day} you are short of {amount}", { day, amount: t.money(-step.amount) }) : t("On {day} only {amount} is left in the bank", { day, amount }),
      why: t("Bills and taxes come before the money of your orders."), href: "/books/cash" };
    case "say_cash": return { what: t("Type how much money is in the bank"), why: t("Then the panel warns you before it runs out."), href: "/books/cash" };
    case "tax_form": return { what: t("Ask your accountant about: {form}", { form: t(FORMS[step.form ?? ""] ?? "") }), why: t("With your numbers it would cost you less. You can usually change it until 20 February."), href: "/books/taxes" };
    case "missing_costs": return { what: t("Enter what you pay for {names}", { names }), why: t.n(count, "{n} order cannot be counted without it.", "{n} orders cannot be counted without it."), href: costs };
    default: return null;
  }
}

/** The next steps in the order of what they are worth. Counted by the panel, so it works without AI. */
export function AdviceList({ advice, costs, t }: { advice: Advice; costs: string; t: Translate }) {
  const per = { month: t("a month"), once: t("once"), year: t("a year") };
  return <ol className="advice">{advice.steps.map((step, index) => {
    const found = words(step, costs, t);
    return found && <li key={index}><Link href={found.href}><div><strong>{found.what}</strong><p>{found.why}</p></div>
      {step.per && <span className="worth">{t.money(step.amount)}<small>{per[step.per]}</small></span>}</Link></li>;
  })}</ol>;
}
