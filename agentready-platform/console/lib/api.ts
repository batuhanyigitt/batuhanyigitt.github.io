import "server-only";
import { redirect } from "next/navigation";
import { gateway } from "./gateway";
import { msg } from "./i18n";
import { getT } from "./locale";

export type Result<T> = { data?: T; error?: string };

/** One gateway call from a server action. Errors come back as a translated sentence, never as an exception. */
export async function request<T>(path: string, method: string, body?: unknown, fallback = msg("The request did not succeed.")): Promise<Result<T>> {
  const t = await getT();
  let response: Response;
  try {
    response = await gateway(path, { method, body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(90_000) });
  } catch {
    return { error: t("The platform did not answer in time. Try again.") };
  }
  if (response.status === 401) redirect("/login?expired=1");
  const data = await response.json().catch(() => null);
  if (response.ok) return { data: data as T };
  // 422 without a message of its own means a field is outside its limits: the form knows best what to say.
  const message = data?.code === "invalid_request" ? fallback : data?.message ?? fallback;
  return { error: t(message) };
}
