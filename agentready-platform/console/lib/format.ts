import { msg } from "./i18n";

export const ROLE_LABELS: Record<string, string> = {
  owner: msg("Owner"),
  operator: msg("Operator"),
  support_agent: msg("Support agent"),
};

/** What a customer message is about. */
export const TOPIC_LABELS: Record<string, string> = {
  delivery: msg("Delivery question"),
  return: msg("Return"),
  complaint: msg("Complaint"),
  payment: msg("Payment"),
  product: msg("Product question"),
  cancel: msg("Order to cancel"),
  other: msg("Other question"),
};

/** Only positive whole numbers that fit in a signed 64-bit id. */
export function validId(value: unknown): string | null {
  return typeof value === "string" && /^[1-9]\d{0,18}$/.test(value) && BigInt(value) <= BigInt("9223372036854775807")
    ? value
    : null;
}
