import { msg } from "@/lib/i18n";
import { titled } from "@/lib/locale";
import { OpenPanel } from "./open-panel";

export const generateMetadata = () => titled(msg("Open the panel"));

export default function OpenPage() {
  return <OpenPanel />;
}
