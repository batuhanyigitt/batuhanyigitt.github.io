import type { NextRequest } from "next/server";
import { gateway, workspace } from "@/lib/gateway";
import { getT } from "@/lib/locale";

/** One month for the accountant, as a file for a spreadsheet. */
export async function GET(request: NextRequest) {
  const [{ store }, t] = await Promise.all([workspace(), getT()]);
  const month = request.nextUrl.searchParams.get("month") ?? "";
  if (!store || !/^20\d\d-(0[1-9]|1[0-2])$/.test(month)) return new Response(null, { status: 404 });
  const answer = await gateway(`/stores/${store.id}/accounting.csv?month=${month}&language=${t.locale}`);
  if (!answer.ok) return new Response(null, { status: answer.status });
  return new Response(await answer.arrayBuffer(), { headers: { "Content-Type": "text/csv; charset=utf-8",
    "Content-Disposition": `attachment; filename="accountant-${month}.csv"`, "Cache-Control": "private, no-store" } });
}
