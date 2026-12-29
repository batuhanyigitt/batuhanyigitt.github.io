import "server-only";
import type { Metadata } from "next";
import { cookies, headers } from "next/headers";
import { cache } from "react";
import { LOCALE_COOKIE, pickLocale, translator } from "./i18n";

export const getT = cache(async () =>
  translator(pickLocale((await cookies()).get(LOCALE_COOKIE)?.value, (await headers()).get("accept-language"))));

export const titled = async (title: string): Promise<Metadata> => ({ title: (await getT())(title) });
