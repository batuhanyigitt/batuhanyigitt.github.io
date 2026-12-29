"use client";

import { useActionState } from "react";
import { ask } from "./actions";
import { useT } from "@/components/i18n";
import { msg } from "@/lib/i18n";

const CLEARANCE: Record<string, string> = {
  customer: msg("public documents only"),
  support_agent: msg("public and support documents"),
  staff: msg("all documents, including internal ones"),
};

export default function AskForm({ initialQuestion, initialView, teamClearance }: {
  initialQuestion: string; initialView: "team" | "customer"; teamClearance: string;
}) {
  const t = useT();
  const [state, submit, pending] = useActionState(ask, { error: null, answer: null, question: initialQuestion });
  const answer = state.answer;
  return (
    <div className="stack">
      <form action={submit} className="card form" style={{ maxWidth: "none" }}>
        <div className="field">
          <label htmlFor="question">{t("Question")}</label>
          <textarea id="question" name="question" rows={3} maxLength={2000} required defaultValue={state.question} />
        </div>
        <div className="row" style={{ alignItems: "flex-start", gap: 24 }}>
          <div className="field" style={{ minWidth: 160 }}>
            <label htmlFor="language">{t("Answer language")}</label>
            <select id="language" name="language" defaultValue={state.language ?? "en"}>
              <option value="en">{t("English")}</option>
              <option value="de">{t("German")}</option>
              <option value="pl">{t("Polish")}</option>
              <option value="tr">{t("Turkish")}</option>
            </select>
          </div>
          <fieldset>
            <legend>{t("Answer as")}</legend>
            <label className="choice">
              <input type="radio" name="view" value="team" defaultChecked={(state.view ?? initialView) === "team"} />
              <span>{t("My role")}{" "}<span className="muted">({t(CLEARANCE[teamClearance])})</span></span>
            </label>
            <label className="choice">
              <input type="radio" name="view" value="customer" defaultChecked={(state.view ?? initialView) === "customer"} />
              <span>{t("A customer")}{" "}<span className="muted">({t(CLEARANCE.customer)})</span></span>
            </label>
          </fieldset>
        </div>
        <div className="row">
          <button className="primary" type="submit" disabled={pending}>{pending ? t("Searching…") : t("Ask")}</button>
        </div>
        {state.error && <p className="alert" role="alert">{state.error}</p>}
      </form>

      {answer && (
        <section className="card" aria-live="polite" aria-labelledby="answer-h">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2 id="answer-h" style={{ margin: 0 }}>{t("Answer")}</h2>
            <span className="row">{answer.status === "answered" && <span className="badge">{answer.written ? t("Written by AI") : t("Copied from the documents")}</span>}
              <span className="badge">{t("Searched {documents}", { documents: t(CLEARANCE[answer.clearance] ?? answer.clearance) })}</span></span>
          </div>
          {answer.status === "insufficient_evidence" ? (
            <p className="note" style={{ marginTop: 12 }}>
              {t("The documents you may read do not answer this. Nothing was guessed.")}
            </p>
          ) : (
            <div style={{ marginTop: 12 }}>
              {answer.claims.map((claim, index) => (
                <div className="claim" key={index}>
                  <p>{claim.text}</p>
                  <p className="row small" style={{ marginTop: 4 }}>
                    {claim.chunk_ids.map((id) => <span className="badge good" key={id}>{id}</span>)}
                  </p>
                </div>
              ))}
              {!answer.written && <p className="muted small" style={{ marginTop: 12 }}>
                {t("Copied word for word, in the language of the document. With the AI connection on, the answer is written in the language of the question.")}
              </p>}
              <details style={{ marginTop: 16 }}>
                <summary>{t("Show the cited passages")}</summary>
                <div className="stack">
                  {Object.entries(answer.sources).map(([id, text]) => (
                    <div key={id}>
                      <p className="small"><strong>{id}</strong></p>
                      <p className="passage">{text}</p>
                    </div>
                  ))}
                </div>
              </details>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
