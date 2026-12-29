"use server";

import { request } from "@/lib/api";
import { msg } from "@/lib/i18n";

export type TextRequest = { kind: string; product: string; details: string; language: string; tone: string };

export const writeText = async (store: number, body: TextRequest) =>
  request<{ title: string; text: string }>(`/stores/${store}/ai/write`, "POST", body, msg("Write a product name of 2 to 200 characters."));
