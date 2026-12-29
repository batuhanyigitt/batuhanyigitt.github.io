"use client";

import { useState } from "react";
import { grosz, pln, useAction } from "@/components/action";
import { Badge } from "@/components/badge";
import { useT } from "@/components/i18n";
import { More } from "@/components/more";
import { msg } from "@/lib/i18n";
import { checkProduct, deleteIdea, saveIdea } from "../actions";
import type { Channel, CheckResult, Idea, ProductCheck, Usual } from "../types";

const PLACES: Record<Channel["kind"], string> = { own: msg("Your own shop"), allegro: "Allegro", amazon: "Amazon" }; // i18n-ignore: names
const STEPS: [keyof Channel["steps"], string][] = [["price", msg("Price without VAT")], ["delivery_paid", msg("Delivery paid by the shopper")],
  ["goods", msg("Product")], ["delivery", msg("Delivery company")], ["packaging", msg("Packaging")], ["fee", msg("Payment or marketplace fee")],
  ["returns", msg("Returns, spread over all pieces")]];
const VATS = [23, 8, 5, 0];

const percent = (value: FormDataEntryValue | null) => grosz(value); // two decimals of a percent are basis points

function State({ channel }: { channel: Channel }) {
  const t = useT();
  return channel.state === "loss" ? <Badge tone="bad">{t("Loses money")}</Badge> : channel.state === "ads" ? <Badge tone="bad">{t("Ads cost too much")}</Badge>
    : channel.state === "thin" ? <Badge tone="warn">{t("Little is left")}</Badge> : <Badge tone="good">{t("Worth a test")}</Badge>;
}

function Result({ body, result }: { body: ProductCheck; result: CheckResult }) {
  const t = useT();
  const best = result.channels.find(item => item.kind === result.best) ?? result.channels[0];
  const several = result.channels.length > 1;
  const row = (name: string, value: (channel: Channel) => string, strong = false) => <tr key={name}>
    <td>{strong ? <strong>{name}</strong> : name}</td>{result.channels.map(item => <td key={item.kind} className="num">{strong ? <strong>{value(item)}</strong> : value(item)}</td>)}</tr>;
  return <section className="stack" aria-live="polite" aria-label={t("Result")}>
    <p className={best.left <= 0 || best.result <= 0 ? "result loss" : "result gain"}>{best.left <= 0
      ? t("You would lose {amount} on each piece.", { amount: t.money(-best.left) })
      : best.result <= 0 ? t("You keep {amount} from each piece, but the ads take all of it.", { amount: t.money(best.left) })
        : t("You keep {amount} from each piece.", { amount: t.money(best.left) })}</p>
    {several && best.left > 0 && <p>{t("The best place for this product: {place}.", { place: t(PLACES[best.kind]) })}</p>}
    {best.left <= 0 && best.lowest_price !== null && <p className="note">{t("Sell it for at least {price} with VAT, or find a lower purchase price.", { price: t.money(best.lowest_price) })}</p>}
    <div className="grid narrow">
      <section className="card stat"><h2>{t("Money you need to start")}</h2><span className="value">{t.money(result.spend)}</span>
        <span className="hint">{t("{pieces} pieces and {ads} of ads", { pieces: body.quantity, ads: t.money(body.ads) })}</span></section>
      <section className="card stat"><h2>{t("When all pieces are sold")}</h2><span className="value">{t.money(best.result)}</span>
        <span className="hint">{best.pieces_back === null ? t("You do not get your money back.") : t("You have your money back after {n} of {all} pieces.", { n: best.pieces_back, all: body.quantity })}</span></section>
      <section className="card stat"><h2>{t("Most you can spend on ads")}</h2><span className="value">{t.money(best.most_ads)}</span>
        <span className="hint">{t("for these {pieces} pieces. Above it you lose money.", { pieces: body.quantity })}</span></section>
      <section className="card stat"><h2>{t("Most for one click")}</h2><span className="value">{t.money(best.most_per_click)}</span>
        <span className="hint">{t("when {n} of 100 visitors buy", { n: body.buyers_bps / 100 })}</span></section>
    </div>
    <div className="table-wrap"><table className="tight">
      <thead><tr><th>{t("One piece, each cost separately")}</th>{result.channels.map(item => <th key={item.kind} className="num">{t(PLACES[item.kind])}</th>)}</tr></thead>
      <tbody>
        {STEPS.map(([key, name]) => row(t(name), item => t.money(item.steps[key])))}
        {row(t("Stays with you before ads"), item => t.money(item.left), true)}
        {row(t("Margin"), item => t.percent(item.margin_percent / 100))}
        {row(t("Lowest price without a loss, with VAT"), item => (item.lowest_price === null ? "—" : t.money(item.lowest_price)))}
        {row(t("Price for a {margin}% margin, with VAT", { margin: result.target_percent }), item => (item.target_price === null ? "—" : t.money(item.target_price)))}
        <tr><td>{t("Result")}</td>{result.channels.map(item => <td key={item.kind} className="num"><State channel={item} /></td>)}</tr>
      </tbody></table></div>
  </section>;
}

