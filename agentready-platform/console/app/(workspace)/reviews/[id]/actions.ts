"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { request, type Result } from "@/lib/api";
import { validId } from "@/lib/format";
import { gateway, workspace } from "@/lib/gateway";
import { getT } from "@/lib/locale";

export type DecisionState = { error: string | null; reason?: string };

/** Stops an order that no rule stopped. */
export async function stop(id: string, _previous: DecisionState, form: FormData): Promise<DecisionState> {
  const t = await getT();
  const { store } = await workspace();
  if (!store || !["owner", "operator"].includes(store.role)) return { error: t("Your role cannot decide reviews.") };
  if (!validId(id)) return { error: t("Invalid order.") };
  const reason = String(form.get("reason") ?? "").trim();
  if (reason.length < 5 || reason.length > 300) return { error: t("Write a reason of 5 to 300 characters."), reason };
  let response: Response;
  try {
    response = await gateway(`/stores/${store.id}/orders/${id}/stop`, { method: "POST", body: JSON.stringify({ reason }), signal: AbortSignal.timeout(15_000) });
  } catch {
    return { error: t("Could not confirm that the order was stopped. Refresh the page before trying again."), reason };
  }
  if (response.status === 401) redirect("/login?expired=1");
  if (response.status === 409) return { error: t("Only an order that has not been sent can be stopped."), reason };
  if (!response.ok) return { error: t("Could not confirm that the order was stopped. Refresh the page before trying again."), reason };
  revalidatePath("/reviews");
  redirect(`/orders/${id}`);
}

/** Decisions that did not reach WooCommerce, for example because the shop was switched off. */
export async function syncAgain(): Promise<Result<{ queued: number }>> {
  const { store } = await workspace();
  return store ? request(`/stores/${store.id}/orders/sync`, "POST") : {};
}

/** `order`: the decision was made on the page of this order, so the person stays there. */
export async function decide(id: string, order: string | null, _previous: DecisionState, form: FormData): Promise<DecisionState> {
  const t = await getT();
  const { store } = await workspace();
  if (!store || !["owner", "operator"].includes(store.role)) return { error: t("Your role cannot decide reviews.") };
  if (!validId(id)) return { error: t("Invalid review.") };
  const decision = form.get("decision");
  const reason = String(form.get("reason") ?? "").trim();
  if (decision !== "approve" && decision !== "reject") return { error: t("Choose approve or reject."), reason };
  if (reason.length < 5 || reason.length > 1000) return { error: t("Write a reason of 5 to 1,000 characters."), reason };

  let response: Response;
  try {
    response = await gateway(`/stores/${store.id}/reviews/${id}/decision`, {
      method: "POST",
      body: JSON.stringify({ decision, reason }),
      signal: AbortSignal.timeout(15_000),
    });
  } catch {
    return { error: t("Could not confirm the decision was saved. Refresh the page before trying again."), reason };
  }
  if (response.status === 401) redirect("/login?expired=1");
  if (response.status === 409) return { error: t("This review is no longer pending. Refresh for the latest status."), reason };
  if (!response.ok) return { error: t("Could not confirm the decision was saved. Refresh the page before trying again."), reason };
  revalidatePath("/reviews");
  redirect(validId(order ?? undefined) ? `/orders/${order}` : `/reviews/${id}`);
}
