import type { NextRequest } from "next/server";
import { gateway, workspace } from "@/lib/gateway";

/** The profit of each order as a file for a spreadsheet. */
export async function GET(request: NextRequest) {
  const { store } = await workspace();
  const days = Number(request.nextUrl.searchParams.get("days"));
  if (!store || ![7, 30, 90, 180, 365].includes(days)) return new Response(null, { status: 404 });
  const answer = await gateway(`/stores/${store.id}/profit.csv?days=${days}`);
  if (!answer.ok) return new Response(null, { status: answer.status });
  return new Response(await answer.arrayBuffer(), { headers: { "Content-Type": "text/csv; charset=utf-8",
    "Content-Disposition": `attachment; filename="profit-${days}-days.csv"`, "Cache-Control": "private, no-store" } });
}
