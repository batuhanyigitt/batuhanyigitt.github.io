"use server";

import { revalidatePath } from "next/cache";
import { request } from "@/lib/api";
import { validId } from "@/lib/format";
import { workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT } from "@/lib/locale";

export async function answer(id: string, text: string) {
  const t = await getT();
  const { store } = await workspace();
  if (!store || !validId(id)) return { error: t("Choose a store first.") };
  const result = await request<{ reply_sent: boolean }>(`/stores/${store.id}/tickets/${id}/reply`, "POST", { text }, msg("Write an answer of 2 to 5,000 characters."));
  revalidatePath("/", "layout"); // the number in the menu
  return result;
}

export async function addExamples() {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return { error: t("Choose a store first.") };
  const result = await request<{ added: number }>(`/stores/${store.id}/tickets/examples`, "POST");
  revalidatePath("/", "layout");
  return result;
}
