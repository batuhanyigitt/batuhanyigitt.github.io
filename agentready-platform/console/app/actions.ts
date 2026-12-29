"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import type { Result } from "@/lib/api";
import { gateway, secureCookies, SESSION_COOKIE, STORE_COOKIE, visitor, workspace, type Me } from "@/lib/gateway";
import { LOCALE_COOKIE, LOCALES } from "@/lib/i18n";
import { getT } from "@/lib/locale";

export type SignInState = { error: string | null; email?: string };
export type LinkInfo = { kind: "invite" | "reset" | "signup"; email: string; name: string; organization: string | null };

export async function signIn(_previous: SignInState, form: FormData): Promise<SignInState> {
  const t = await getT();
  const email = String(form.get("email") ?? "").trim();
  const password = String(form.get("password") ?? "");
  if (!email || !password) return { error: t("Enter your e-mail address and password."), email };
  let response: Response;
  try {
    response = await visitor("/auth/login", { email, password });
  } catch {
    return { error: t("The platform is not reachable right now. Try again in a moment."), email };
  }
  if (response.status === 429) return { error: t("Too many failed sign-ins. Try again in 15 minutes."), email };
  if (response.status >= 500) return { error: t("The platform is not reachable right now. Try again in a moment."), email };
  if (!response.ok) return { error: t("The e-mail address or password is not correct."), email };
  await start((await response.json()) as Session);
  redirect("/");
}

type Session = { token: string; expires_at: string };
const start = async ({ token, expires_at }: Session) => (await cookies()).set(SESSION_COOKIE, token, {
  httpOnly: true, sameSite: "lax", secure: secureCookies(), path: "/", expires: new Date(expires_at) });
const choose = async (store: number) => (await cookies()).set(STORE_COOKIE, String(store), {
  httpOnly: true, sameSite: "lax", secure: secureCookies(), path: "/", maxAge: 60 * 60 * 24 * 365 });

/** What the pages before sign-in send. Every answer is a sentence in the language of the person. */
async function before<T>(path: string, body: Record<string, unknown>): Promise<Result<T>> {
  const t = await getT();
  try {
    const response = await visitor(path, body);
    const data = await response.json().catch(() => null);
    if (response.ok) return { data: data as T };
    if (response.status < 500 && data?.message) return { error: t(data.message) };
  } catch { /* the same sentence as for an error of the platform */ }
  return { error: t("The platform is not reachable right now. Try again in a moment.") };
}

export const askForLink = async (email: string) => before("/auth/forgot", { email, language: (await getT()).locale });
export const openAccount = async (person: { email: string; name: string; shop: string }) =>
  before("/auth/signup", { ...person, language: (await getT()).locale });
export const lookAtLink = async (token: string) => before<LinkInfo>("/auth/link", { token });

/** Uses the link up and signs the person in. */
export async function choosePassword(token: string, password: string): Promise<Result<never>> {
  const done = await before<{ email: string }>("/auth/link/password", { token, password });
  if (!done.data) return { error: done.error };
  (await cookies()).delete(STORE_COOKIE);
  const form = new FormData();
  form.set("email", done.data.email);
  form.set("password", password);
  return { error: (await signIn({ error: null }, form)).error ?? undefined };
}

export type FromWordPress = { open: true } | { open: false; store_id: number; store: string; wp_name: string; signed_in: string | null };

/** Who is signed in on this browser already, if this person may open the store. */
async function alreadyIn(store: number): Promise<string | null> {
  if (!(await cookies()).get(SESSION_COOKIE)) return null;
  const answer = await gateway("/me").catch(() => null);
  const me = answer?.ok ? (await answer.json()) as Me : null;
  return me?.organizations.some(org => org.stores.some(item => item.id === store)) ? me.user.name : null;
}

/** The button in WordPress. A person who is remembered comes in, anybody else is asked. */
export async function openFromWordPress(token: string): Promise<Result<FromWordPress>> {
  const found = await before<{ known: true; store_id: number } & Session | { known: false; store_id: number; store: string; wp_name: string }>("/auth/open", { token });
  if (!found.data) return { error: found.error };
  const name = await alreadyIn(found.data.store_id);
  if (!found.data.known) return { data: { open: false, store_id: found.data.store_id, store: found.data.store, wp_name: found.data.wp_name, signed_in: name } };
  // Somebody who works in this store on this browser stays who they are: a link never changes the person.
  if (name === null) await start(found.data);
  else await gateway("/auth/logout", { method: "POST", token: found.data.token }).catch(() => null);
  await choose(found.data.store_id);
  return { data: { open: true } };
}

/** The first time: with a password, or with the session of this browser. Then the WordPress user can be remembered. */
export async function enterFromWordPress(token: string, store: number, remember: boolean, person?: { email: string; password: string }): Promise<Result<true>> {
  const t = await getT();
  let session: string | undefined;
  if (person) {
    const response = await visitor("/auth/login", person).catch(() => null);
    if (!response || response.status >= 500) return { error: t("The platform is not reachable right now. Try again in a moment.") };
    if (response.status === 429) return { error: t("Too many failed sign-ins. Try again in 15 minutes.") };
    if (!response.ok) return { error: t("The e-mail address or password is not correct.") };
    const made = (await response.json()) as Session;
    await start(made);
    session = made.token;
  }
  if (remember) {
    const kept = await gateway(`/stores/${store}/openers`, { method: "POST", body: JSON.stringify({ token }), ...(session ? { token: session } : {}) }).catch(() => null);
    if (!kept?.ok) return { error: kept?.status === 404 ? t("This account does not belong to this store.") : t("This link does not work any more. Press the button in WordPress again.") };
  }
  await choose(store);
  return { data: true };
}

export async function signOut(): Promise<void> {
  const jar = await cookies();
  if (jar.get(SESSION_COOKIE)) {
    await gateway("/auth/logout", { method: "POST" }).catch(() => null);
  }
  jar.delete(SESSION_COOKIE);
  jar.delete(STORE_COOKIE); // the next person on this browser starts at their own first store
  redirect("/login");
}

export async function switchLanguage(form: FormData): Promise<void> {
  const language = String(form.get("language"));
  if (language in LOCALES) {
    (await cookies()).set(LOCALE_COOKIE, language, {
      sameSite: "lax",
      secure: secureCookies(),
      path: "/",
      maxAge: 60 * 60 * 24 * 365,
    });
  }
}

export async function switchStore(form: FormData): Promise<void> {
  const wanted = Number(form.get("store"));
  const { stores } = await workspace();
  if (stores.some((store) => store.id === wanted)) {
    (await cookies()).set(STORE_COOKIE, String(wanted), {
      httpOnly: true,
      sameSite: "lax",
      secure: secureCookies(),
      path: "/",
      maxAge: 60 * 60 * 24 * 365,
    });
  }
  redirect("/");
}
