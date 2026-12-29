"use server";

import { revalidatePath } from "next/cache";
import { request, type Result } from "@/lib/api";
import { msg } from "@/lib/i18n";
import { getT } from "@/lib/locale";

export type Draft = { language: string; topic: string; urgent: boolean; summary: string; reply: string; missing: string;
  sent: string; sources: Record<string, string> };

export const draftReply = async (store: number, message: string) =>
  request<Draft>(`/stores/${store}/ai/reply`, "POST", { message, language: (await getT()).locale }, msg("Paste a message of 5 to 5,000 characters."));

export async function saveRules(store: number, body: string): Promise<Result<{ status: string }>> {
  const result = await request<{ status: string }>(`/stores/${store}/rules`, "PUT", { body }, msg("The rules can have 20,000 characters."));
  revalidatePath("/reply");
  return result;
}
