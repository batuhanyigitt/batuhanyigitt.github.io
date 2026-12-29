import { Badge, NoStore, PageHead, Problem } from "@/components/blocks";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg, type Translate } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";

export const generateMetadata = () => titled(msg("Runs and evaluations"));

type Executions = {
  jobs: { job_id: number; kind: string; status: string; attempts: number; max_attempts: number; last_error: string | null;
    created_at: string }[];
  llm_calls: { call_id: number; purpose: string; provider: string; model: string; outcome: string; latency_ms: number;
    input_tokens: number | null; output_tokens: number | null; cost_estimate: string | null; created_at: string }[];
};
type Evals = { items: { suite: string; mode: string; file: string; metrics: Record<string, string | number | boolean | null> }[] };

const SUITES: Record<string, string> = { orders: msg("Order risk review"), triage: msg("Support ticket triage"), tools: msg("Tool calling") };

function metric(t: Translate, value: string | number | boolean | null): string {
  if (typeof value === "number" && value >= 0 && value <= 1 && !Number.isInteger(value)) return t.percent(value);
  if (typeof value === "boolean") return value ? t("Yes") : t("No");
  return value === null ? "—" : String(value);
}

export default async function RunsPage() {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const [runs, evals] = await Promise.all([
    attempt<Executions>(`/stores/${store.id}/executions?limit=25`),
    attempt<Evals>(`/stores/${store.id}/evals`),
  ]);

  return (
    <>
      <PageHead title={t("Runs and evaluations")}
        lead={t("Background jobs, model calls with their latency and cost, and the latest evaluation report for each suite.")} />
      <div className="stack">
        <section aria-labelledby="jobs-h">
          <h2 id="jobs-h">{t("Jobs")}</h2>
          {runs instanceof GatewayError ? <Problem error={runs} /> : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>{t("Job")}</th><th>{t("Type")}</th><th>{t("Status")}</th><th className="num">{t("Attempts")}</th><th>{t("Last error")}</th><th>{t("Created")}</th></tr></thead>
                <tbody>
                  {runs.jobs.map((job) => (
                    <tr key={job.job_id}>
                      <td>#{job.job_id}</td><td>{t.label(job.kind)}</td>
                      <td><Badge tone={job.status === "done" ? "good" : job.status === "dead" ? "bad" : "warn"}>{t.label(job.status)}</Badge></td>
                      <td className="num">{job.attempts}/{job.max_attempts}</td>
                      <td className="small">{job.last_error ?? "—"}</td><td>{t.when(job.created_at)}</td>
                    </tr>
                  ))}
                  {runs.jobs.length === 0 && <tr><td colSpan={6} className="muted">{t("No jobs yet.")}</td></tr>}
                </tbody>
              </table>
            </div>
          )}
        </section>
        {!(runs instanceof GatewayError) && (
          <section aria-labelledby="calls-h">
            <h2 id="calls-h">{t("Model calls")}</h2>
            <div className="table-wrap">
              <table>
                <thead><tr><th>{t("Purpose")}</th><th>{t("Provider · model")}</th><th>{t("Outcome")}</th><th className="num">{t("Latency")}</th>
                  <th className="num">{t("Tokens in / out")}</th><th className="num">{t("Cost (USD)")}</th><th>{t("When")}</th></tr></thead>
                <tbody>
                  {runs.llm_calls.map((call) => (
                    <tr key={call.call_id}>
                      <td>{t.label(call.purpose)}</td><td>{call.provider} · {call.model}</td><td>{call.outcome}</td>
                      <td className="num">{t("{latency_ms} ms", { latency_ms: call.latency_ms })}</td>
                      <td className="num">{call.input_tokens ?? "—"} / {call.output_tokens ?? "—"}</td>
                      <td className="num">{call.cost_estimate ?? "—"}</td><td>{t.when(call.created_at)}</td>
                    </tr>
                  ))}
                  {runs.llm_calls.length === 0 && (
                    <tr><td colSpan={7} className="muted">{t("No model calls. The offline baseline is running.")}</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>
        )}
        <section aria-labelledby="evals-h">
          <h2 id="evals-h">{t("Evaluations")}</h2>
          {evals instanceof GatewayError ? <Problem error={evals} /> : (
            <div className="grid">
              {evals.items.map((report) => (
                <article className="card" key={report.file}>
                  <h3>{t(SUITES[report.suite] ?? report.suite)}</h3>
                  <p className="row small" style={{ margin: "6px 0 10px" }}>
                    <Badge tone={report.mode.startsWith("live") ? "warn" : undefined}>
                      {report.mode.startsWith("live") ? t("Live model") : t("Baseline (no LLM)")}
                    </Badge>
                  </p>
                  <dl className="facts" style={{ gridTemplateColumns: "1fr 1fr" }}>
                    {Object.entries(report.metrics).slice(0, 8).map(([key, value]) => (
                      <div key={key}><dt>{t.label(key)}</dt><dd>{metric(t, value)}</dd></div>
                    ))}
                  </dl>
                </article>
              ))}
              {evals.items.length === 0 && <p className="muted">{t("No evaluation reports yet.")}</p>}
            </div>
          )}
        </section>
      </div>
    </>
  );
}
