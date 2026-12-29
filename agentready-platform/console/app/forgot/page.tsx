import Link from "next/link";
import { Entry } from "@/components/entry";
import { visitor } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { ForgotForm } from "./form";

export const generateMetadata = () => titled(msg("New password"));

export default async function ForgotPage() {
  const t = await getT();
  const options = await visitor("/auth/options").then(response => response.json()).catch(() => null) as { mail?: boolean } | null;
  return <Entry title={t("New password")}>
    {options?.mail ? <ForgotForm /> : <ul className="steps" style={{ marginTop: 16 }}>
      <li>{t("Ask an owner of your team. They open Settings, then People, and press “New password” next to your name.")}</li>
      <li>{t("You get a link from them and choose a new password yourself.")}</li>
      <li>{t("You are the only owner? Write to the person who set up AgentReady for you.")}</li></ul>}
    <p className="small" style={{ marginTop: 16 }}><Link href="/login">{t("Back to sign-in")}</Link></p>
  </Entry>;
}
