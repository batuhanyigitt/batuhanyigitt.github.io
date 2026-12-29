"use server";

import { revalidatePath } from "next/cache";
import { request, type Result } from "@/lib/api";
import { msg } from "@/lib/i18n";
import { getT } from "@/lib/locale";

/** Prices are grosz: the shop price with VAT, the cost without VAT. */
export type Product = { sku: string; name: string; price: number; cost: number | null; stock: number | null; lowest: number | null };
export type OrderPlan = { count: number; days: number; coupon_percent: number; coupon_share: number; refund_share: number;
  fee: number; free_from: number | null };
export type Basket = { lines: { sku: string; qty: number }[]; coupon: { kind: "percent" | "fixed"; value: number } | null;
  fee: number; free_from: number | null };
export type Receipt = { order_id: string; before: number; discount: number; delivery: number; charged: number;
  /** Null when a product in the basket has no cost. */
  profit: number | null };

const checkFields = msg("Check the fields. Prices must be above zero.");

async function change<T>(path: string, method: string, body?: unknown): Promise<Result<T>> {
  const result = await request<T>(path, method, body, checkFields);
  revalidatePath("/products");
  return result;
}

export const saveProduct = async (store: number, product: Omit<Product, "sku"> & { sku: string | null }) =>
  change<{ saved: string[] }>(`/stores/${store}/test/products`, "POST", { products: [product] });

export const deleteProduct = async (store: number, sku: string) =>
  change(`/stores/${store}/test/products/${encodeURIComponent(sku)}`, "DELETE");

export const addSamples = async (store: number, kind: string) =>
  change<{ saved: string[] }>(`/stores/${store}/test/products/sample`, "POST", { kind, language: (await getT()).locale });

export const suggestProducts = async (store: number, description: string, count: number) =>
  change<{ saved: string[] }>(`/stores/${store}/test/products/ideas`, "POST", { description, count, language: (await getT()).locale });

export const createOrders = async (store: number, plan: OrderPlan) =>
  change<{ orders: number }>(`/stores/${store}/test/orders`, "POST", plan);

export const placeOrder = async (store: number, basket: Basket) =>
  change<Receipt>(`/stores/${store}/test/order`, "POST", basket);

export const deleteOrders = async (store: number) => change(`/stores/${store}/insights/v1/orders`, "DELETE");
