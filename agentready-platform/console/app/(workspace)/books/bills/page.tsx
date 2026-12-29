import Link from "next/link";
import { Badge, NoStore, PageHead, Problem } from "@/components/blocks";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg, type Translate } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { BILL_KINDS } from "@/lib/tax-forms";
import { DateList, type Deadline } from "../dates";
import { BillActions, BillForm, type Bill } from "./forms";

export const generateMetadata = () => titled(msg("Bills"));

type Page = { today: string; to_pay: Bill[]; to_receive: Bill[]; paid: Bill[]; regular: { name: string; gross: number; on: string }[]; deadlines: Deadline[]; vat_payer: boolean;
  totals: { pay_late: number; pay_soon: number; receive_late: number; receive_soon: number } };

function Due({ bill, today, t }: { bill: Bill; today: string; t: Translate }) {
  const left = Math.round((Date.parse(bill.due) - Date.parse(today)) / 86_400_000);
  return <>{t.day(bill.due)} {bill.late > 0 ? <Badge tone="bad">{t.n(bill.late, "{n} day late", "{n} days late")}</Badge> : left <= 7 && <Badge tone="warn">{left === 0 ? t("Today") : t.n(left, "in {n} day", "in {n} days")}</Badge>}</>;
}

function Bills({ rows, today, store, t }: { rows: Bill[]; today: string; store: number; t: Translate }) {
  return <div className="table-wrap"><table className="cards"><thead><tr><th>{t("Bill")}</th><th>{t("Pay by")}</th><th className="num">{t("With VAT")}</th><th>{t("Actions")}</th></tr></thead>
    <tbody>{rows.map(bill => <tr key={bill.id}><td><strong>{bill.name}</strong><br /><span className="muted small">{bill.incoming ? t("Money to receive") : t(BILL_KINDS[bill.category])}</span></td>
      <td data-label={bill.paid_on ? t("Paid") : t("Pay by")}><span>{bill.paid_on ? t("Paid on {day}", { day: t.day(bill.paid_on) }) : <Due bill={bill} today={today} t={t} />}</span></td>
      <td className="num" data-label={t("With VAT")}><strong>{t.money(bill.gross)}</strong></td><td data-label=""><BillActions store={store} bill={bill} /></td></tr>)}</tbody></table></div>;
}

export default async function BillsPage() {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const head = <PageHead title={t("Bills")} lead={t("What you have to pay and who has to pay you, sorted by the day. The panel only keeps the list: it never moves money.")} />;
  const page = await attempt<Page>(`/stores/${store.id}/bills`);
  if (page instanceof GatewayError) return <>{head}<Problem error={page} /></>;
  const { totals, today } = page;
  const later = new Date(Date.parse(today) + 14 * 86_400_000).toISOString().slice(0, 10);
  const table = (rows: Bill[]) => <Bills rows={rows} today={today} store={store.id} t={t} />;
  return <>{head}<div className="stack" key={store.id}>
    <div className="grid narrow">
      <section className="card stat"><h2>{t("To pay in 30 days")}</h2><span className="value">{t.money(totals.pay_soon + totals.pay_late)}</span>
        <span className="hint">{totals.pay_late > 0 ? t("{amount} of it is already late.", { amount: t.money(totals.pay_late) }) : t("Nothing is late.")}</span></section>
      <section className="card stat"><h2>{t("To receive in 30 days")}</h2><span className="value">{t.money(totals.receive_soon + totals.receive_late)}</span>
        <span className="hint">{totals.receive_late > 0 ? t("{amount} of it is already late.", { amount: t.money(totals.receive_late) }) : t("Nothing is late.")}</span></section>
    </div>
    <details className="card more" open={!page.to_pay.length && !page.to_receive.length}><summary>{t("Write down a bill")}</summary><BillForm store={store.id} today={today} later={later} vatPayer={page.vat_payer} />
      <p className="muted small" style={{ marginTop: 14 }}>{t("You can also paste the text of a bill to the adviser: it fills in the form for you.")} <Link href="/ask">{t("Open the adviser")}</Link></p></details>
    <section aria-labelledby="pay-h"><h2 id="pay-h">{t("You have to pay")}</h2>{page.to_pay.length ? table(page.to_pay) : <p className="card">{t("No bill waits for you.")}</p>}</section>
    <section aria-labelledby="receive-h"><h2 id="receive-h">{t("Others have to pay you")}</h2>{page.to_receive.length ? table(page.to_receive)
      : <p className="card">{t("Nobody owes you money. Orders in the shop are paid at once, so they are not in this list.")}</p>}</section>
    {(page.regular.length > 0 || page.deadlines.length > 0) && <section aria-labelledby="also-h"><h2 id="also-h">{t("This also leaves your account soon")}</h2>
      <DateList t={t} items={page.deadlines.filter(row => row.amount > 0)} regular={page.regular} /></section>}
    {page.paid.length > 0 && <details><summary>{t.n(page.paid.length, "Show {n} paid bill", "Show {n} paid bills")}</summary>{table(page.paid)}</details>}
  </div></>;
}
