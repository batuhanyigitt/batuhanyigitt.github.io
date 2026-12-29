"use server";

import { revalidatePath } from "next/cache";
import { request, type Result } from "@/lib/api";
import { msg } from "@/lib/i18n";

export type NewCampaign = { name: string; kind: string; value: number; ad_spend: number; starts: string; ends: string };

async function change<T>(path: string, method: string, body?: unknown): Promise<Result<T>> {
  const result = await request<T>(path, method, body, msg("Check the discount and the dates. A campaign lasts 1 to 45 days."));
  revalidatePath("/campaigns");
  return result;
}

export const addCampaign = async (store: number, campaign: NewCampaign) => change<{ id: number }>(`/stores/${store}/campaigns`, "POST", campaign);
export const deleteCampaign = async (store: number, id: number) => change(`/stores/${store}/campaigns/${id}`, "DELETE");
export const simulateCampaign = async (store: number, id: number, extra: number) =>
  change<{ orders: number }>(`/stores/${store}/campaigns/${id}/simulate`, "POST", { extra_percent: extra });
