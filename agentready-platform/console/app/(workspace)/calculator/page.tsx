import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { Frame, type Params } from "./frame";
import { OrderBoard } from "./order-board";

export const generateMetadata = () => titled(msg("Order profitability"));

export default async function OrderProfitabilityPage({ searchParams }: { searchParams: Params }) {
  const t = await getT();
  return <Frame path="/calculator" guide="orders" params={searchParams} title={t("Order profitability")}
    lead={t("See what each order leaves you, which orders lose money and why. Then try other costs and prices.")}>
    {(data) => <OrderBoard data={data} />}</Frame>;
}
