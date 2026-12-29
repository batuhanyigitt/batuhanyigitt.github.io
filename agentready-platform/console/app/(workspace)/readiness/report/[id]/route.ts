import { cookies } from "next/headers";
import { gateway, SESSION_COOKIE, STORE_COOKIE } from "@/lib/gateway";
import { validId } from "@/lib/format";

/** The stored HTML report, served from this origin with a policy that blocks scripts and outside requests. */
export async function GET(_request: Request, { params }: { params: Promise<{ id: string }> }) {
  const id = validId((await params).id);
  const jar = await cookies();
  const store = validId(jar.get(STORE_COOKIE)?.value);
  if (!id || !jar.get(SESSION_COOKIE)) return new Response("Not found", { status: 404 });

  let storeId = store;
  if (!storeId) {
    const me = await gateway("/me").then((r) => (r.ok ? r.json() : null)).catch(() => null) as
      { organizations: { stores: { id: number }[] }[] } | null;
    storeId = me?.organizations.flatMap((org) => org.stores)[0]?.id.toString() ?? null;
  }
  if (!storeId) return new Response("Not found", { status: 404 });
  const response = await gateway(`/stores/${storeId}/readiness/${id}`).catch(() => null);
  if (!response?.ok) return new Response("Not found", { status: response?.status === 401 ? 401 : 404 });
  return new Response(await response.text(), {
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'",
      "X-Content-Type-Options": "nosniff",
      "Cache-Control": "private, no-store",
    },
  });
}
