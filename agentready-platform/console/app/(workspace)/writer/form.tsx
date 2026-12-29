"use client";

import { useState } from "react";
import { useAction } from "@/components/action";
import { useT } from "@/components/i18n";
import { writeText } from "./actions";

export function Writer({ store, products }: { store: number; products: string[] }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  const [result, setResult] = useState<{ title: string; text: string; language: string }>();
  const [copied, setCopied] = useState(false);
  return <div className="stack">
    <section className="card stack" aria-label={t("Write a text")}>
      <form className="stack" onSubmit={event => {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        const get = (name: string) => String(fields.get(name) ?? "");
        setCopied(false);
        run(() => writeText(store, { kind: get("kind"), product: get("product"), details: get("details"), language: get("language"), tone: get("tone") }),
          data => setResult({ ...data, language: get("language") }));
      }}>
        <div className="campaign-controls">
          <label className="field">{t("What do you need?")}<select name="kind">
            <option value="description">{t("Product description")}</option><option value="search">{t("Title and text for Google")}</option>
            <option value="social">{t("Instagram or Facebook post")}</option><option value="newsletter">{t("Newsletter")}</option></select></label>
          <label className="field">{t("Product or topic")}<input name="product" type="text" list="known-products" required minLength={2} maxLength={200} autoComplete="off" />
            <datalist id="known-products">{products.map(name => <option key={name} value={name} />)}</datalist></label>
          <label className="field">{t("Language")}<select name="language" defaultValue="pl"><option value="pl">{t("Polish")}</option><option value="en">{t("English")}</option>
            <option value="de">{t("German")}</option><option value="tr">{t("Turkish")}</option></select></label>
          <label className="field">{t("Tone")}<select name="tone"><option value="friendly">{t("Friendly")}</option><option value="expert">{t("Expert")}</option>
            <option value="short and direct">{t("Short and direct")}</option></select></label>
        </div>
        <label className="field">{t("Facts the text may use")}<textarea name="details" rows={5} maxLength={2000}
          placeholder={t("250 g, whole beans, medium roast, notes of nuts and chocolate, roasted in Łódź")} /></label>
        <p className="muted small">{t("The text uses only these facts. Sizes, prices and materials that you do not write are not invented.")}</p>
        <div className="row"><button className="primary" disabled={pending}>{pending ? t("Writing…") : t("Write the text")}</button></div>
      </form>
      {notice}
    </section>
    {result && <section className="card stack" aria-live="polite">
      <h2>{t("Your text")}</h2>
      {result.title && <label className="field">{t("Title")}<input type="text" id="made-title" key={result.title} lang={result.language} defaultValue={result.title} /></label>}
      <label className="field">{t("Text")}<textarea id="made-text" key={result.text} lang={result.language} rows={12} defaultValue={result.text} /></label>
      <div className="row"><button type="button" className="secondary" onClick={() => {
        const value = (id: string) => (document.getElementById(id) as HTMLInputElement | null)?.value;
        void navigator.clipboard?.writeText([value("made-title"), value("made-text")].filter(Boolean).join("\n\n")).then(() => setCopied(true));
      }}>{copied ? t("Copied") : t("Copy")}</button><span className="muted small">{t("Read it before you publish it. Nothing is sent to your shop.")}</span></div>
    </section>}
  </div>;
}
