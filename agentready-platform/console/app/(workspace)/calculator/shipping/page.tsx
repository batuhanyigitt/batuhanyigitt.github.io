import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { Frame, type Params } from "../frame";
import { ShippingBoard } from "./shipping-board";

export const generateMetadata = () => titled(msg("Free shipping"));

export default async function FreeShippingPage({ searchParams }: { searchParams: Params }) {
  const t = await getT();
  return <Frame path="/calculator/shipping" guide="shipping" params={searchParams} title={t("Free shipping")}
    lead={t("From which amount can you afford free delivery? Move the limit and see what the same orders would have earned.")}>
    {(data) => <ShippingBoard data={data} />}</Frame>;
}
