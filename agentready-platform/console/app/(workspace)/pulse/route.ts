import { NextResponse, type NextRequest } from "next/server";
import { validId } from "@/lib/format";
import { gateway } from "@/lib/gateway";

/** What an open page asks every few seconds: did anything change, and what waits? The gateway checks who asks. */
export async function GET(request: NextRequest) {
  const store = validId(request.nextUrl.searchParams.get("store") ?? undefined);
  if (!store) return NextResponse.json({}, { status: 404 });
  try {
    const answer = await gateway(`/stores/${store}/pulse`, { signal: AbortSignal.timeout(4000) });
    return NextResponse.json(answer.ok ? await answer.json() : {}, { status: answer.status });
  } catch {
    return NextResponse.json({}, { status: 503 });
  }
}
