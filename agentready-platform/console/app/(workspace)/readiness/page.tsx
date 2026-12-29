import Link from "next/link";
import { Badge, NoStore, PageHead, Problem } from "@/components/blocks";
import { attempt, GatewayError, workspace, type Store } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { revoke } from "./actions";
import { AgainButton, CheckForm } from "./check-form";

export const generateMetadata = () => titled(msg("Storefront readiness"));

type Report = { id: number; host: string; checks: Record<string, string>; sample: boolean; created_at: string; passed: number; total: number };
type Reports = { store: Store; reports: Report[] };

/** Each check as a question that a shop owner would ask, with what a "no" means and what to do then. */
const QUESTIONS = [
  { key: "store_api", ask: msg("Can an assistant find your product list?"),
    yes: msg("Yes. Your shop shows its public product list to programs, not only to people."),
    no: msg("No. An assistant that visits your shop gets no product list, so it recommends other shops."),
    todo: [msg("Open your shop address with /wp-json/ at the end. You should see a page full of technical text."),
      msg("If you see an error, a security plugin or your hosting blocks it. Ask them to allow the WooCommerce Store API (wc/store/v1).")] },
  { key: "product", ask: msg("Can it read a product, its price and its stock?"),
    yes: msg("Yes. The first product came back with its name, price, currency and stock."),
    no: msg("No. An assistant cannot tell a customer what a product costs or whether you have it."),
    todo: [msg("Check that at least one product is published and has a price."), msg("Open the product in WooCommerce and fill in the price and the stock.")] },
  { key: "ucp", ask: msg("Can it see how to buy from you?"),
    yes: msg("Yes. Your shop has a public file that tells assistants how to order (a UCP profile)."),
    no: msg("Not yet. This is new, and many shops do not have it. Customers still buy on your website as usual."),
    todo: [msg("You need this only when you want customers to buy inside an AI assistant."),
      msg("Then ask the person who looks after your shop for a UCP profile at /.well-known/ucp.")] },
] as const;

const unclear = (code: string | undefined) => !code || code === "timeout" || code === "network_error";

export default async function ReadinessPage() {
  const t = await getT();
  const { me, store } = await workspace();
  if (!store) return <NoStore />;
  const data = await attempt<Reports>(`/stores/${store.id}/readiness`);
  const head = <PageHead title={t("Storefront readiness")}
    lead={t("More and more people ask an AI assistant such as ChatGPT what to buy. This page checks whether such an assistant can read your shop, and says what to repair.")} />;
  if (data instanceof GatewayError) return <>{head}<Problem error={data} /></>;

  const allowed = data.store.readiness_authorization, latest = data.reports[0] as Report | undefined;
  const real = data.reports.find((report) => !report.sample);
  const shown = real ?? latest, owner = store.role === "owner";
  const answers = shown ? QUESTIONS.map((question) => ({ ...question, code: shown.checks[question.key] })) : [];
  const lost = answers.length > 0 && answers.every((item) => unclear(item.code));
  const [list, product, buy] = answers.map((item) => item.code === "ok");
  const verdict = lost ? t("We could not reach the shop. Check the address and try again.")
    : list && product && buy ? t("An assistant can find your products, tell their prices and see how to buy.")
      : list && product ? t("An assistant can find your products and tell their prices. It cannot buy from you by itself yet.")
        : t("An assistant cannot read your shop properly. Start with the first “No” below.");

  return <>
    {head}
    <div className="stack">
      {!real && <section className="card stack" aria-labelledby="start-h"><h2 id="start-h">{t("Check your shop in one minute")}</h2>
        <ol className="guide">
          <li className="next"><span aria-hidden="true">1</span><div><strong>{t("Type the address of your shop")}</strong><p>{t("It must be on the internet, with https. A shop on your own computer cannot be checked.")}</p></div></li>
          <li><span aria-hidden="true">2</span><div><strong>{t("Press “Check my shop”")}</strong><p>{t("We open three public pages, like a visitor. We log in nowhere, buy nothing and change nothing.")}</p></div></li>
          <li><span aria-hidden="true">3</span><div><strong>{t("Read three answers")}</strong><p>{t("Each answer says yes or no, what it means, and what to do.")}</p></div></li>
        </ol>
        {owner ? allowed ? <><p>{t("Shop: {domain}", { domain: data.store.domain })}</p><AgainButton /></> : <CheckForm domain={data.store.domain} name={me.user.name} /> : allowed ? <AgainButton /> : <p className="note">{t("Only an owner can start the first check.")}</p>}
      </section>}

      {shown && <section className="card stack" aria-labelledby="result-h">
        {shown.sample && <p className="note">{t("This is an example with invented answers, so that you can see what a result looks like.")}</p>}
        <div className="score"><strong aria-hidden="true">{shown.passed}<small>/{shown.total}</small></strong>
          <div><h2 id="result-h">{t("{passed} of {total} answers are “Yes”", { passed: shown.passed, total: shown.total })}</h2><p className="result">{verdict}</p>
            <p className="muted small">{shown.host} · {t.when(shown.created_at)}</p></div></div>
        {real && allowed && <AgainButton />}
        {real && !allowed && owner && <CheckForm domain={data.store.domain} name={me.user.name} />}
      </section>}

      {answers.map((item) => <section key={item.key} className="card stack answer" aria-labelledby={`${item.key}-h`}>
        <div className="row between"><h2 id={`${item.key}-h`}>{t(item.ask)}</h2>
          {item.code === "ok" ? <Badge tone="good">{t("Yes")}</Badge> : unclear(item.code) ? <Badge>{t("We could not check")}</Badge> : <Badge tone={item.key === "ucp" ? "warn" : "bad"}>{item.key === "ucp" ? t("Not yet") : t("No")}</Badge>}</div>
        <p>{item.code === "ok" ? t(item.yes) : unclear(item.code) ? t("The shop did not answer in time. This says nothing about your shop. Try again later.")
          : item.code === "empty_catalog" ? t("No. Your shop answered, but it has no public product.") : t(item.no)}</p>
        {item.code !== "ok" && !unclear(item.code) && <div><h3>{t("What to do")}</h3><ol className="steps">{item.todo.map((step) => <li key={step}>{t(step)}</li>)}</ol></div>}
      </section>)}

      {data.reports.length > 1 && <details className="card more"><summary>{t("Earlier checks")}</summary><div className="table-wrap"><table>
        <thead><tr><th>{t("When")}</th><th>{t("Shop")}</th><th className="num">{t("Answers “Yes”")}</th><th>{t("Report")}</th></tr></thead>
        <tbody>{data.reports.map((report) => <tr key={report.id}><td>{t.when(report.created_at)} {report.sample && <Badge>{t("Example")}</Badge>}</td><td>{report.host}</td>
          <td className="num">{report.passed}/{report.total}</td><td><a href={`/readiness/report/${report.id}`} target="_blank" rel="noopener">{t("Open to print")}</a></td></tr>)}</tbody></table></div></details>}
      {allowed && <details className="card more"><summary>{t("Permission for the check")}</summary>
        <p>{t("{domain} · allowed by {by}, {at}", { domain: data.store.domain, by: allowed.by, at: t.when(allowed.at) })}</p>
        {owner && <form action={revoke} style={{ marginTop: 12 }}><button className="secondary">{t("Take the permission back")}</button></form>}</details>}
      {owner && <p>{t("Do you want to compare prices and delivery texts with another shop?")} <Link href="/analyzer">{t("Open the store analyzer →")}</Link></p>}
    </div>
  </>;
}
