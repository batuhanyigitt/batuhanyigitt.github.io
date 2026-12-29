"use server";

import { revalidatePath } from "next/cache";
import { request } from "@/lib/api";
import { workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT } from "@/lib/locale";
import type { Row } from "@/lib/table";

export async function saveFile(store: number, file: { name: string; vat: number; goods_percent: number | null; left_out: number; rows: Row[] }) {
  const t = await getT();
  if ((await workspace()).store?.id !== store) return { error: t("Reopen your store.") };
  const result = await request<{ rows: number; orders: number }>(`/stores/${store}/numbers/file`, "PUT", file, msg("The file was not saved. Check the columns and the purchase price."));
  revalidatePath("/calculator", "layout");
  return result;
}

export async function deleteFile(store: number) {
  const t = await getT();
  if ((await workspace()).store?.id !== store) return { error: t("Reopen your store.") };
  const result = await request<{ status: string }>(`/stores/${store}/numbers/file`, "DELETE");
  revalidatePath("/calculator", "layout");
  return result;
}
