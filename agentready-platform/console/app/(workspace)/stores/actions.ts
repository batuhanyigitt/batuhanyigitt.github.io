"use server";

import { revalidatePath } from "next/cache";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { request } from "@/lib/api";
import { secureCookies, STORE_COOKIE } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT } from "@/lib/locale";

export type StoreState = { error?: string; message?: string; name?: string; domain?: string };

async function choose(store: number) {
  (await cookies()).set(STORE_COOKIE, String(store), { httpOnly: true, sameSite: "lax", secure: secureCookies(),
    path: "/", maxAge: 60 * 60 * 24 * 365 });
}

export async function addStore(_previous: StoreState, form: FormData): Promise<StoreState> {
  const name = String(form.get("name") ?? "").trim();
  const kind = form.get("kind") === "woocommerce" ? "woocommerce" : "test";
  const domain = kind === "woocommerce" ? String(form.get("domain") ?? "").trim() : "";
  const sample = kind === "test" ? String(form.get("sample") ?? "") || null : null;
  const result = await request<{ store_id: number }>(`/organizations/${Number(form.get("organization"))}/stores`, "POST",
    { name, kind, domain, sample, language: (await getT()).locale }, msg("Check the name and the address of the store."));
  if (!result.data) return { error: result.error, name, domain };
  await choose(result.data.store_id);
  revalidatePath("/", "layout");
  redirect(kind === "test" ? "/" : "/connection");
}

export async function changeStore(store: number, _previous: StoreState, form: FormData): Promise<StoreState> {
  const name = String(form.get("name") ?? "").trim();
  const domain = String(form.get("domain") ?? "").trim();
  const result = await request(`/stores/${store}`, "PATCH", { name, domain }, msg("Check the name and the address of the store."));
  if (result.error) return { error: result.error, name, domain };
  revalidatePath("/", "layout");
  return { name, domain };
}

/** Opens the finished example, and makes it the first time. */
export async function openExample(organization: number): Promise<{ error?: string }> {
  const result = await request<{ store_id: number }>(`/organizations/${organization}/example`, "POST", { language: (await getT()).locale });
  if (!result.data) return { error: result.error };
  await choose(result.data.store_id);
  revalidatePath("/", "layout");
  redirect("/");
}

export async function deleteStore(store: number): Promise<StoreState> {
  const result = await request(`/stores/${store}`, "DELETE");
  revalidatePath("/", "layout");
  return { error: result.error };
}

export async function openStore(store: number): Promise<void> {
  await choose(store);
  revalidatePath("/", "layout");
  redirect("/");
}
