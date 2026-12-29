import Link from "next/link";
import { Badge, NoStore, PageHead, Problem } from "@/components/blocks";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { FORMS } from "@/lib/tax-forms";
import type { Settings } from "../actions";
import { DateList, type Deadline } from "../dates";
import { TaxForm } from "./form";

export const generateMetadata = () => titled(msg("VAT and taxes"));

type Period = { from: string; to: string; sales: number; goods: number; orders: number; costs: number; carried: number; pay: number; over: number; pay_on: string; state: "open" | "due" | "past" };
type Page = { settings: Settings; deadlines: Deadline[]; set_aside: number; vat: Period[]; goods_from: "bills" | "sales"; no_vat_in_shop: boolean; today: string; no_cost: number;
  forms: { months: number; income: number; revenue: number; best: string; saves: number | null; forms: { form: string; tax: number; health: number; total: number }[] } | null };

export default async function TaxesPage() {
  const t = await getT();
  const { store } = await workspace();
  if (!store) return <NoStore />;
  const head = <PageHead title={t("VAT and taxes")} lead={t("Part of the money in your bank belongs to the tax office. Here you see how much, and by when to pay it.")} />;
  const page = await attempt<Page>(`/stores/${store.id}/accounting/taxes`);
  if (page instanceof GatewayError) return <>{head}<Problem error={page} /></>;
  const { settings, forms } = page;
  const waiting = page.deadlines.filter(row => row.amount > 0);
  const less = (value: number) => (value ? t.money(-value) : "—");
  const period = (row: Period) => (row.from === row.to ? t.month(row.from) : `${t.month(row.from, true)} – ${t.month(row.to)}`);
  return <>{head}<div className="stack" key={store.id}>
    <section className="stack" aria-labelledby="aside-h">
      <h2 id="aside-h" className="result">{page.set_aside > 0 ? t("Put aside {amount} for the tax office and ZUS.", { amount: t.money(page.set_aside) }) : t("Nothing to put aside right now.")}</h2>
      {waiting.length > 0 && <DateList items={waiting} t={t} />}
      <p className="muted small">{t("An estimate from the orders and bills in the panel. The amount that counts is the one from your accountant.")}</p></section>
    {page.no_vat_in_shop && <p className="note">{t("Your shop adds no VAT to its orders, so VAT of sales is zero here. If you pay VAT, turn on taxes in WooCommerce, under Settings, General.")}</p>}
    {settings.vat_payer && page.vat.length > 0 && <section aria-labelledby="vat-h"><h2 id="vat-h">{t("How VAT is counted")}</h2>
      <p style={{ marginBottom: 12 }}>{t("You pay the VAT that buyers gave you, less the VAT on your own bills. When your bills had more, the rest waits for the next time.")}</p>
      <div className="table-wrap"><table className="cards"><thead><tr><th>{settings.vat_every === "month" ? t("Month") : t("Quarter")}</th><th className="num">{t("VAT of sales")}</th><th className="num">{t("Goods")}</th><th className="num">{t("Delivery and packaging")}</th>
        <th className="num">{t("Other bills")}</th><th className="num">{t("From before")}</th><th className="num">{t("To pay")}</th></tr></thead>
        <tbody>{[...page.vat].reverse().slice(0, settings.vat_every === "month" ? 6 : 4).map(row => <tr key={row.from}><td><strong>{period(row)}</strong> {row.state === "open" ? <Badge>{t("so far")}</Badge> : row.state === "due" && <Badge tone="warn">{t("by {day}", { day: t.day(row.pay_on) })}</Badge>}</td>
          <td className="num" data-label={t("VAT of sales")}>{t.money(row.sales)}</td><td className="num" data-label={t("Goods")}>{less(row.goods)}</td><td className="num" data-label={t("Delivery and packaging")}>{less(row.orders)}</td>
          <td className="num" data-label={t("Other bills")}>{less(row.costs)}</td><td className="num" data-label={t("From before")}>{less(row.carried)}</td>
          <td className="num" data-label={t("To pay")}><strong>{row.over > 0 ? t("0, and {amount} waits", { amount: t.money(row.over) }) : t.money(row.pay)}</strong></td></tr>)}</tbody></table></div>
      <p className="muted small" style={{ marginTop: 10 }}>{page.goods_from === "bills" ? t("VAT of goods comes from your supplier bills.") : t("VAT of goods is counted from the goods that you sold. Write down your supplier bills, and it is exact.")} <Link href="/books/bills">{t("Open the bills")}</Link></p></section>}
    {forms && <section className="card stack" aria-labelledby="forms-h"><h2 id="forms-h">{t("Which form of income tax costs you the least?")}</h2>
      <p>{t("One year with your numbers: {revenue} of sales and {income} left after costs.", { revenue: t.round(forms.revenue), income: t.round(forms.income) })}{" "}
        {(forms.saves ?? 0) > 0 && <strong>{t("{form} would cost you {amount} less in a year.", { form: t(FORMS[forms.best]), amount: t.round(forms.saves ?? 0) })}</strong>}</p>
      <div className="table-wrap"><table className="cards"><thead><tr><th>{t("Form of tax")}</th><th className="num">{t("Income tax")}</th><th className="num">{t("Health insurance")}</th><th className="num">{t("Together in a year")}</th></tr></thead>
        <tbody>{forms.forms.map(row => <tr key={row.form}><td><strong>{t(FORMS[row.form])}</strong> {row.form === settings.tax_form && <Badge>{t("Yours now")}</Badge>} {row.form === forms.best && <Badge tone="good">{t("Costs the least")}</Badge>}</td>
          <td className="num" data-label={t("Income tax")}>{t.money(row.tax)}</td><td className="num" data-label={t("Health insurance")}>{t.money(row.health)}</td><td className="num" data-label={t("Together in a year")}><strong>{t.money(row.total)}</strong></td></tr>)}</tbody></table></div>
      <p className="muted small">{t("Reliefs, a joint return with your spouse and other income can change the order. The form can usually be changed once a year, until 20 February. Ask your accountant before you change it.")}</p></section>}
    <section className="card stack" id="settings" aria-labelledby="how-h"><h2 id="how-h">{t("How you pay tax")}</h2><TaxForm store={store.id} settings={settings} /></section>
  </div></>;
}