export function Checker({ store, name, usual, items }: { store: number; name: string; usual: Usual; items: Idea[] }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  const saved = useAction();
  const [start, setStart] = useState<{ key: number; idea: Partial<ProductCheck> }>({ key: 0, idea: { name } });
  const [answer, setAnswer] = useState<{ body: ProductCheck; result: CheckResult } | null>(null);
  const idea = { vat: 23, quantity: 20, ads: 30_000, buyers_bps: 200, allegro_bps: null, amazon_bps: null, ...usual, ...start.idea };
  const amount = (field: string, label: string, value: number | null | undefined, options: { required?: boolean; max?: number; min?: number } = {}) =>
    <label className="field">{label}<input name={field} type="number" step="0.01" min={options.min ?? 0} max={options.max ?? 99_999}
      required={options.required ?? true} defaultValue={pln(value)} /></label>;

  return <>
    <section className="card stack" aria-labelledby="check-h"><h2 id="check-h">{t("Your numbers")}</h2>
      <form key={start.key} className="stack" onSubmit={event => {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        const body: ProductCheck = {
          name: String(fields.get("name")), cost: grosz(fields.get("cost")) ?? 0, price: grosz(fields.get("price")) ?? 0, vat: Number(fields.get("vat")),
          delivery: grosz(fields.get("delivery")) ?? 0, delivery_paid: grosz(fields.get("delivery_paid")) ?? 0, packaging: grosz(fields.get("packaging")) ?? 0,
          payment_bps: percent(fields.get("payment")) ?? 0, returns_percent: Number(fields.get("returns")), quantity: Number(fields.get("quantity")),
          ads: grosz(fields.get("ads")) ?? 0, buyers_bps: percent(fields.get("buyers")) ?? 200,
          allegro_bps: percent(fields.get("allegro")), amazon_bps: percent(fields.get("amazon")) };
        run(() => checkProduct(store, body), result => setAnswer({ body, result }));
      }} onChange={() => setAnswer(null)}>
        <div className="campaign-controls">
          <label className="field">{t("Product")}<input name="name" type="text" required maxLength={120} autoComplete="off" defaultValue={idea.name} /></label>
          {amount("cost", t("You buy it for (PLN, without VAT)"), idea.cost, { min: 0.01 })}
          {amount("price", t("You sell it for (PLN, with VAT)"), idea.price, { min: 0.01 })}
          <label className="field">{t("Pieces in the first order")}<input name="quantity" type="number" required min={1} max={100_000} step={1} defaultValue={idea.quantity} /></label>
          {amount("ads", t("Money for ads (PLN)"), idea.ads, { max: 9_999_999 })}
          {amount("allegro", t("Allegro fee (%, empty: not used)"), idea.allegro_bps, { required: false, max: 90 })}
          {amount("amazon", t("Amazon fee (%, empty: not used)"), idea.amazon_bps, { required: false, max: 90 })}
        </div>
        <More summary={t("Delivery, packaging, returns and VAT · taken from your shop")}><div className="campaign-controls">
          {amount("delivery", t("Delivery company, per order (PLN)"), idea.delivery)}
          {amount("delivery_paid", t("The shopper pays for delivery (PLN, with VAT)"), idea.delivery_paid)}
          {amount("packaging", t("Packaging per order (PLN)"), idea.packaging)}
          {amount("payment", t("Payment fee (%)"), idea.payment_bps, { max: 50 })}
          <label className="field">{t("Returned pieces (%)")}<input name="returns" type="number" required min={0} max={90} step={1} defaultValue={idea.returns_percent} /></label>
          {amount("buyers", t("How many of 100 visitors buy?"), idea.buyers_bps, { min: 0.01, max: 100 })}
          <label className="field">{t("VAT")}<select name="vat" defaultValue={idea.vat}>{VATS.map(value => <option key={value} value={value}>{value}%</option>)}</select></label>
        </div></More>
        <div className="row"><button className="primary" disabled={pending}>{pending ? t("Calculating…") : t("Show the result")}</button></div>
      </form>{notice}
      <p className="muted small">{t("Marketplace fees depend on the category and change. Read the current fee in your seller account and type it here.")}</p></section>
    {answer && <><Result body={answer.body} result={answer.result} />
      <div className="row"><button type="button" className="secondary" disabled={saved.pending}
        onClick={() => saved.run(() => saveIdea(store, answer.body), () => t("Saved. You find it in the list below."))}>{t("Save this product")}</button>{saved.notice}</div></>}
    {items.length > 0 && <section aria-labelledby="ideas-h"><h2 id="ideas-h">{t("Saved products")}</h2>
      <div className="table-wrap"><table className="cards">
        <thead><tr><th>{t("Product")}</th><th>{t("Best place")}</th><th className="num">{t("You keep per piece")}</th><th className="num">{t("Money you need to start")}</th>
          <th className="num">{t("When all pieces are sold")}</th><th className="num">{t("Most you can spend on ads")}</th><th>{t("Result")}</th><th>{t("Actions")}</th></tr></thead>
        <tbody>{items.map(item => {
          const best = item.channels.find(channel => channel.kind === item.best) ?? item.channels[0];
          return <tr key={item.id}><td><strong>{item.idea.name}</strong></td><td data-label={t("Best place")}>{t(PLACES[best.kind])}</td><td className="num" data-label={t("You keep per piece")}>{t.money(best.left)}</td><td className="num" data-label={t("Money you need to start")}>{t.money(item.spend)}</td>
            <td className="num" data-label={t("When all pieces are sold")}>{t.money(best.result)}</td><td className="num" data-label={t("Most you can spend on ads")}>{t.money(best.most_ads)}</td><td data-label={t("Result")}><State channel={best} /></td>
            <td data-label={t("Actions")}><div className="row"><button type="button" className="link-button dark" onClick={() => {
              setStart({ key: item.id, idea: item.idea });
              setAnswer({ body: item.idea, result: item });
              document.getElementById("check-h")?.scrollIntoView({ behavior: "smooth" });
            }}>{t("Open")}</button>
            <button type="button" className="link-button dark" disabled={saved.pending} onClick={() => {
              if (confirm(t("Delete {name}?", { name: item.idea.name }))) saved.run(() => deleteIdea(store, item.id), () => t("Deleted."));
            }}>{t("Delete")}</button></div></td></tr>;
        })}</tbody></table></div>{!answer && saved.notice}</section>}
  </>;
}
