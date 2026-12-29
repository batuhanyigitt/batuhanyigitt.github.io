import "server-only";
import { cookies, headers } from "next/headers";
import { redirect } from "next/navigation";
import { cache } from "react";
import { msg } from "./i18n";

export const SESSION_COOKIE = "ar_session";
export const STORE_COOKIE = "ar_store";

export const secureCookies = () => (process.env.CONSOLE_PUBLIC_URL ?? "").startsWith("https://");

export type Role = "owner" | "operator" | "support_agent";

export type Store = {
  id: number;
  organization_id: number;
  name: string;
  currency: string;
  domain: string | null;
  /** A test shop has invented products and orders. */
  kind: "woocommerce" | "test";
  role: Role;
  capabilities: { orders: boolean; knowledge: boolean; readiness: boolean; ai: boolean };
  readiness_authorization: { by: string; at: string } | null;
};

/** none: set up by hand, without limits. late: a card payment failed and a week is left. */
export type Plan = { name: string | null; state: "none" | "trial" | "active" | "late" | "ended"; until: string | null;
  /** How many WooCommerce shops it has room for. null: as many as you like. Test shops are free. */
  shops: number | null };

export type Me = {
  user: { id: number; email: string; name: string };
  organizations: { id: number; name: string; role: Role; plan: Plan; stores: Store[] }[];
};

export class GatewayError extends Error {
  constructor(readonly status: number, readonly code: string, message: string) {
    super(message);
  }
}

function base(): string {
  return process.env.GATEWAY_URL ?? "http://127.0.0.1:8000";
}

/** Calls the gateway from the server only. The browser never sees the session token or any module key. */
export async function gateway(path: string, init?: RequestInit & { token?: string | null }): Promise<Response> {
  const token = init?.token === undefined ? (await cookies()).get(SESSION_COOKIE)?.value : init.token;
  const headers = new Headers(init?.headers);
  if (token) headers.set("authorization", `Bearer ${token}`);
  if (init?.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  return fetch(new URL(path, base()), {
    ...init,
    headers,
    cache: "no-store",
    redirect: "error",
    signal: init?.signal ?? AbortSignal.timeout(150_000),
  });
}

/** A call before sign-in. The last address is the one our own server saw: a visitor can write the ones before it. */
export async function visitor(path: string, body?: unknown): Promise<Response> {
  const seen = (await headers()).get("x-forwarded-for")?.split(",").at(-1)?.trim() ?? "";
  return gateway(path, { method: body === undefined ? "GET" : "POST", token: null, headers: { "X-Client-Address": seen },
    body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(20_000) });
}

async function failure(response: Response): Promise<GatewayError> {
  const body = (await response.json().catch(() => null)) as { code?: string; message?: string } | null;
  return new GatewayError(response.status, body?.code ?? "error", body?.message ?? msg("The request did not succeed."));
}

/** JSON from the gateway. A missing or expired session sends the person to the sign-in page. */
export async function load<T>(path: string, init?: RequestInit): Promise<T> {
  // Read the cookie outside the try: during a build, Next.js signals "render per request" by throwing here.
  const token = (await cookies()).get(SESSION_COOKIE)?.value ?? null;
  let response: Response;
  try {
    response = await gateway(path, { ...init, token });
  } catch {
    throw new GatewayError(503, "gateway_unavailable", msg("The platform API is not reachable right now."));
  }
  if (response.status === 401) redirect("/login?expired=1");
  if (!response.ok) throw await failure(response);
  return (await response.json()) as T;
}

/** Like load, but returns the error instead of throwing, for pages that show a message in place. */
export async function attempt<T>(path: string, init?: RequestInit): Promise<T | GatewayError> {
  try {
    return await load<T>(path, init);
  } catch (error) {
    if (error instanceof GatewayError) return error;
    throw error; // redirect() and other framework signals
  }
}

/** The signed-in person and the store they are working in, once per request. */
export const workspace = cache(async (): Promise<{ me: Me; store: Store | null; stores: Store[] }> => {
  const me = await load<Me>("/me");
  const stores = me.organizations.flatMap((org) => org.stores);
  const wanted = Number((await cookies()).get(STORE_COOKIE)?.value);
  const store = stores.find((item) => item.id === wanted) ?? stores[0] ?? null;
  return { me, store, stores };
});

export type Pulse = { stamp: string; newest_order: number | null; reviews: number; messages: number };

/** What waits in this store and when it last changed, once per request. Null when the store has no orders here. */
export const pulseOf = cache(async (store: Store | null): Promise<Pulse | null> => {
  if (!store?.capabilities.orders) return null;
  // Every page shows these numbers, so a slow answer must not hold the page up.
  const pulse = await attempt<Pulse>(`/stores/${store.id}/pulse`, { signal: AbortSignal.timeout(1500) });
  return pulse instanceof GatewayError ? null : pulse;
});

export function can(store: Store | null, ...roles: Role[]): boolean {
  return !!store && roles.includes(store.role);
}

export const OPERATIONS: Role[] = ["owner", "operator"];
