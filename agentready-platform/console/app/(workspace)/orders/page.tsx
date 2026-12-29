import Link from "next/link";
import { Badge, NoStore, PageHead, Problem } from "@/components/blocks";
import { validId } from "@/lib/format";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { FLAGS, orderState, waits } from "@/lib/reviews";

export const generateMetadata = () => titled(msg("Orders"));

type Order = {
  order_id: number; status: string; currency: string; total: string; route: string | null; flags: string[]; created_at: string | null;
  items: { name: string; quantity: number }[]; more_items: number; review: { id: number; status: "pending" | "approved" | "rejected" } | null;
};
type OrdersPage = { items: Order[]; next_before_id: number | null };

export default async function OrdersPage({ searchParams }: { searchParams: Promise<{ before?: string }> }) {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const before = validId((await searchParams).before);
  const query = new URLSearchParams({ limit: "25", ...(before ? { before_id: before } : {}) });
  const page = await attempt<OrdersPage>(`/stores/${store.id}/orders?${query}`);

  return (
    <>
      <PageHead title={t("Orders")}
        lead={t("The newest orders first. The name, the address, the amount and the products of each order are checked. An unusual order waits until you decide. Open an order to check it yourself.")} />
      {page instanceof GatewayError ? <Problem error={page} /> : (
        <>
          <div className="table-wrap">
            <table className="cards">
              <thead>
                <tr><th>{t("Order")}</th><th>{t("Products")}</th><th className="num">{t("Amount")}</th><th>{t("What to do")}</th><th>{t("Ordered")}</th></tr>
              </thead>
              <tbody>
                {page.items.map((order) => {
                  const now = orderState(order);
                  return (
                    <tr key={order.order_id}>
                      <td><Link href={`/orders/${order.order_id}`}><strong>#{order.order_id}</strong> {t("Open")}</Link></td>
                      <td data-label={t("Products")}>{order.items.map((item) => `${item.quantity} × ${item.name}`).join(", ")}{order.more_items > 0 && ` + ${order.more_items}`}</td>
                      <td className="num" data-label={t("Amount")}>{order.total} {order.currency}</td>
                      <td data-label={t("What to do")}><div><Badge tone={now.tone}>{t(now.text)}</Badge>
                        {waits(order) && order.flags.length > 0 && <div className="muted small">{order.flags.map((flag) => FLAGS[flag] ? t(FLAGS[flag].name) : flag).join(", ")}</div>}</div></td>
                      <td data-label={t("Ordered")}>{t.when(order.created_at)}</td>
                    </tr>
                  );
                })}
                {page.items.length === 0 && <tr><td colSpan={5} className="muted">{t("No orders yet.")}</td></tr>}
              </tbody>
            </table>
          </div>
          <p className="pager row">
            {before && <Link href="/orders">{t("Newest orders")}</Link>}
            {page.next_before_id && <Link href={`/orders?before=${page.next_before_id}`}>{t("Older orders →")}</Link>}
          </p>
        </>
      )}
    </>
  );
}
