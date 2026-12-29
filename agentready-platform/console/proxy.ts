import { NextResponse, type NextRequest } from "next/server";

const development = process.env.NODE_ENV === "development";

/** Only scripts of this page run, and nothing is sent to another address, even if foreign text ever becomes HTML. */
const policy = (nonce: string) => [
  "default-src 'self'", `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${development ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'", "img-src 'self' data:", "object-src 'none'", "base-uri 'none'", "form-action 'self'",
  "frame-ancestors 'none'"].join("; ");

const OPEN = new Set(["/login", "/forgot", "/signup", "/link", "/open"]);

// Pages need a session cookie; the gateway checks it on every call. This only spares a round trip.
export function proxy(request: NextRequest) {
  const headers = new Headers(request.headers);
  const rules = policy(btoa(crypto.randomUUID()));
  headers.set("Content-Security-Policy", rules); // Next.js reads the nonce from here
  const open = OPEN.has(request.nextUrl.pathname) || request.cookies.has("ar_session");
  const response = open ? NextResponse.next({ request: { headers } }) : NextResponse.redirect(new URL("/login", request.url));
  response.headers.set("Content-Security-Policy", rules);
  response.headers.set("Cache-Control", "private, no-store");
  return response;
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|icon.svg).*)"],
};
