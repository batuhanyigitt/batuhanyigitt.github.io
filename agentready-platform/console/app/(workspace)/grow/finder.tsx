"use client";

import Link from "next/link";
import { useState } from "react";
import { useAction } from "@/components/action";
import { useT } from "@/components/i18n";
import { msg } from "@/lib/i18n";
import { research } from "@/lib/research";
import { findProducts } from "./actions";
import type { Find } from "./types";

const SELL: Record<string, string> = { own_shop: msg("Your own shop"), allegro: "Allegro", amazon: "Amazon", etsy: "Etsy", olx: "OLX", // i18n-ignore: names
  social: msg("Instagram, TikTok or Facebook"), companies: msg("Companies, such as cafés and offices") };
const BUY: Record<string, string> = { wholesaler: msg("A wholesaler in Poland"), maker: msg("A maker in the European Union"),
  import: msg("Import from Asia"), local: msg("A local craft maker") };

function Links({ polish, english }: { polish: string; english?: string }) {
  const t = useT();
  return <dl className="facts">{research(polish, english || polish).map(({ question, links }) => <div key={question}><dt>{t(question)}</dt>
    <dd className="links">{links.map(link => <a key={link.name} href={link.href} target="_blank" rel="noreferrer">{t(link.name)} ↗</a>)}</dd></div>)}</dl>;
}

const calculate = (name: string) => `/grow/check?name=${encodeURIComponent(name)}`;

export function Suggest({ store }: { store: number }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  const [ideas, setIdeas] = useState<Find[]>([]);
  return <>
    <section className="card stack" aria-labelledby="suggest-h"><h2 id="suggest-h">{t("Ideas from your own sales")}</h2>
      <p>{t("AI looks at what already sells in your shop and suggests products for the same buyers.")}</p>
      <form className="campaign-controls" onSubmit={event => {
        event.preventDefault();
        const wish = String(new FormData(event.currentTarget).get("wish") ?? "");
        run(() => findProducts(store, wish), data => setIdeas(data.ideas));
      }}>
        <label className="field">{t("Do you want something special? (you can leave it empty)")}
          <input name="wish" type="text" maxLength={300} autoComplete="off" placeholder={t("gifts, light parcels, for offices")} /></label>
        <button className="primary" disabled={pending}>{pending ? t("Looking for products…") : t("Suggest products")}</button>
      </form>{notice}</section>
    {ideas.length > 0 && <section className="stack" aria-live="polite" aria-label={t("Suggested products")}>
      {ideas.map(idea => <article key={idea.name} className="card stack">
        <h2>{idea.name}</h2>
        <p>{idea.why}</p>
        <dl className="facts wide">
          <div><dt>{t("Who buys it")}</dt><dd>{idea.buyers}</dd></div>
          <div><dt>{t("Where to reach them")}</dt><dd>{idea.reach}</dd></div>
          <div><dt>{t("Where to sell it")}</dt><dd>{idea.sell.map(place => t(SELL[place] ?? place)).join(", ")}</dd></div>
          <div><dt>{t("Where to buy it")}</dt><dd>{t(BUY[idea.buy] ?? idea.buy)}</dd></div>
          <div><dt>{t("Test it cheaply")}</dt><dd>{idea.test}</dd></div>
          <div><dt>{t("Check before you order")}</dt><dd>{idea.risk}</dd></div>
        </dl>
        <Links polish={idea.search_pl} english={idea.search_en} />
        <div className="row"><Link className="button" href={calculate(idea.name)}>{t("Calculate the profit")}</Link></div>
      </article>)}
      <p className="muted small">{t("Written by AI. It does not know today's prices or suppliers, so open the links and check before you order.")}</p>
    </section>}
  </>;
}

export function LookUp({ sellers }: { sellers: string[] }) {
  const t = useT();
  const [word, setWord] = useState("");
  const [english, setEnglish] = useState("");
  const ready = word.trim().length > 1;
  return <section className="card stack" aria-labelledby="look-h"><h2 id="look-h">{t("Look up any product")}</h2>
    <p>{t("Write a product. You get ready searches for demand, prices, suppliers and the ads of others.")}</p>
    <div className="campaign-controls">
      <label className="field">{t("Product, best in Polish")}<input type="text" value={word} maxLength={80} autoComplete="off" placeholder={t("milk frother")}
        onChange={event => setWord(event.target.value)} /></label>
      <label className="field">{t("The same in English, for Alibaba")}<input type="text" value={english} maxLength={80} autoComplete="off"
        onChange={event => setEnglish(event.target.value)} /></label>
    </div>
    {sellers.length > 0 && !ready && <div className="row"><span className="muted small">{t("Or start from your best sellers:")}</span>
      {sellers.map(name => <button key={name} type="button" className="secondary" onClick={() => setWord(name)}>{name}</button>)}</div>}
    {ready && <><Links polish={word} english={english.trim()} />
      <div className="row"><Link className="button" href={calculate(word.trim())}>{t("Calculate the profit")}</Link></div>
      <p className="muted small">{t("The links open other websites in a new tab. We do not check these shops: ask for a sample and an invoice first.")}</p></>}
  </section>;
}
