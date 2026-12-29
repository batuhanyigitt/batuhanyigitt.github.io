import { msg } from "./i18n";

/** The forms of income tax, in the words that owners use. */
export const FORMS: Record<string, string> = { scale: msg("Tax scale, 12% and 32%"), flat: msg("Flat tax, 19%"), lump: msg("Lump sum on sales"), company: msg("Company (sp. z o.o.), 9%") };

export const BILL_KINDS: Record<string, string> = { goods: msg("Stock from a supplier"), ads: msg("Ads"), software: msg("Software and subscriptions"), rent: msg("Rent and bills"), people: msg("Salaries"), other: msg("Other") };
