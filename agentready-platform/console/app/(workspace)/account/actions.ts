"use server";

import { request } from "@/lib/api";
import { msg } from "@/lib/i18n";

export const changePassword = async (current: string, next: string) =>
  request<{ status: string }>("/account/password", "POST", { current, new: next }, msg("Use 12 to 256 characters, with at least 5 different ones."));
