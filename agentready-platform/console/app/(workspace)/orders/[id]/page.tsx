import Link from "next/link";
import { notFound } from "next/navigation";
import { Badge, NoStore, PageHead, Problem } from "@/components/blocks";
import { Checks, Decision, Reason, WhoAndWhere, type Decided, type Flag, type People } from "@/components/order";
import { validId } from "@/lib/format";
import { attempt, can, GatewayError, OPERATIONS, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { CHECKS, isOpen, orderState, SHOP_STATUS, waits } from "@/lib/reviews";
import DecisionForm from "../../reviews/[id]/decision-form";
import { StopForm } from "./stop-form";

export const generateMetadata = () => titled(msg("Order"));

type Order = People & {
  order_id: number; number: string | null; status: string; route: string | null; currency: string; created_at: string | null; payment_method: string | null;
  total: string; shipping_total: string | null; fees_total: string | null; tax_total: string | null; discount_total: string | null;
  lines: { name: string; sku: string; quantity: number; unit_price: string; line_total: string }[];
  review: { id: number; status: "pending" | "approved" | "rejected" } | null;
  checks: (Flag & { ok: boolean })[];
  decision: (Decided & { flags: Flag[] }) | null;
};

const PLACES = "GeoNames, CC BY 4.0"; // i18n-ignore: a name and its licence
const PAYMENTS: Record<string, string> = { cod: msg("Cash on delivery"), bacs: msg("Bank transfer"), cheque: msg("Cheque") };

export default async function OrderPage({ params }: { params: Promise<{ id: string }> }) {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const id = validId((await params).id);
  if (!id) notFound();
  const order = await attempt<Order>(`/stores/${store.id}/orders/${id}`);
  if (order instanceof GatewayError) {
    if (order.status === 404) notFound();
    return <><p><Link href="/orders">{t("← Orders")}</Link></p><Problem error={order} /></>;
  }
  const state = orderState(order);
  const found = order.checks.filter((check) => !check.ok).length;
  const amount = (value: string | null) => `${Number(value ?? 0).toFixed(2)} ${order.currency}`;
  const extras = [[t("Delivery"), order.shipping_total], [t("Fees"), order.fees_total], [t("VAT"), order.tax_total]] as const;
  const manual = order.decision?.flags.find((flag) => flag.code === "MANUAL_STOP");

  return (
    <>
      <PageHead back={{ href: "/orders", label: t("← Orders") }} title={t("Order #{order_id}", { order_id: id })} lead={t("Ordered {time}", { time: t.when(order.created_at) })}>
        <Badge tone={state.tone}>{t(state.text)}</Badge>
      </PageHead>
      <div className="with-side"><div className="stack">
        <section className="card stack" aria-labelledby="checks-h">
          <h2 id="checks-h">{found ? t.n(found, "{n} thing to look at", "{n} things to look at") : t("Nothing unusual found")}</h2>
          <Checks checks={order.checks} passed={CHECKS} />
          {manual && waits(order) && <ul className="checks"><li className="found"><Badge tone="bad">{t("Look")}</Badge> <ul className="plain"><Reason flag={manual} /></ul></li></ul>}
          <p className="muted small">{t("The checks compare the address with a list of postcodes and towns (Poland, Germany, Czechia, Slovakia, Austria). An invented street in a real town can still pass, so look at the address yourself.")}{" "}
            {t("Postcodes and towns:")} <a href="https://www.geonames.org" target="_blank" rel="noopener noreferrer">{PLACES}</a></p>
        </section>
        <section className="card stack" aria-labelledby="who-h">
          <h2 id="who-h">{t("Who ordered, and where it goes")}</h2>
          <WhoAndWhere order={order} />
        </section>
        <section className="card stack" aria-labelledby="items-h">
          <h2 id="items-h">{t("Products")}</h2>
          <table className="cards">
            <thead><tr><th>{t("Product")}</th><th className="num">{t("Pieces")}</th><th className="num">{t("Price")}</th><th className="num">{t("Together")}</th></tr></thead>
            <tbody>
              {order.lines.map((line, index) => <tr key={index}>
                <td>{line.name}<br /><span className="muted small">{line.sku}</span></td>
                <td className="num" data-label={t("Pieces")}>{line.quantity}</td>
                <td className="num" data-label={t("Price")}>{amount(line.unit_price)}</td>
                <td className="num" data-label={t("Together")}>{amount(line.line_total)}</td></tr>)}
              {extras.filter(([, value]) => Number(value)).map(([name, value]) => <tr key={name}><td colSpan={3}>{name}</td><td className="num">{amount(value)}</td></tr>)}
              <tr><td colSpan={3}><strong>{t("Total")}</strong></td><td className="num"><strong>{amount(order.total)}</strong></td></tr>
            </tbody>
          </table>
          <p className="muted">{t("Payment")}: {t(PAYMENTS[order.payment_method ?? ""] ?? order.payment_method ?? "—")} · {t("WooCommerce status")}: {t(SHOP_STATUS[order.status] ?? order.status)}</p>
        </section></div>
        {(waits(order) || order.decision?.by || isOpen(order)) && <section className={waits(order) ? "card stack side ask" : "card stack side"} aria-labelledby="decision-h">
          <h2 id="decision-h">{waits(order) ? t("Your decision") : order.decision?.by ? t("Decision") : t("Something is wrong with this order?")}</h2>
          {waits(order) && order.review ? (can(store, ...OPERATIONS)
            ? <DecisionForm id={String(order.review.id)} order={id} /> : <p className="muted">{t("Waiting for an operator.")}</p>) : <>
            {order.decision?.by && <Decision decision={order.decision} status={order.status} paid={order.payment_method !== "cod"} mayAct={can(store, ...OPERATIONS)} />}
            {isOpen(order) && can(store, ...OPERATIONS) && order.decision?.status !== "rejected" && <>
              <p>{t("Stop it, and nobody sends it before you decide. In WooCommerce it goes on hold.")}</p>
              <StopForm id={id} /></>}
          </>}
        </section>}
      </div>
    </>
  );
}
