import Link from "next/link";
import { Badge, NoStore, PageHead, Problem } from "@/components/blocks";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { providerName } from "@/lib/ai";
import { KeyForm, RemoveKey } from "./key-form";
import { TestButton } from "./test-button";

export const generateMetadata = () => titled(msg("AI connection"));

type Status = { on: boolean; provider: string | null; model: string | null; monthly_calls: number; used_calls: number;
  key_end: string | null; can_save: boolean; base_url: string;
  usage: { purpose: string; calls: number; failed: number; input_tokens: number; output_tokens: number }[] };
const PURPOSES: Record<string, string> = {
  test: msg("Connection test"),
  explain_profit: msg("Profit explained"),
  explain_campaign: msg("Campaign explained"),
  report_chat: msg("Questions about a report"),
  knowledge: msg("Knowledge base answers"),
  reply: msg("Customer replies"),
  products: msg("Invented products"),
  ask: msg("Questions about the shop"),
  write: msg("Texts for the shop"),
  find_products: msg("Ideas for new products"),
};

export default async function AiPage() {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const head = <><PageHead title={t("AI connection")}
    lead={t("AI runs at the provider you choose, with your own key: ChatGPT, Claude, Gemini, ChatLLM and others. Every calculation also works without it.")} /></>;
  const status = await attempt<Status>(`/stores/${store.id}/ai`);
  if (status instanceof GatewayError) return <>{head}<Problem error={status} /></>;
  const uses: [string, string, string][] = [
    [t("Explain the profit or a campaign"), t("Totals and product names"), store.currency === "PLN" ? "/profit" : "/"],
    [t("Ask your shop"), t("Your question, and totals by day and by product, prices, stock, costs and campaigns. No order and no customer."), "/ask"],
    [t("Find a product"), t("Names, prices and sold pieces of your products, and your wish. No order and no profit."), "/grow"],
    [t("Write texts for the shop"), t("The product name and the facts that you type"), "/writer"],
    [t("Draft a reply to a customer"), t("The message without names, contacts and addresses, and your shop rules"), "/reply"],
  ];
  if (store.capabilities.knowledge) uses.push([t("Answer from the knowledge base"),
    t("The question and matching public or support documents. Internal documents stay here."), "/knowledge"]);
  if (store.kind === "test") uses.push([t("Invent test products"), t("Your one-line description of the shop"), "/products"]);
  return <>{head}<div className="stack">
    <section className="card stack" aria-labelledby="state-h">
      <h2 id="state-h">{status.on ? t("Connected") : t("Connect in three steps")}</h2>
      {status.on ? <>
        <dl className="facts">
          <div><dt>{t("Status")}</dt><dd><Badge tone="good">{t("On")}</Badge></dd></div>
          <div><dt>{t("Provider")}</dt><dd>{t(providerName(status.provider))}{status.base_url && <><br /><code>{new URL(status.base_url).host}</code></>}</dd></div>
          <div><dt>{t("Model")}</dt><dd><code>{status.model}</code></dd></div>
          <div><dt>{t("Calls this month, all stores")}</dt><dd>{t("{used} of {limit}", { used: status.used_calls, limit: status.monthly_calls })}</dd></div>
        </dl>
        <TestButton store={store.id} />
        {status.key_end ? <><p>{t("Your key ends with {end}.", { end: status.key_end })}</p><RemoveKey store={store.id} /></>
          : <p className="muted">{t("This key comes from the settings of the server.")}</p>}
        {status.can_save && <details className="more"><summary>{t("Change the key, the provider or the model")}</summary>
          <KeyForm key={`${status.provider}-${status.model}`} store={store.id} first={false} current={{ provider: status.provider, model: status.model, base_url: status.base_url, own: !!status.key_end }} /></details>}
      </> : <>
        <ol className="steps">
          <li>{t("Choose your provider below. The link under the key opens the page where keys are made.")}</li>
          <li>{t("Set a monthly limit there, so that you never pay more than you want.")}</li>
          <li>{t("Copy the key, paste it here and press the button. We try it with one small question.")}</li>
        </ol>
        {status.can_save ? <KeyForm store={store.id} first /> : <p className="note">{t("This server cannot store a key yet. Update the platform, then try again.")}</p>}
        <p className="muted small">{t("The key is stored encrypted and is never shown again. Do not send it to anyone.")}</p>
      </>}
    </section>
    <section aria-labelledby="sent-h"><h2 id="sent-h">{t("What is sent to the provider")}</h2>
      <div className="table-wrap"><table>
        <thead><tr><th>{t("Feature")}</th><th>{t("What leaves this platform")}</th></tr></thead>
        <tbody>{uses.map(([name, sent, href]) => <tr key={href}><td><Link href={href}>{name}</Link></td><td>{sent}</td></tr>)}</tbody>
      </table></div>
      <p className="muted small" style={{ marginTop: 8 }}>{t("An answer with a figure that is not in your data is refused and never shown.")}</p></section>
    {status.usage.length > 0 && <section aria-labelledby="usage-h"><h2 id="usage-h">{t("Used by this store this month")}</h2>
      <div className="table-wrap"><table>
        <thead><tr><th>{t("Feature")}</th><th className="num">{t("Calls")}</th><th className="num">{t("Failed")}</th>
          <th className="num">{t("Tokens sent")}</th><th className="num">{t("Tokens received")}</th></tr></thead>
        <tbody>{status.usage.map(row => <tr key={row.purpose}><td>{t(PURPOSES[row.purpose] ?? row.purpose)}</td><td className="num">{row.calls}</td>
          <td className="num">{row.failed}</td><td className="num">{row.input_tokens}</td><td className="num">{row.output_tokens}</td></tr>)}</tbody>
      </table></div></section>}
  </div></>;
}
