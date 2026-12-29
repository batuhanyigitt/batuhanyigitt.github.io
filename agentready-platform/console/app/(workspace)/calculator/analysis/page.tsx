import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { Frame, type Params } from "../frame";
import { AnalysisBoard } from "./analysis-board";

export const generateMetadata = () => titled(msg("30-day analysis"));

export default async function AnalysisPage({ searchParams }: { searchParams: Params }) {
  const t = await getT();
  return <Frame path="/calculator/analysis" guide="analysis" params={searchParams} title={t("30-day analysis")}
    lead={t("The last days of your sales at a glance: what changed, what earns, what runs out, and what to do next.")}>
    {(data) => <AnalysisBoard data={data} />}</Frame>;
}
