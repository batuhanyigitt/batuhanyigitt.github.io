import { cookies } from "next/headers";
import Link from "next/link";
import { NoStore, PageHead, Problem } from "@/components/blocks";
import { HowTo } from "@/components/how-to";
import { SourceBar } from "@/components/source";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import type { Source, Sources } from "@/lib/numbers";
import type { Plan } from "@/lib/simulation";
import { SimulationBoard } from "./board";

export const generateMetadata = () => titled(msg("Store simulation"));

type Start = { source: Source; sources: Sources; currency: string; saved: { cash?: number; estimate?: Partial<Plan> };
  values: Omit<Plan, "cash" | "season"> | null; days?: number; orders?: number; full_months?: number; no_cost?: number; season?: number[] | null };

export default async function SimulationPage({ searchParams }: { searchParams: Promise<{ mode?: string; source?: string }> }) {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const head = <PageHead title={t("Store simulation")}
    lead={t("What can happen to your shop in the next 3 to 12 months? Twelve situations, each tried 1,000 times: how often you earn, how often you lose, and how often the money runs out.")} />;
  if (store.role !== "owner") return <>{head}<p className="note">{t("Your role in this store cannot open this page.")}</p></>;
  const { mode, source: asked } = await searchParams;
  const wanted = asked ?? (await cookies()).get("ar_source")?.value;
  const start = await attempt<Start>(`/stores/${store.id}/numbers/simulation${wanted === "shop" || wanted === "file" ? `?source=${wanted}` : ""}`);
  if (start instanceof GatewayError) return <>{head}<Problem error={start} /></>;
  const known = start.source !== "example" && !!start.values;
  const real = mode === "real" || (mode !== "estimate" && known);
  // The simulation begins with the next calendar month in Poland.
  const [year, month] = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Warsaw", year: "numeric", month: "2-digit" }).format(new Date()).split("-").map(Number);

  return <>
    {head}
    <nav className="modes no-print" aria-label={t("Which numbers")}>
      <Link href="/simulation?mode=real" aria-current={real ? "page" : undefined}>{t("Real income and costs")}</Link>
      <Link href="/simulation?mode=estimate" aria-current={real ? undefined : "page"}>{t("My own estimate")}</Link>
    </nav>
    {real && <SourceBar key={store.id} store={store.id} source={start.source} sources={start.sources} path="/simulation" canConnect={store.currency === "PLN"} example={false} />}
    <div className="stack">
      <HowTo page="simulation" />
      {real && !known ? <section className="card stack"><h2>{t("No real numbers yet")}</h2>
        <p>{t("Connect your shop or upload a file with your orders above. Or type your own numbers, for example for a shop that you only plan.")}</p>
        <div className="row"><Link className="button" href="/simulation?mode=estimate">{t("Use my own estimate")}</Link></div></section>
        : <SimulationBoard key={`${store.id}-${real}-${start.source}-${start.sources.file?.saved_at}`} store={store.id} currency={start.currency} real={real}
          values={real ? start.values : null} saved={start.saved} curve={real ? start.season ?? null : null} days={start.days ?? 0} orders={start.orders ?? 0} fullMonths={start.full_months ?? 0} year={year} month={month} />}
    </div>
  </>;
}
