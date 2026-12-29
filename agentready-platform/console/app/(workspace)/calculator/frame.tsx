import { cookies } from "next/headers";
import Link from "next/link";
import { Filters, NoStore, PageHead, Problem } from "@/components/blocks";
import { HowTo } from "@/components/how-to";
import { SourceBar } from "@/components/source";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { getT } from "@/lib/locale";
import type { Numbers } from "@/lib/numbers";

const PERIODS = [7, 30, 90, 365];
export type Params = Promise<{ source?: string; days?: string }>;

/** What the calculators share: the choice of the numbers, the period, and what is not counted. */
export async function Frame({ path, title, lead, guide, params, children }: { path: string; title: string; lead: string; guide: "orders" | "shipping" | "analysis";
  params: Params; children: (data: Numbers) => React.ReactNode }) {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const head = <PageHead title={title} lead={lead} />;
  if (store.role !== "owner") return <>{head}<p className="note">{t("Your role in this store cannot open this page.")}</p></>;
  const { source: asked, days: typed } = await params;
  const wanted = asked ?? (await cookies()).get("ar_source")?.value;
  const source = ["shop", "file", "example"].find((value) => value === wanted);
  const days = typed !== undefined && [0, ...PERIODS].includes(Number(typed)) ? Number(typed) : source === "file" ? 0 : 30;
  const data = await attempt<Numbers>(`/stores/${store.id}/numbers?${new URLSearchParams({ days: String(days), ...(source ? { source } : {}) })}`);
  if (data instanceof GatewayError) return <>{head}<Problem error={data} /></>;
  const link = (value: number) => ({ href: `${path}?source=${data.source}&days=${value}`, value: String(value), label: value ? t("Last {days} days", { days: value }) : t("Everything") });
  return <>
    {head}
    <SourceBar key={store.id} store={store.id} source={data.source} sources={data.sources} path={path} canConnect={store.currency === "PLN"} />
    <Filters current={String(days)} items={[...PERIODS.map(link), ...(data.source === "example" ? [] : [link(0)])]} />
    <div className="stack">
      <HowTo page={guide} />
      {data.no_cost > 0 && <p className="note">{t.n(data.no_cost, "{n} order is not counted, because a product in it has no cost.", "{n} orders are not counted, because a product in them has no cost.")}{" "}
        {data.missing.length > 0 && t("Missing: {products}.", { products: data.missing.join(", ") })}{" "}
        {data.source === "shop" && <Link href={store.kind === "test" ? "/products" : "/costs/orders"}>{t("Enter the costs")}</Link>}</p>}
      {data.hidden > 0 && <p className="note">{t("Only the newest {n} orders are shown. Choose fewer days.", { n: data.orders.length })}</p>}
      {data.orders.length ? <div key={`${data.source}-${days}-${data.sources.file?.saved_at}`} className="stack">{children(data)}</div>
        : <section className="card"><p>{t("There are no orders in these days. Choose more days or other numbers.")}</p></section>}
    </div>
  </>;
}
