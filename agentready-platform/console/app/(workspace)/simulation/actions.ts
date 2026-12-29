"use server";

import { revalidatePath } from "next/cache";
import { request, type Result } from "@/lib/api";
import { workspace } from "@/lib/gateway";
import { getT } from "@/lib/locale";
import type { Plan } from "@/lib/simulation";

/** The costs of a month become real costs of the shop, so every page counts them. */
export async function addCosts(store: number, ads: number, fixed: number, wages: number) {
  const t = await getT();
  if ((await workspace()).store?.id !== store) return { error: t("Reopen your store.") };
  const starts = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Warsaw" }).format(new Date()).slice(0, 8) + "01";
  let result: Result<{ id: number }> = {};
  for (const [name, category, amount] of [[t("Ads"), "ads", ads], [t("Rent, software and other"), "rent", fixed], [t("Wages"), "people", wages]] as const) {
    if (amount > 0 && !result.error) result = await request<{ id: number }>(`/stores/${store}/expenses`, "POST", { name, category, amount: Math.round(amount), monthly: true, starts });
  }
  revalidatePath("/", "layout");
  return result;
}

/** Remembers what the owner typed, for the next visit. */
export async function saveNumbers(store: number, cash: number, estimate: Plan | null) {
  const t = await getT();
  if ((await workspace()).store?.id !== store) return { error: t("Reopen your store.") };
  return request<{ status: string }>(`/stores/${store}/numbers/simulation`, "PUT", { cash: Math.round(cash), ...(estimate ? { estimate } : {}) });
}
