import Link from "next/link";
import { getT } from "@/lib/locale";

/** Shown instead of a form that cannot work yet. */
export async function AiOff({ owner, children }: { owner: boolean; children: React.ReactNode }) {
  const t = await getT();
  return <section className="card stack" aria-labelledby="ai-off-h">
    <h2 id="ai-off-h">{t("Connect AI to use this page")}</h2>
    <p>{children}</p>
    {owner ? <><p className="muted">{t("You need a key from a provider such as OpenAI, Claude, Gemini or ChatLLM. You paste it once, and it takes about five minutes.")}</p>
      <div className="row"><Link className="button" href="/ai">{t("Connect AI")}</Link></div></>
      : <p className="muted">{t("Ask an owner of this store to connect AI.")}</p>}
  </section>;
}
