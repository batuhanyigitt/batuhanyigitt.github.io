"use server";

import { revalidatePath } from "next/cache";
import { request, type Result } from "@/lib/api";
import { msg } from "@/lib/i18n";

async function change<T>(path: string, method: string, body?: unknown): Promise<Result<T>> {
  const result = await request<T>(path, method, body, msg("Check the name and the e-mail address."));
  revalidatePath("/people");
  return result;
}

export const addPerson = async (org: number, person: { name: string; email: string; role: string; language: string }) =>
  change<{ id: number; token: string | null; mailed: boolean }>(`/organizations/${org}/people`, "POST", person);
export const changeRole = async (org: number, id: number, role: string) => change(`/organizations/${org}/people/${id}`, "PATCH", { role });
export const removePerson = async (org: number, id: number) => change(`/organizations/${org}/people/${id}`, "DELETE");
export const newPassword = async (org: number, id: number) => change<{ token: string }>(`/organizations/${org}/people/${id}/password`, "POST");
