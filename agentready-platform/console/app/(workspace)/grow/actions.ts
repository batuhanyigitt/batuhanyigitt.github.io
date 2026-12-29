"use server";

import { revalidatePath } from "next/cache";
import { request } from "@/lib/api";
import { msg } from "@/lib/i18n";
import { getT } from "@/lib/locale";
import type { CheckResult, Find, ProductCheck } from "./types";

const fields = msg("Check the prices and percentages. The name, the purchase price and the selling price are needed.");

export async function findProducts(store: number, wish: string) {
  const { locale } = await getT();
  return request<{ ideas: Find[] }>(`/stores/${store}/ai/find-products`, "POST", { wish, language: locale }, msg("Write at most 300 characters."));
}

export const checkProduct = async (store: number, body: ProductCheck) => request<CheckResult>(`/stores/${store}/ideas/check`, "POST", body, fields);

export async function saveIdea(store: number, body: ProductCheck) {
  const result = await request<{ id: number }>(`/stores/${store}/ideas`, "POST", body, fields);
  revalidatePath("/grow/check");
  return result;
}

export async function deleteIdea(store: number, id: number) {
  const result = await request(`/stores/${store}/ideas/${id}`, "DELETE");
  revalidatePath("/grow/check");
  return result;
}
