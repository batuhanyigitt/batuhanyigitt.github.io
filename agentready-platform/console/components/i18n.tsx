"use client";

import { createContext, useContext, useMemo } from "react";
import { switchLanguage } from "@/app/actions";
import { LOCALES, translator, type Locale } from "@/lib/i18n";

const Language = createContext<Locale>("en");

export function LanguageProvider({ locale, children }: { locale: Locale; children: React.ReactNode }) {
  return <Language value={locale}>{children}</Language>;
}

export function useT() {
  const locale = useContext(Language);
  return useMemo(() => translator(locale), [locale]);
}

export function LanguageSwitcher() {
  const current = useContext(Language);
  return (
    <form action={switchLanguage} className="row language">
      {(Object.keys(LOCALES) as Locale[]).map((locale) => (
        <button key={locale} className="link-button" type="submit" name="language" value={locale} lang={locale}
          aria-pressed={locale === current}>{LOCALES[locale]}</button>
      ))}
    </form>
  );
}
