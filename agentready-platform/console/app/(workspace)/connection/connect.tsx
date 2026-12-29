"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useT } from "@/components/i18n";
import { connectorStatus, createConnectorKey, removeConnection, type ConnectorStatus } from "../readiness/actions";

type Made = { key?: string; url?: string; code?: string | null };

/** Three small steps in WordPress, and a sign that turns on by itself when the shop has called. */
export function ConnectStore({ store, domain, first }: { store: number; domain: string | null; first: ConnectorStatus }) {
  const t = useT();
  const router = useRouter();
  const [status, setStatus] = useState(first);
  const [made, setMade] = useState<Made | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const on = !!status.last_used_at;
  const waiting = !!status.key_created_at && !on;
  const orders = status.orders ?? 0;

  useEffect(() => {
    if (!waiting && !(on && !orders)) return; // ask until the shop has called and its first orders are here
    const timer = setInterval(async () => {
      if (document.hidden) return;
      const next = await connectorStatus(store).catch(() => null);
      if (!next || next.error) return;
      setStatus(next);
      if (next.last_used_at && !on) router.refresh();
    }, 3000);
    return () => clearInterval(timer);
  }, [waiting, on, orders, store, router]);

  async function act(work: () => Promise<Made & { error?: string }>) {
    setBusy(true); setError(""); setCopied(false);
    try {
      const result = await work();
      if (result.error) setError(result.error);
      else {
        setMade(result.key ? result : null);
        setStatus(await connectorStatus(store));
        router.refresh();
      }
    } catch { setError(t("The platform did not answer. Try again.")); } finally { setBusy(false); }
  }
  const admin = (page: string) => domain && <a className="button secondary" href={`https://${domain}/wp-admin/${page}`} target="_blank" rel="noopener noreferrer">{t("Open it in my WordPress")}</a>;
  const code = made?.code ?? null;

  const steps = <ol className="walk">
    <li><div><h3>{t("Install the plugin")}</h3>
      <p>{t("Download the file. In WordPress open Plugins, then Add plugin, then Upload plugin. Choose the file and press Install and then Activate.")}</p>
      <div className="row"><a className="button" href="/connection/plugin" download>{t("Download the plugin")}</a>{admin("plugin-install.php?tab=upload")}</div></div></li>
    <li><div><h3>{t("Copy your code")}</h3>
      <p>{t("The code belongs only to this store. It is shown once. A new code switches the old one off.")}</p>
      {code && <div className="code-line"><code>{code}</code><button type="button" className="primary" onClick={() => void navigator.clipboard.writeText(code).then(() => setCopied(true))}>
        {copied ? t("Copied") : t("Copy the code")}</button></div>}
      {made && !code && <><p className="alert">{t("This panel runs only on this computer, so a shop on the internet cannot reach it. Put the panel on an address with https first.")}</p>
        <details><summary>{t("For technical people: three lines for wp-config.php")}</summary><pre className="draft">{`define( 'AR_CATALOG_URL', '${made.url || "https://YOUR-AGENTREADY-ADDRESS"}' );
define( 'AR_CATALOG_STORE_ID', '${store}' );
define( 'AR_CATALOG_KEY', '${made.key}' );`}</pre></details></>}
      {!code && <div className="row"><button type="button" className="primary" disabled={busy} onClick={() => void act(() => createConnectorKey(store))}>
        {busy ? t("Creating…") : status.key_created_at ? t("Create a new code") : t("Create the code")}</button></div>}
      {error && <p className="alert" role="alert">{error}</p>}</div></li>
    <li><div><h3>{t("Paste it in WordPress")}</h3>
      <p>{t("Open WooCommerce, then AgentReady. Paste the code, tick the box and press Connect.")}</p>
      <div className="row">{admin("admin.php?page=agentready-connector")}</div></div></li>
  </ol>;

  return <>
    <section className={on ? "card link-state on" : waiting ? "card link-state wait" : "card link-state"} role="status">
      <span className="link-mark" aria-hidden="true">{on ? "✓" : ""}</span>
      <div><h2>{on ? t("Your shop is connected") : waiting ? t("Waiting for your shop…") : t("Not connected yet")}</h2>
        <p>{on ? `${orders ? t.n(orders, "{n} order has arrived.", "{n} orders have arrived.") : t("Orders arrive in a few minutes.")} ${t("Last contact {time}.", { time: t.when(status.last_used_at ?? null) })}`
          : waiting ? t("Paste the code in WordPress. This sign changes by itself, you do not have to reload the page.") : t("Follow the three steps. It takes about five minutes.")}</p></div>
      {on && <div className="row"><Link className="button" href="/costs/orders">{t("Next: enter what you pay")}</Link><Link href="/profit">{t("See the profit")}</Link></div>}
    </section>
    {on ? <details className="card more"><summary>{t("Connect again, or another WordPress")}</summary>{steps}</details> : <section className="card">{steps}</section>}
    {status.key_created_at && <section className="card stack"><h2>{t("Stop the connection")}</h2>
      <p className="muted">{t("After this the shop cannot send anything. The orders that are here stay, until you delete them.")}</p>
      <div className="row"><button type="button" className="secondary" disabled={busy} onClick={() => void act(() => removeConnection(store, "key"))}>{t("Disconnect store")}</button>
        {!!orders && <button type="button" className="danger" disabled={busy}
          onClick={() => { if (confirm(t("Delete all orders received from this store? This cannot be undone."))) void act(() => removeConnection(store, "orders")); }}>
          {t("Delete received orders")}</button>}</div></section>}
  </>;
}
