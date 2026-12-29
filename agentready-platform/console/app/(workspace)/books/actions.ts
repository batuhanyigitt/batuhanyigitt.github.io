"use server";

import { revalidatePath } from "next/cache";
import type { Explanation } from "@/components/explain";
import { request, type Result } from "@/lib/api";
import { msg } from "@/lib/i18n";
import { getT } from "@/lib/locale";

export type Settings = { cash: number | null; cash_on: string | null; payout_days: number; reserve: number; owner_pay: number; vat_payer: boolean; vat_every: "month" | "quarter";
  goods_vat: number; tax_form: "scale" | "flat" | "lump" | "company" | null; lump_permille: number; zus: number };
export type NewBill = { name: string; category: string; amount: number; vat: number; starts: string; due: string; paid: boolean };
export type Afford = { kind: "monthly" | "once" | "loan"; amount: number; answer: "yes" | "tight" | "no_profit" | "no_cash" | "profit_only" | "short_already"; result_now: number; result_after: number;
  more_orders: number | null; orders_now: number; back_in_months: number | null; loan: { instalment: number; total: number; cost: number } | null; known: boolean;
  low_now: number; low_now_on: string; low: number; low_on: string; reserve: number };

async function change<T>(path: string, method: string, body: unknown, wrong: string): Promise<Result<T>> {
  const result = await request<T>(path, method, body, wrong);
  revalidatePath("/books", "layout");
  return result;
}

export const saveSettings = async (store: number, values: Record<string, unknown>) =>
  change<Settings>(`/stores/${store}/accounting/settings`, "PUT", values, msg("Check the amounts."));
export const addBill = async (store: number, bill: NewBill) =>
  change<{ id: number }>(`/stores/${store}/bills`, "POST", bill, msg("Check the name, the amount and the dates. The day to pay cannot be before the date of the bill."));
export const markBill = async (store: number, id: number, paid: boolean) => change(`/stores/${store}/bills/${id}/paid`, "POST", { paid }, msg("The request did not succeed."));
export const deleteBill = async (store: number, id: number) => change(`/stores/${store}/bills/${id}`, "DELETE", undefined, msg("The request did not succeed."));

export async function canIAfford(store: number, kind: Afford["kind"], amount: number, percent: number, months: number): Promise<Result<Afford>> {
  const query = new URLSearchParams({ kind, amount: String(amount), percent: String(percent), months: String(months) });
  return request<Afford>(`/stores/${store}/accounting/afford?${query}`, "GET", undefined, msg("Check the amounts."));
}

export const explainBooks = async (store: number) => request<Explanation>(`/stores/${store}/ai/books`, "POST", { language: (await getT()).locale });
