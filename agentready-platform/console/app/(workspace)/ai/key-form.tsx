"use client";

import { useState } from "react";
import { useAction } from "@/components/action";
import { useT } from "@/components/i18n";
import { guessProvider, PROVIDERS } from "@/lib/ai";
import { listModels, removeAiKey, saveAiKey } from "./actions";

export type Current = { provider: string | null; model: string | null; base_url: string; own: boolean };

/** The key goes to the server once and never comes back to the browser. */
export function KeyForm({ store, first, current }: { store: number; first: boolean; current?: Current }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  const search = useAction();
  const [provider, setProvider] = useState(current?.own && current.provider ? current.provider : "openai");
  const [key, setKey] = useState("");
  const [address, setAddress] = useState(current?.base_url ?? "");
  const [model, setModel] = useState(current?.own ? current.model ?? "" : "");
  const [models, setModels] = useState<string[] | null>(null);
  const chosen = PROVIDERS.find(item => item.id === provider) ?? PROVIDERS[0];
  const saved = !!current?.own && current.provider === provider && (provider !== "other" || current.base_url === address);
  const change = (next: string) => { setProvider(next); setModel(""); setModels(null); };

  return <form className="stack" autoComplete="off" onSubmit={event => {
    event.preventDefault();
    run(() => saveAiKey(store, { provider, key, base_url: provider === "other" ? address : "", model }), () => { setKey(""); return t("The key works and is saved. AI is on."); });
  }}>
    <div className="campaign-controls">
      <label className="field">{t("Provider")}<select value={provider} onChange={event => change(event.target.value)}>
        {PROVIDERS.map(item => <option key={item.id} value={item.id}>{t(item.name)}</option>)}</select></label>
      {provider === "other" && <label className="field">{t("Address of the API")}<input type="text" inputMode="url" required maxLength={500} value={address} placeholder="https://api.example.com/v1"
        onChange={event => { setAddress(event.target.value); setModels(null); }} /></label>}
      <label className="field">{saved ? t("API key (empty: keep the saved key)") : t("API key")}
        <input name="key" type="password" required={!saved} maxLength={500} autoComplete="off" spellCheck={false} value={key}
          onChange={event => { setKey(event.target.value); const found = guessProvider(event.target.value); if (found && found !== provider) change(found); }} /></label>
    </div>
    {chosen.note && <p className="muted small">{t(chosen.note)}</p>}
    {chosen.keys && <p className="small"><a href={chosen.keys} target="_blank" rel="noreferrer">{t("Create a key at {provider}", { provider: chosen.name })} ↗</a></p>}
    <div className="campaign-controls">
      <label className="field">{chosen.model ? t("Model (empty: {model})", { model: chosen.model }) : t("Model")}
        {models?.length ? <select value={model} onChange={event => setModel(event.target.value)}>
          <option value="">{chosen.model ? t("Usual model: {model}", { model: chosen.model }) : t("Choose a model")}</option>
          {[...new Set(model ? [model, ...models] : models)].map(name => <option key={name} value={name}>{name}</option>)}</select>
          : <input type="text" required={!chosen.model} maxLength={200} spellCheck={false} value={model} onChange={event => setModel(event.target.value.trim())} />}</label>
      <button type="button" className="secondary" disabled={search.pending || (!key && !saved)} onClick={() => search.run(
        () => listModels(store, { provider, key, base_url: provider === "other" ? address : "" }), data => {
          setModels(data.models);
          return data.models.length ? undefined : t("This provider sent no list. Write the name of the model from its page.");
        })}>{search.pending ? t("Loading…") : t("Show the models")}</button>
    </div>
    {search.notice}
    <div className="row"><button className={first ? "primary" : "secondary"} disabled={pending}>{pending ? t("Trying the key…") : t("Try and save the key")}</button></div>
    {notice}
  </form>;
}

export function RemoveKey({ store }: { store: number }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  return <><button type="button" className="link-button dark" disabled={pending} onClick={() => {
    if (confirm(t("Remove the key? The AI pages stop working."))) run(() => removeAiKey(store), () => undefined);
  }}>{t("Remove the key")}</button>{notice}</>;
}
