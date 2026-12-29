"use client";

import { useState } from "react";
import { useT } from "@/components/i18n";

export type Theme = "light" | "dark";

/** Paints the page at once and remembers it for the next one. */
function paint(theme: Theme) {
  document.documentElement.dataset.theme = theme;
  document.cookie = `ar_theme=${theme}; path=/; max-age=31536000; samesite=lax`;
}

/** The choice is kept in this browser, so the server can draw the page in it at once. */
export function ThemeSwitch({ first }: { first: Theme }) {
  const t = useT();
  const [theme, setTheme] = useState(first);
  return <div className="theme" role="group" aria-label={t("Colours")}>
    {(["light", "dark"] as const).map((name) => <button key={name} type="button" aria-pressed={theme === name} onClick={() => { paint(name); setTheme(name); }}>
      {name === "light" ? t("Light") : t("Dark")}</button>)}
  </div>;
}
