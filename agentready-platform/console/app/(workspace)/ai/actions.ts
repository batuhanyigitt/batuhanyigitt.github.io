"use server";

import { revalidatePath } from "next/cache";
import { request, type Result } from "@/lib/api";
import { msg } from "@/lib/i18n";

type KeyInput = { provider: string; key: string; base_url: string };

export const listModels = async (store: number, body: KeyInput) => request<{ models: string[] }>(`/stores/${store}/ai/models`, "POST", body);

export async function saveAiKey(store: number, body: KeyInput & { model: string }): Promise<Result<{ status: string }>> {
  const result = await request<{ status: string }>(`/stores/${store}/ai`, "PUT", body, msg("Check the provider, the key and the name of the model."));
  revalidatePath("/", "layout");
  return result;
}

export async function removeAiKey(store: number): Promise<Result<{ status: string }>> {
  const result = await request<{ status: string }>(`/stores/${store}/ai`, "DELETE");
  revalidatePath("/", "layout");
  return result;
}

export async function testAi(store: number): Promise<Result<{ status: string }>> {
  const result = await request<{ status: string }>(`/stores/${store}/ai/test`, "POST");
  revalidatePath("/ai");
  return result;
}
