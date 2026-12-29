import type { Me } from "./gateway";
import { msg } from "./i18n";

export const PLAN_NAMES: Record<string, string> = { trial: msg("Free trial"),
  starter: "Starter", growth: "Growth", agency: "Agency" }; // i18n-ignore: names

export type Choice = { plan: string; shops: number; people: number;
  price: { amount: number; currency: string; interval: string; tax: string } | null };
export type PlanPage = { plan: string | null; state: "none" | "trial" | "active" | "late" | "ended"; until: string | null; shops: number;
  people: number; contact: string; subscribed: boolean; cards: boolean; choices: Choice[] };

/** How many more WooCommerce shops the plan has room for. null: as many as you like. */
export const roomFor = (org: Me["organizations"][number]) => org.plan.shops === null ? null
  : Math.max(0, org.plan.shops - org.stores.filter((store) => store.kind !== "test").length);

/** Whole days that are left, at least 1 while the plan still runs. */
export const daysLeft = (until: string, now: number) => Math.max(1, Math.ceil((Date.parse(until) - now) / 86_400_000));

export const price = (locale: string, amount: number, currency: string) => new Intl.NumberFormat(locale === "pl" ? "pl-PL" : "en-GB",
  { style: "currency", currency, minimumFractionDigits: amount % 100 ? 2 : 0 }).format(amount / 100);
