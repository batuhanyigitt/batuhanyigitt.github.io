import Link from "next/link";
import { Entry } from "@/components/entry";
import { visitor } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { SignUpForm } from "./form";

export const generateMetadata = () => titled(msg("Try AgentReady for free"));

export default async function SignUpPage() {
  const t = await getT();
  const options = await visitor("/auth/options").then(response => response.json()).catch(() => null) as { signup?: boolean } | null;
  return <Entry title={t("Try AgentReady for free")} lead={options?.signup ? t("14 days with everything. No card needed, and it ends by itself.") : undefined}>
    {options?.signup ? <SignUpForm /> : <p className="note" style={{ marginTop: 16 }}>{t("New accounts are not open here.")}</p>}
    <p className="small" style={{ marginTop: 16 }}><Link href="/login">{t("I already have an account")}</Link></p>
  </Entry>;
}
