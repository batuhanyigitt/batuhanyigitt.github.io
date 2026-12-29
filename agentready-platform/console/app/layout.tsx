import type { Metadata } from "next";
import { cookies } from "next/headers";
import { LanguageProvider } from "@/components/i18n";
import { getT } from "@/lib/locale";
import "@fontsource-variable/bricolage-grotesque";
import "@fontsource-variable/figtree";
import "./globals.css";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getT();
  return {
    title: { default: "AgentReady", template: "%s · AgentReady" },
    description: t("Storefront readiness, order reviews and evidence-based support for WooCommerce stores."),
    robots: { index: false, follow: false },
  };
}

export default async function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  const { locale } = await getT();
  const theme = (await cookies()).get("ar_theme")?.value === "dark" ? "dark" : "light";
  return (
    <html lang={locale} data-theme={theme}>
      <body><LanguageProvider locale={locale}>{children}</LanguageProvider></body>
    </html>
  );
}
