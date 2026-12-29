"use server";

import type { Explanation } from "@/components/explain";
import { request } from "@/lib/api";
import { getT } from "@/lib/locale";

export const explainProfit = async (store: number, days: number) =>
  request<Explanation>(`/stores/${store}/ai/profit`, "POST", { days, language: (await getT()).locale });
