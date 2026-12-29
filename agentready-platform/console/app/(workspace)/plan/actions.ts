"use server";

import { request } from "@/lib/api";

export const pay = async (org: number, plan: string) => request<{ url: string }>(`/organizations/${org}/plan/checkout`, "POST", { plan });
export const managePayment = async (org: number) => request<{ url: string }>(`/organizations/${org}/plan/portal`, "POST");
