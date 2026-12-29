import { PageHead } from "@/components/blocks";
import { workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { PasswordForm } from "./form";

export const generateMetadata = () => titled(msg("My account"));

export default async function AccountPage() {
  const t = await getT();
  const { me } = await workspace();
  return <><PageHead title={t("My account")} lead={me.user.email} /><PasswordForm email={me.user.email} /></>;
}
