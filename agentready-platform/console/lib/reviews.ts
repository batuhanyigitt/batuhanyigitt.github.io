import { msg } from "./i18n";

/** Why the rules stopped an order: a short name, and what to look at. */
export const FLAGS: Record<string, { name: string; look: string }> = {
  HIGH_VALUE: { name: msg("High amount"), look: msg("The order costs more than usual. Look at the products and at the customer. One high amount alone is mostly fine.") },
  COUNTRY_MISMATCH: { name: msg("Paid in one country, sent to another"), look: msg("Often a gift or somebody living abroad. Read the note. If it says nothing, ask the customer.") },
  BULK_QUANTITY: { name: msg("Many pieces of one product"), look: msg("Often a company, a school or an event. Read the note, and check that you have enough stock.") },
  TOTAL_MISMATCH: { name: msg("The total does not add up"), look: msg("Products, delivery and VAT give another amount than the order. Do not send it. Tell the person who looks after the shop.") },
  UNKNOWN_STATUS: { name: msg("Unknown order status"), look: msg("A plugin gave the order a status that we do not know. Check in WooCommerce whether it is paid.") },
  ADDRESS_CHECK: { name: msg("Address looks wrong"), look: msg("A parcel with this address may never arrive. Compare it with a map, and ask the customer before you send anything.") },
  NAME_CHECK: { name: msg("Name looks invented"), look: msg("The name looks typed at random. Ask the customer before you send anything.") },
  MANUAL_STOP: { name: msg("Stopped by a person"), look: msg("Somebody from your team stopped this order.") },
  UNSUPPORTED_CURRENCY: { name: msg("Unusual currency"), look: msg("There is no limit set for this currency. Check the amount yourself.") },
};

/** What exactly is wrong with an address. The rules send only these words, never the address itself. */
export const ADDRESS: Record<string, string> = {
  address_missing: msg("A part of the address is empty."), postcode_format: msg("The postcode is not written the way this country writes it."),
  postcode_unknown: msg("This postcode does not exist."), town_unknown: msg("There is no such town in this country."),
  town_postcode: msg("The postcode belongs to another town."), no_house_number: msg("The house number is missing."),
  street_random: msg("The street looks typed at random."),
};

/** The checks in the order a person would make them, with the sentence for a check that found nothing. */
export const CHECKS: Record<string, string> = {
  NAME_CHECK: msg("The name looks like a real name."), ADDRESS_CHECK: msg("The postcode, the town and the street fit together."),
  COUNTRY_MISMATCH: msg("Paid and sent in the same country."), HIGH_VALUE: msg("The amount is usual for an order."),
  BULK_QUANTITY: msg("The number of pieces is usual."), TOTAL_MISMATCH: msg("Products, delivery and VAT add up to the total."),
};

export type OrderState = { text: string; tone?: "good" | "warn" | "bad" };
const ROUTES: Record<string, OrderState> = {
  fulfil: { text: msg("Ready to ship"), tone: "good" }, hold: { text: msg("Waits for your decision"), tone: "warn" },
  review: { text: msg("Waits for your decision"), tone: "warn" }, await_payment: { text: msg("Awaiting payment") },
  payment_failed: { text: msg("Payment failed"), tone: "bad" }, ignore: { text: msg("Ignored") },
};
/** An order that is finished says how it ended, with the same word as WooCommerce. */
const ENDS: Record<string, OrderState> = {
  completed: { text: msg("Sent"), tone: "good" }, cancelled: { text: msg("Cancelled"), tone: "bad" }, refunded: { text: msg("Refunded") },
};
type Routed = { route: string | null; status: string; review: { id: number; status: "pending" | "approved" | "rejected" } | null };

/** The customer is still waiting for the parcel. */
export const isOpen = (order: Routed) => ["processing", "on-hold", "pending"].includes(order.status);
export const waits = (order: Routed) => isOpen(order) && order.review?.status === "pending";
/** An order that we stopped is "on hold" in WooCommerce too. That does not mean that nobody paid. */
export function orderState(order: Routed): OrderState {
  if (waits(order)) return ROUTES.hold;
  if (isOpen(order) && order.review?.status === "rejected") return { text: msg("Rejected, being cancelled"), tone: "bad" };
  if (ENDS[order.status]) return ENDS[order.status];
  return ROUTES[order.route ?? ""] ?? { text: order.status };
}

/** Decisions that somebody made in WooCommerce. They count here too, and carry one of these reasons. */
export const FROM_SHOP = "WooCommerce"; // i18n-ignore: a name
export const SHOP_REASONS = [msg("The order was opened again in WooCommerce."), msg("The order was cancelled in WooCommerce."),
  msg("The order was refunded in WooCommerce."), msg("The order was sent on in WooCommerce.")];

/** The status of an order in the words that WooCommerce shows. */
export const SHOP_STATUS: Record<string, string> = { processing: msg("Processing"), completed: msg("Completed"), "on-hold": msg("On hold"), pending: msg("Pending payment"),
  cancelled: msg("Cancelled"), refunded: msg("Refunded"), failed: msg("Failed") };

export const ACTIONS: Record<string, { name: string; tone: "good" | "warn" | "bad" }> = {
  approve: { name: msg("Approve"), tone: "good" },
  request_info: { name: msg("Ask the customer"), tone: "warn" },
  hold: { name: msg("Wait, contact the customer"), tone: "bad" },
  escalate: { name: msg("Technical problem"), tone: "bad" },
};

/** Sentences of the suggestion that works without AI. A hosted model writes its own. */
export const REASONS = [
  msg("The order data does not add up. This is a technical problem."), msg("Two warning signs came together. Contact the customer first."),
  msg("The note speaks to the reviewer or to the system, not to the shop."), msg("The note explains the foreign address."),
  msg("The note explains the large number of pieces."), msg("The amount is high, but everything else fits together."),
  msg("The note gives no clear reason. Read it before you write to the customer."), msg("Nothing explains this yet. Ask the customer."),
  msg("The address does not look right. Ask the customer first."), msg("The name does not look real. Ask the customer first."),
];

const URGENCY: Record<string, number> = { hold: 0, escalate: 1, request_info: 2, approve: 3 };
/** Paid orders with the highest risk first, then the oldest. */
export const byUrgency = <T extends { paid?: boolean; suggested_action: string | null; review_id: number }>(a: T, b: T) =>
  Number(b.paid ?? false) - Number(a.paid ?? false) || (URGENCY[a.suggested_action ?? ""] ?? 2) - (URGENCY[b.suggested_action ?? ""] ?? 2) || a.review_id - b.review_id;
