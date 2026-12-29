"use server";

import { revalidatePath } from "next/cache";
import { request, type Result } from "@/lib/api";
import { msg } from "@/lib/i18n";

export type Counted = { kind: string; result: Record<string, string | number | null> };
export type Save = { kind: "bill" | "money_to_receive" | "monthly_cost" | "goal"; name: string; category: string; amount_without_vat: number; vat_percent: number; bill_date: string; pay_by: string };
export type Answer = { answer: string; calculated: Counted[]; save: Save | null };
export type Turn = Answer & { question: string };

export const askShop = async (store: number, question: string, earlier: Turn[]) =>
  request<Answer>(`/stores/${store}/ai/ask`, "POST", { question, earlier: earlier.slice(-4).map(turn => ({ question: turn.question, answer: turn.answer })) },
    msg("Ask a question of 3 to 3,000 characters."));

/** What the adviser prepared and the owner accepted: a monthly cost or the goal. A bill has its own form. */
export async function keep(store: number, save: Save, today: string): Promise<Result<unknown>> {
  const amount = Math.round(save.amount_without_vat * 100);
  const result = save.kind === "goal" ? await request(`/stores/${store}/goal`, "PUT", { goal: amount })
    : await request(`/stores/${store}/expenses`, "POST", { name: save.name || msg("Cost"), category: save.category === "goods" ? "other" : save.category, amount, vat: save.vat_percent,
      monthly: true, starts: /^\d{4}-\d{2}-\d{2}$/.test(save.bill_date) ? save.bill_date : today }, msg("Check the name, the amount and the date."));
  revalidatePath("/", "layout");
  return result;
}
