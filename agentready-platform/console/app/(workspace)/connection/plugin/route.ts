import { gateway } from "@/lib/gateway";

/** The WordPress plugin as a zip, for people who are signed in. */
export async function GET() {
  const response = await gateway("/connector/plugin").catch(() => null);
  if (!response?.ok) return new Response("Not found", { status: response?.status === 401 ? 401 : 404 });
  return new Response(await response.arrayBuffer(), {
    headers: {
      "Content-Type": "application/zip",
      "Content-Disposition": response.headers.get("content-disposition") ?? "attachment",
      "X-Content-Type-Options": "nosniff",
      "Cache-Control": "private, no-store",
    },
  });
}
