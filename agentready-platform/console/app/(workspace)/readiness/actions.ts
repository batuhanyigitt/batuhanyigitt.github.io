"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import type { Explanation } from "@/components/explain";
import { request, type Result } from "@/lib/api";
import { gateway, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT } from "@/lib/locale";

export type FormState = { error: string | null; message: string | null; domain?: string; authorizedBy?: string };

async function send(path: string, init: RequestInit): Promise<Response | null> {
  try {
    return await gateway(path, { ...init, signal: AbortSignal.timeout(90_000) });
  } catch {
    return null;
  }
}

async function messageOf(response: Response | null, fallback: string): Promise<string> {
  const t = await getT();
  if (!response) return t("The platform did not answer in time. Try again.");
  const body = (await response.json().catch(() => null)) as { message?: string } | null;
  return body?.message ? t(body.message) : fallback;
}

/** One click: remembers the shop and who allowed the check, and reads it at once. */
export async function checkShop(_previous: FormState, form: FormData): Promise<FormState> {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return { error: t("Choose a store first."), message: null };
  const domain = String(form.get("domain") ?? "").trim().replace(/^https?:\/\//i, "").replace(/\/.*$/, "");
  const authorizedBy = String(form.get("authorized_by") ?? "").trim();
  if (form.has("domain")) {
    const allowed = await send(`/stores/${store.id}/readiness/authorization`, { method: "POST",
      body: JSON.stringify({ domain, authorized_by: authorizedBy, confirmed: form.get("confirmed") === "on" }) });
    if (allowed?.status === 401) redirect("/login?expired=1");
    if (!allowed?.ok) return { error: await messageOf(allowed, t("Check the address, for example: myshop.com. A shop on your own computer cannot be checked.")), message: null, domain, authorizedBy };
  }
  const response = await send(`/stores/${store.id}/readiness/scan`, { method: "POST" });
  if (response?.status === 401) redirect("/login?expired=1");
  revalidatePath("/readiness");
  if (!response?.ok) return { error: await messageOf(response, t("The check could not run.")), message: null, domain, authorizedBy };
  return { error: null, message: t("Checked just now.") };
}

export async function revoke(): Promise<void> {
  const { store } = await workspace();
  if (store?.role === "owner") await send(`/stores/${store.id}/readiness/authorization`, { method: "DELETE" });
  revalidatePath("/readiness");
}

type Brief = {
  source: string;
  checked: string;
  threshold: string | null;
  bundles: { base: string; extra: string; currency: string; total: string; addon: string; excess: string }[];
  products: { name: string; price: string; gap: string | null }[];
  findings: { url: string | null; quote: string | null; status: string; topic: string; evidence: string | null; question: string; suggestion: string }[];
};
type ProspectState = { error?: string; brief?: Brief; url?: string };

export async function prospect(_previous: ProspectState, form: FormData): Promise<ProspectState> {
  const t = await getT();
  const { store } = await workspace();
  if (store?.role !== "owner") return { error: t("Only an owner can review a prospect.") };
  const url = String(form.get("url") ?? "").trim();
  const response = await send(`/stores/${store.id}/prospect`, {
    method: "POST", body: JSON.stringify({ url }),
  });
  if (response?.status === 401) redirect("/login?expired=1");
  if (!response?.ok) return { url, error: await messageOf(response, t("Check the public HTTPS address and try again.")) };
  return { url, brief: await response.json() };
}

export type Automation = {
  watch: { active?: boolean; source?: string; status?: string; next?: number; previous?: Brief; latest?: Brief };
  shopper: { checked?: string; markets?: { market: string; checks: Record<string, boolean> }[] };
};

type Operation = { error?: string; message?: string; calculated?: boolean };

export async function schedule(_previous: Operation, form: FormData): Promise<Operation> {
  const t = await getT();
  const { store } = await workspace();
  if (store?.role !== "owner" || String(store.id) !== form.get("store")) return { error: t("Reopen your store.") };
  const pause = form.get("mode") === "pause";
  const response = await send(`/stores/${store.id}/watch`, pause ? { method: "DELETE" } :
    { method: "PUT", body: JSON.stringify({ url: String(form.get("url") ?? "") }) });
  if (!response?.ok) return { error: await messageOf(response, t("Could not update the schedule.")) };
  revalidatePath("/analyzer");
  return { message: pause ? t("Monitoring paused.") : t("Schedule saved. Refresh in a minute for the first snapshot.") };
}

type OrderDetail = {
  order_id: string; net_revenue: number; expenses: number; contribution: number; margin_percent: string | null;
  order_total: number; order_date: string;
  cost_basis: { qty: number; net_sales: number; goods_cost: number; variation_id: string | null; line_id: string; sku: string; cost_source: string; cost_valid_from: string; unit_cost_at_sale: number }[];
  breakdown: Record<string, number>;
  ledger: { refund_id: string; line_id: string; occurred_at: string; condition: string; qty: number;
    product_amount: number; shipping_amount: number; extra_cost: number; recovered_cost: number }[];
};
type CostPreview = {
  calculatedAt?: string;
  error?: string;
  report?: { quality: { coverage_percent: string | null; valid_orders: number; rejected_orders: number;
    incomplete_orders: number; fixes: { code: string; order_id: string; line: number }[] };
    next_offset: number | null; contribution: number | null; pending_count: number; pending_orders: string[]; review: { reason: string; order_id: string }[];
    orders: OrderDetail[]; accepted_orders: number; review_orders: number; next_order_offset: number | null;
    labels?: Record<string, string>; missing_costs?: { sku: string; label: string; sold: number }[];
    days?: number; more_orders?: boolean };
};

export async function inspectCampaign(storeId: number, data: string): Promise<CostPreview> {
  const t = await getT();
  const { store } = await workspace();
  if (store?.role !== "owner" || store.id !== storeId || store.currency !== "PLN")
    return { error: t("Select a PLN store you own.") };
  if (typeof data !== "string" || !data.trim()) return { error: t("Empty file. Choose a CSV with orders.") };
  if (data.length > 250000 || !data.replace(/^\uFEFF/, "").startsWith("order_id,line_id,"))
    return { error: t("Check the CSV header against the sample and stay under 250 KB.") };
  const response = await send(`/stores/${store.id}/insights/v1/contribution/csv?limit=100`, {
    method: "POST", body: JSON.stringify({ data }),
  });
  if (response?.status === 401) redirect("/login?expired=1");
  if (!response?.ok) return { error: await messageOf(response, t("Check the CSV and try again.")) };
  const report: NonNullable<CostPreview["report"]> = await response.json();
  if (report.accepted_orders + report.review_orders > 100)
    return { error: t("Split the file into batches of up to 100 orders.") };
  return { report };
}

async function ownStore(storeId: number) {
  const { store } = await workspace();
  return store?.role === "owner" && store.id === storeId && store.currency === "PLN" ? store : null;
}

export type ConnectorStatus = { error?: string; key_created_at?: string | null; last_used_at?: string | null;
  orders?: number; first_order?: string | null; last_order?: string | null; last_received?: string | null };

export async function connectorStatus(storeId: number): Promise<ConnectorStatus> {
  const t = await getT();
  if (!await ownStore(storeId)) return { error: t("Select a PLN store you own.") };
  const response = await send(`/stores/${storeId}/connector`, { method: "GET" });
  if (response?.status === 401) redirect("/login?expired=1");
  if (!response?.ok) return { error: await messageOf(response, t("Could not check the store connection.")) };
  return response.json();
}

export async function createConnectorKey(storeId: number): Promise<{ error?: string; key?: string; url?: string; code?: string | null }> {
  const t = await getT();
  if (!await ownStore(storeId)) return { error: t("Select a PLN store you own.") };
  const response = await send(`/stores/${storeId}/connector/key`, { method: "POST" });
  if (response?.status === 401) redirect("/login?expired=1");
  if (!response?.ok) return { error: await messageOf(response, t("Could not create a key. Try again.")) };
  return response.json();
}

export async function removeConnection(storeId: number, what: "key" | "orders"): Promise<{ error?: string }> {
  const t = await getT();
  if (!await ownStore(storeId)) return { error: t("Select a PLN store you own.") };
  const path = what === "key" ? "/connector/key" : "/insights/v1/orders";
  const response = await send(`/stores/${storeId}${path}`, { method: "DELETE" });
  if (response?.status === 401) redirect("/login?expired=1");
  return response?.ok ? {} : { error: await messageOf(response, t("Nothing was deleted. Try again.")) };
}

export type OrderCosts = { carrier: number; packaging: number; payment_bps: number };
export type SavedCosts = { order_costs: OrderCosts; products: { sku: string; label: string; unit_cost: number; valid_from: string }[] };
export type CostChanges = { order_costs?: OrderCosts; products?: Record<string, number | null>;
  labels?: Record<string, string>; correct_past?: boolean };

export async function saveCosts(storeId: number, changes: CostChanges): Promise<{ error?: string; changed?: number }> {
  const t = await getT();
  if (!await ownStore(storeId)) return { error: t("Select a PLN store you own.") };
  const response = await send(`/stores/${storeId}/costs`, { method: "PUT", body: JSON.stringify(changes) });
  if (response?.status === 401) redirect("/login?expired=1");
  if (response?.status === 422) return { error: t("Check the costs. Use amounts above 0 PLN.") };
  if (!response?.ok) return { error: await messageOf(response, t("The costs were not saved. Try again.")) };
  return response.json();
}

export async function reportStoreOrders(storeId: number, days: number, changes: CostChanges): Promise<CostPreview> {
  const saved = await saveCosts(storeId, changes);
  return saved.error ? { error: saved.error } : readStoreOrders(storeId, days);
}

/** The latest orders with their costs, as they are saved now. */
export async function readStoreOrders(storeId: number, days: number): Promise<CostPreview> {
  const t = await getT();
  if (!await ownStore(storeId)) return { error: t("Select a PLN store you own.") };
  const response = await send(`/stores/${storeId}/insights/v1/orders/report`, {
    method: "POST", body: JSON.stringify({ days }),
  });
  if (response?.status === 401) redirect("/login?expired=1");
  if (!response?.ok) return { error: await messageOf(response, t("Could not read the store orders. Try again.")) };
  return { report: await response.json() };
}

export type PlannedCoupon = { kind: "percent" | "fixed" | "fixed_product"; value: number };
export type CampaignPlan = { scenario: "coupons" | "shipping"; sku: string | null; coupons: PlannedCoupon[]; sequential: boolean;
  vat_bps: number; threshold: number; alternative_threshold: number; fee: number;
  orders: { order_id: string; shipping: number; refunded_shipping: number; expenses: number;
    costs: { goods: number; carrier: number; packaging: number; payment: number };
    lines: { line_id: string; sku: string; qty: number; net_sales: number; refunded: number }[] }[] };
/** Where the money goes, one cost at a time. The parts add up to the profit. */
export type Steps = Record<"sales" | "shipping" | "refunds" | "goods" | "carrier" | "packaging" | "payment" | "other" | "profit", number>;
export type StepPair = { before: Steps; after: Steps };
export type CampaignRow = { order_id: string; sales: number; recorded: number; expenses: number; shipping: number; refunded: number;
  current: number; alternative: number; first?: number; second?: number; shown?: number; alternative_shipping?: number;
  steps?: StepPair };
export type CampaignResult = { count: number; change: number; losses: number; alternative_change: number;
  extra_orders_percent: number | null; steps: StepPair | null; risks: CampaignRow[] };

export async function compareCampaign(storeId: number, plan: CampaignPlan): Promise<{ error?: string; result?: CampaignResult }> {
  const t = await getT();
  if (!await ownStore(storeId)) return { error: t("Select a PLN store you own.") };
  const response = await send(`/stores/${storeId}/insights/v1/campaign/compare`, { method: "POST", body: JSON.stringify(plan) });
  if (response?.status === 401) redirect("/login?expired=1");
  if (response?.status === 422) return { error: t("Check the coupon amounts. A percentage cannot exceed 100.") };
  if (!response?.ok) return { error: await messageOf(response, t("Could not compare the campaign. Try again.")) };
  return { result: await response.json() };
}

/** AI words for the result above. The gateway calculates it again and sends only totals and product names. */
export async function explainCampaign(storeId: number, plan: CampaignPlan) {
  const { locale } = await getT();
  return request<Explanation>(`/stores/${storeId}/ai/campaign`, "POST", { plan, language: locale },
    msg("Check the coupon amounts. A percentage cannot exceed 100."));
}

export type DiscountLimit = { sku: string | null; orders: number; sold: number; sales: number; losing_today: number;
  margin_percent: number | null; on_target: number | null; no_new_loss: number | null; safe: number | null };
export type DiscountLimits = { target_percent: number; all: DiscountLimit; products: DiscountLimit[]; more_products: number };

export async function findDiscountLimits(storeId: number, body: { orders: CampaignPlan["orders"]; target_percent: number;
  vat_bps: number }): Promise<{ error?: string; limits?: DiscountLimits }> {
  const t = await getT();
  if (!await ownStore(storeId)) return { error: t("Select a PLN store you own.") };
  const response = await send(`/stores/${storeId}/insights/v1/campaign/safe-discount`, { method: "POST", body: JSON.stringify(body) });
  if (response?.status === 401) redirect("/login?expired=1");
  if (response?.status === 422) return { error: t("Check the target margin and the VAT. Use 0 to 90% for the margin.") };
  if (!response?.ok) return { error: await messageOf(response, t("Could not calculate the discount limits. Try again.")) };
  return { limits: await response.json() };
}

export type CatalogReview = { day: string | null; observed_days: number; missing: number;
  items: { sku: string; label: string; price: number; campaign_price: number; lowest_seen: number | null;
    days_seen: number; stock: number | null; sold: number; stock_short: boolean; not_a_new_low: boolean }[] };

export async function checkCatalog(storeId: number, body: { coupons: PlannedCoupon[]; sequential: boolean;
  price_vat_bps: number; sold: Record<string, number> }): Promise<{ error?: string; review?: CatalogReview }> {
  const t = await getT();
  if (!await ownStore(storeId)) return { error: t("Select a PLN store you own.") };
  const response = await send(`/stores/${storeId}/insights/v1/catalog/check`, { method: "POST", body: JSON.stringify(body) });
  if (response?.status === 401) redirect("/login?expired=1");
  if (!response?.ok) return { error: await messageOf(response, t("Could not check stock and prices.")) };
  return { review: await response.json() };
}

export async function forgetOpener(storeId: number, wpUser: number): Promise<Result<unknown>> {
  const result = await request(`/stores/${storeId}/openers/${wpUser}`, "DELETE");
  revalidatePath("/connection");
  return result;
}
