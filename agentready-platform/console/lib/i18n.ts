import { labels, templates, texts } from "./pl.ts";

export const LOCALES = { en: "English", pl: "Polski" } as const; // i18n-ignore: each language by its own name
export type Locale = keyof typeof LOCALES;
export type Values = Record<string, string | number | null | undefined>;
export const LOCALE_COOKIE = "ar_lang";

/** Marks an English text that is stored first and translated where it is shown. */
export const msg = (text: string) => text;

/** The language the person chose, otherwise the browser's first language, otherwise English. */
export function pickLocale(chosen: string | undefined, accepted: string | null): Locale {
  if (chosen === "en" || chosen === "pl") return chosen;
  return /^\s*pl\b/i.test(accepted ?? "") ? "pl" : "en";
}

const forms = new Intl.PluralRules("pl");
const escaped = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
// Sentences the gateway fills in itself, matched by their fixed parts.
const patterns = Object.entries(templates).map(([english, polish]) => {
  const names = [...english.matchAll(/\{(\w+)\}/g)].map(match => match[1]);
  return { names, polish, match: new RegExp("^" + english.split(/\{\w+\}/).map(escaped).join("(.+?)") + "$", "s") };
});

const fill = (text: string, values: Values) =>
  text.replace(/\{(\w+)\}/g, (whole, name: string) => (name in values ? String(values[name] ?? "—") : whole));

function polish(text: string): string {
  const known = texts[text] ?? labels[text];
  if (typeof known === "string") return known;
  for (const { names, polish, match } of patterns) {
    const found = match.exec(text);
    if (found) return fill(polish, Object.fromEntries(names.map((name, index) => [name, found[index + 1]])));
  }
  return text;
}

/** The English text is the key. A text without a translation stays in English. */
export function translator(locale: Locale) {
  const tag = locale === "pl" ? "pl-PL" : "en-GB";
  const dateTime = new Intl.DateTimeFormat(tag, { dateStyle: "medium", timeStyle: "short", timeZone: "Europe/Warsaw" });
  const day = new Intl.DateTimeFormat(tag, { day: "numeric", month: "short", timeZone: "UTC" });
  const share = new Intl.NumberFormat(tag, { style: "percent", maximumFractionDigits: 1 });
  const zloty = new Intl.NumberFormat("pl-PL", { style: "currency", currency: "PLN" });
  const cents = new Intl.NumberFormat(tag, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const whole = new Intl.NumberFormat(tag, { maximumFractionDigits: 0 });
  const t = (text: string, values: Values = {}) => fill(locale === "pl" ? polish(text) : text, values);

  return Object.assign(t, {
    locale,
    /** Polish has three plural forms: 1 zamówienie, 2 zamówienia, 5 zamówień. {n} is the number. */
    n(count: number, one: string, other: string, values: Values = {}): string {
      const known = locale === "pl" ? texts[other] : undefined;
      const form = forms.select(count);
      const text = !Array.isArray(known) ? (count === 1 ? one : other) : known[form === "one" ? 0 : form === "few" ? 1 : 2];
      return fill(text, { n: count, ...values });
    },
    /** Amounts are whole grosz, or cents of another currency. */
    money: (value: number, currency = "PLN") => (locale === "pl" ? (currency === "PLN" ? zloty : new Intl.NumberFormat("pl-PL", { style: "currency", currency })).format(value / 100)
      : `${cents.format(value / 100)} ${currency}`),
    /** Without the small change, for large amounts: "12,340 PLN". */
    round: (value: number, currency = "PLN") => `${whole.format(value / 100)} ${currency}`,
    percent: (value: number | null | undefined) => (typeof value === "number" ? share.format(value) : "—"),
    /** A moment in Polish time, where the shops are. */
    when(value: string | null | undefined): string {
      const date = new Date(value || NaN);
      return Number.isNaN(date.getTime()) ? "—" : dateTime.format(date);
    },
    /** A calendar day such as 2026-12-23. */
    day: (value: string) => day.format(new Date(value + "T00:00:00Z")),
    /** The month of a calendar day: "December 2026", or "Dec" where space is short. */
    month: (value: string, short = false) => new Intl.DateTimeFormat(tag, short ? { month: "short", timeZone: "UTC" }
      : { month: "long", year: "numeric", timeZone: "UTC" }).format(new Date(value + "T00:00:00Z")),
    /** 0 is Monday. */
    weekday: (index: number, short = false) => new Intl.DateTimeFormat(tag, { weekday: short ? "short" : "long", timeZone: "UTC" })
      .format(new Date(Date.UTC(2024, 0, 1 + index))),
    /** A code such as "needs_review" as words. */
    label(value: string | null | undefined): string {
      if (!value) return "—";
      const text = value.replaceAll("_", " ");
      return t(text.charAt(0).toUpperCase() + text.slice(1));
    },
  });
}

export type Translate = ReturnType<typeof translator>;
