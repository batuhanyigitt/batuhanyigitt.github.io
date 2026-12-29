"use server";

import { redirect } from "next/navigation";
import { gateway, workspace } from "@/lib/gateway";
import { getT } from "@/lib/locale";

export type Answer = {
  status: "answered" | "insufficient_evidence";
  answer: string;
  claims: { text: string; chunk_ids: string[] }[];
  sources: Record<string, string>;
  clearance: string;
  /** True when AI wrote the answer, false when it is copied from the documents. */
  written: boolean;
};
export type AskState = {
  error: string | null; answer: Answer | null; question: string; language?: string; view?: "team" | "customer";
};

export async function ask(_previous: AskState, form: FormData): Promise<AskState> {
  const t = await getT();
  const question = String(form.get("question") ?? "").trim();
  const language = String(form.get("language") ?? "en");
  const view = form.get("view") === "customer" ? "customer" : "team";
  if (!question || question.length > 2000) return { error: t("Ask a question of up to 2,000 characters."), answer: null, question, language, view };
  const { store } = await workspace();
  if (!store) return { error: t("Choose a store first."), answer: null, question, language, view };
  let response: Response;
  try {
    response = await gateway(`/stores/${store.id}/knowledge/ask`, {
      method: "POST",
      body: JSON.stringify({ question, language, view }),
    });
  } catch {
    return { error: t("The knowledge base did not answer in time. Try again."), answer: null, question, language, view };
  }
  if (response.status === 401) redirect("/login?expired=1");
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { message?: string } | null;
    return { error: body?.message ? t(body.message) : t("The knowledge base is not available right now."), answer: null, question, language, view };
  }
  return { error: null, answer: (await response.json()) as Answer, question, language, view };
}
