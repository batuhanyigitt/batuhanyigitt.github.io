import Link from "next/link";
import { Badge, NoStore, PageHead, Problem } from "@/components/blocks";
import { HowTo } from "@/components/how-to";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg, type Translate } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { CampaignForm, CampaignTools } from "./forms";

export const generateMetadata = () => titled(msg("Did my sale pay off?"));

type Totals = { orders: number; revenue: number; profit: number };
type Campaign = { id: number; name: string; kind: "percent" | "fixed" | "free_shipping" | "other"; value: number; ad_spend: number;
  starts: string; ends: string; status: "planned" | "running" | "finished";
  result: { days: number; last: string; before: Totals; during: Totals; change: number; comparable: boolean } | null };

const plus = (day: string, days: number) => new Date(Date.parse(day + "T00:00:00Z") + days * 86_400_000).toISOString().slice(0, 10);

function offer({ kind, value }: Campaign, t: Translate): string {
  return kind === "percent" ? t("{value}% off", { value }) : kind === "fixed" ? t("{amount} off the basket", { amount: t.money(value) })
    : kind === "free_shipping" ? t("Free delivery") : t("Something else");
}

function Result({ campaign, t }: { campaign: Campaign; t: Translate }) {
  const result = campaign.result;
  if (campaign.status === "planned") return <p>{t("Starts on {date}. The result appears here from the first day.", { date: t.day(campaign.starts) })}</p>;
  if (!result) return <p>{t("The days before this campaign are more than 90 days ago, so there is nothing to compare with.")}</p>;
  const rows: [string, string, string][] = [
    [t("Orders"), String(result.before.orders), String(result.during.orders)],
    [t("Sales without VAT"), t.money(result.before.revenue), t.money(result.during.revenue)],
    [t("Profit"), t.money(result.before.profit), t.money(result.during.profit)]];
  if (campaign.ad_spend) rows.push([t("Ads for this campaign"), "—", t.money(-campaign.ad_spend)]);
  return <>
    {result.comparable ? <p className={result.change < 0 ? "alert" : "note"}><strong>{result.change < 0
      ? t("You earned {amount} less than in the {days} days before.", { amount: t.money(-result.change), days: result.days })
      : t("You earned {amount} more than in the {days} days before.", { amount: t.money(result.change), days: result.days })}</strong></p>
      : <p className="note">{t("There were no orders in the {days} days before, so there is nothing to compare with.", { days: result.days })}</p>}
    <div className="table-wrap"><table>
      <thead><tr><th>{t("Result")}</th><th className="num">{t("{days} days before", { days: result.days })}</th><th className="num">{t("Campaign")}</th></tr></thead>
      <tbody>{rows.map(([label, before, during]) => <tr key={label}><td>{label}</td><td className="num">{before}</td><td className="num">{during}</td></tr>)}</tbody>
    </table></div>
  </>;
}

export default async function CampaignsPage() {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const head = <><PageHead title={t("Did my sale pay off?")}
    lead={t("Save a campaign and see what it really earned, next to the same number of days before it.")} /></>;
  const data = await attempt<{ items: Campaign[]; today: string }>(`/stores/${store.id}/campaigns`);
  if (data instanceof GatewayError) return <>{head}<Problem error={data} /></>;
  const test = store.kind === "test";
  const add = <section className="card stack" aria-labelledby="new-h"><h2 id="new-h">{t("Add a campaign")}</h2>
      <CampaignForm store={store.id} from={test ? plus(data.today, -6) : data.today} until={test ? data.today : plus(data.today, 6)} />
      <p className="muted small">{t("This does not create a coupon in your shop.")} <Link href="/campaigns/check">{t("Try the discount first")}</Link></p></section>;
  return <>{head}<div className="stack" key={store.id}>
    {data.items.length > 0 && <HowTo page="results" />}
    {!data.items.length && add}
    {data.items.map(campaign => <section key={campaign.id} className="card stack" aria-labelledby={`c-${campaign.id}`}>
      <div className="row between"><h2 id={`c-${campaign.id}`} style={{ margin: 0 }}>{campaign.name}</h2>
        <Badge tone={campaign.status === "running" ? "good" : undefined}>{campaign.status === "planned" ? t("Planned") : campaign.status === "running" ? t("Running") : t("Finished")}</Badge></div>
      <p>{offer(campaign, t)} · {t.day(campaign.starts)} – {t.day(campaign.ends)}</p>
      <Result campaign={campaign} t={t} />
      <CampaignTools store={store.id} id={campaign.id} name={campaign.name} simulate={test && campaign.status !== "planned"} />
    </section>)}
    {data.items.length > 0 && add}
    {data.items.length > 0 && <p className="muted small">{t("Sales also change because of the season, weekends and other ads. One comparison is a sign, not a proof.")}</p>}
  </div></>;
}
