"use client";

import { useState, useTransition } from "react";
import { openExample } from "@/app/(workspace)/stores/actions";
import { useT } from "@/components/i18n";

/** The shortest way to see what the product does. */
export function ExampleShop({ organization }: { organization: number }) {
  const t = useT();
  const [error, setError] = useState<string>();
  const [pending, start] = useTransition();
  return <section className="card example" aria-labelledby="example-h">
    <div><h2 id="example-h">{t("See a finished example first")}</h2>
      <p className="muted">{t("A coffee shop with two months of invented sales. Every page has something to show, and you can change everything.")}</p></div>
    <button type="button" className="primary" disabled={pending} onClick={() => start(async () => setError((await openExample(organization))?.error))}>
      {pending ? t("Preparing the shop…") : t("Open the example shop")}</button>
    {error && <p className="alert" role="alert">{error}</p>}
  </section>;
}
