import { msg } from "@/lib/i18n";
import { titled } from "@/lib/locale";
import { LinkForm } from "./form";

export const generateMetadata = () => titled(msg("Choose your password"));

export default function LinkPage() {
  return <LinkForm />;
}
