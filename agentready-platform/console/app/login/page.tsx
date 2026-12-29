import Link from "next/link";
import { Entry } from "@/components/entry";
import SignInForm from "./sign-in-form";
import { visitor } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";

export const generateMetadata = () => titled(msg("Sign in"));

export default async function SignInPage({ searchParams }: { searchParams: Promise<{ expired?: string }> }) {
  const t = await getT();
  const { expired } = await searchParams;
  const options = await visitor("/auth/options").then(response => response.json()).catch(() => null) as { signup?: boolean } | null;
  return <Entry title={t("Sign in")} lead={t("See what your shop really earns and what to do next.")}>
    {expired === "1" && <p className="note" style={{ marginTop: 16 }}>{t("Your session has ended. Sign in again.")}</p>}
    <SignInForm />
    <p className="row small" style={{ marginTop: 16, justifyContent: "space-between" }}>
      <Link href="/forgot">{t("Forgot your password?")}</Link>
      {options?.signup && <Link href="/signup">{t("New here? Try it for free")}</Link>}</p>
  </Entry>;
}
