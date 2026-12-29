"use server";

import { revalidatePath } from "next/cache";
import { request, type Result } from "@/lib/api";
import { msg } from "@/lib/i18n";

export type NewExpense = { name: string; category: string; amount: number; vat: number; monthly: boolean; starts: string };

async function change<T>(path: string, method: string, body?: unknown): Promise<Result<T>> {
  const result = await request<T>(path, method, body, msg("Check the name, the amount and the date."));
  revalidatePath("/costs");
  return result;
}

export const addExpense = async (store: number, expense: NewExpense) => change<{ id: number }>(`/stores/${store}/expenses`, "POST", expense);
export const stopExpense = async (store: number, id: number) => change(`/stores/${store}/expenses/${id}/stop`, "POST");
export const deleteExpense = async (store: number, id: number) => change(`/stores/${store}/expenses/${id}`, "DELETE");
export const saveGoal = async (store: number, goal: number | null) => change(`/stores/${store}/goal`, "PUT", { goal });
