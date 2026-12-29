"use client";

import { startTransition, useActionState, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { checkCatalog, compareCampaign, explainCampaign, findDiscountLimits, reportStoreOrders, saveCosts,
  type CampaignResult, type CatalogReview, type ConnectorStatus, type CostChanges, type DiscountLimit, type DiscountLimits,
  type PlannedCoupon, type SavedCosts, type StepPair, type Steps } from "./actions";
import { inspectCampaign, schedule, type Automation, prospect } from "./actions";
import { Explain } from "@/components/explain";
import { useAction } from "@/components/action";
import { useT } from "@/components/i18n";
import { More } from "@/components/more";
import { msg, type Translate } from "@/lib/i18n";

export function ProspectForm() {
  const t = useT();
  const [state, submit, pending] = useActionState(prospect, {});
  const [baseline, pin] = useState<Report>();
  const [url, edit] = useState("");
  const brief = !pending && state.brief;
  const sample = "https://coffeeandsons.pl/";
  return <section className="analyzer stack" aria-label={t("Store analyzer")}>
    <form className="scan-box" onSubmit={e => {
      e.preventDefault();
      const example = (e.nativeEvent as SubmitEvent).submitter?.id === "example-store";
      const payload = new FormData();
      payload.set("url", example ? sample : url.trim());
      if (example) edit(sample);
      startTransition(() => submit(payload));
    }}>
      <h2>{t("What can shoppers find on your store?")}</h2>
      <div className="scan-input">
        <label htmlFor="prospect">{t("Store address")}</label>
        <input id="prospect" type="text" inputMode="url" required pattern=".*\S.*" maxLength={2048}
          autoCapitalize="none" spellCheck={false} autoComplete="off" placeholder={t("Paste a store URL or domain")}
          value={url} readOnly={pending} onChange={e => edit(e.target.value)} />
        <button type="submit" className="primary" disabled={pending}>{pending ? t("Analyzing…") : t("Analyze store →")}</button>
      </div>
      <div className="scan-help">
        <button id="example-store" type="submit" formNoValidate disabled={pending}>{t("Try coffeeandsons.pl ↗")}</button>
        <span>{t("Homepage + up to 2 policy pages · No login or purchase")}</span>
      </div>
    </form>
    {pending && <p className="note" role="status">{t("Reading public prices and checking policy links on {url}…", { url })}</p>}
    {!pending && state.error && <p role="alert" className="alert">{state.error}</p>}
    {baseline && <div className="note">{t("Comparing with {hostname} · {checked}", { hostname: new URL(baseline.source).hostname, checked: baseline.checked })}
      <button type="button" className="secondary" onClick={() => pin(undefined)}>{t("Clear comparison")}</button></div>}
    {brief && <>
      {baseline && baseline !== brief && <Compare before={baseline} after={brief} />}
      <StoreReport key={brief.source + brief.checked} brief={brief} onPin={() => pin(brief)} />
    </>}
  </section>;
}

type Report = NonNullable<Awaited<ReturnType<typeof prospect>>["brief"]>;

// i18n-ignore: Polish catalog phrases in English. The source title stays for matching and verification.
function productTitle(name: string, t: Translate) {
  if (t.locale === "pl") return name;
  const title = name.normalize("NFC").replace(/\s+/g, " ").trim();
  const translated = title
    .replace(/^Prezent na Święta:? /i, "Christmas gift: ")
    .replace(/Świąteczny zestaw startowy/gi, "Holiday starter kit")
    .replace(/Zestaw startowy *[-–] *mieszanki/gi, "Coffee blend starter kit")
    .replace(/Zestaw dwóch kaw/gi, "Two coffees")
    .replace(/Zestaw kaw/gi, "Coffee set")
    .replace(/Zestaw Mieszanka Świąteczna/gi, "Christmas blend coffee")
    .replace(/Kawa ziarnista Mieszanka Świąteczna/gi, "Christmas blend whole bean coffee")
    .replace(/Mieszanka Świąteczna/gi, "Christmas blend coffee")
    .replace(/krówki kawowe piernikowe/gi, "gingerbread coffee fudge")
    .replace(/herbata Magic Moments/gi, "Magic Moments tea")
    .replace(/Słodki Shot/g, "Sweet Shot");
  return translated === title ? name : translated.replace(/ i /g, " & ");
}

function StoreReport({ brief, onPin }: { brief: Report; onPin: () => void }) {
  const t = useT();
  const [panel, show] = useState("report");
  const [copied, copy] = useState(false);
  const host = new URL(brief.source).hostname;
  const [originals, showOriginals] = useState(false);
  const hasTranslations = brief.products.some(p => productTitle(p.name, t) !== p.name);
  const shipping = t.locale === "pl" ? brief.threshold
    : brief.threshold?.normalize("NFC").replace(/darmowa dostawa od/gi, "Free shipping from").replace(/zł/gi, "PLN"); // i18n-ignore: English only
  const closest = brief.products.filter(p => p.gap && parseFloat(p.gap) > 0)
    .sort((a, b) => parseFloat(a.gap ?? "0") - parseFloat(b.gap ?? "0"))[0];
  const example = closest ?? brief.products[0];
  const policy = brief.findings.find(f => f.quote);
  const pitch = closest
    ? t("For example, “{product}” at {price} sits {gap} below the advertised free shipping threshold. A cart message could show shoppers exactly how much remains, subject to your shipping rules.",
      { product: productTitle(closest.name, t), price: closest.price, gap: closest.gap })
    : policy ? t("Your {topic} page says “{quote}”. We could turn that into a cited support reply for your team to review.",
      { topic: t(policy.topic).toLowerCase(), quote: policy.quote })
    : t("I would like to verify your shipping and returns information with you before suggesting changes.");
  const email = [
    t("Subject: A storefront idea for {host}", { host }),
    t("Hello {host} team,", { host }),
    t("I reviewed public pages on {host} on {checked}.", { host, checked: brief.checked }) + " " + pitch,
    t("I’ve prepared a short report with the sources and a sample customer question. I did not access your orders or customer accounts. Would a 15-minute walkthrough be useful?"),
    t("Best,") + "\nAgentReady",
  ].join("\n\n");
  return (
    <div className="card stack prospect-result">
      <div className="report-head">
        <div><p className="muted small">{t("Public snapshot · {checked}", { checked: brief.checked })}</p>
          <h2 role="status"><a href={brief.source} rel="noreferrer" target="_blank">{host} ↗</a></h2></div>
        <div className="row">
          <button type="button" className="secondary" onClick={onPin}>{t("Pin to compare")}</button>
          <button className="primary" type="button" onClick={() => window.print()}>{t("Save PDF")}</button>
        </div>
      </div>
      <div className="scan-metrics">
        <div><strong>{brief.products.length}</strong>{t("Prices found")}</div>
        <div><strong>{brief.findings.filter(f => f.quote).length}</strong>{t("Policy excerpts")}</div>
        <div><strong>{brief.bundles.length}</strong>{t("Bundle ideas")}</div>
      </div>
      <div className="row scan-switch" role="group" aria-label={t("Report sections")}>
        {Object.entries({ report: t("Report"), simulations: t("Simulations"), email: t("Email draft") }).map(([id, name]) =>
          <button key={id} type="button" className="secondary" aria-pressed={panel === id}
            onClick={() => show(id)}>{name}</button>)}
      </div>
      <div className="stack merchant-report" data-inactive={panel !== "report"}>
        <header className="print-heading">
          <h2>{t("AgentReady · {host}", { host })}</h2><p>{brief.source} · {brief.checked}</p>
        </header>
        <article className="note">
          <h3>{t("First opportunity to test")}</h3><p>{pitch}</p>
          <p>{t("Measure checkout completion and contribution per order before and after the change.")}</p>
        </article>
        <p>{t("Up to eight homepage prices. No checkout, orders or customer accounts were accessed.")}</p>
        <section>
          <div className="report-head">
            <h3>{t("Products and prices")}</h3>
            {hasTranslations && <button className="secondary original-names" type="button" aria-pressed={originals}
              onClick={() => showOriginals(!originals)}>{originals ? t("Hide original names") : t("Show original names")}</button>}
          </div>
          {brief.threshold && <p>{t("Store offer · {shipping}", { shipping })}</p>}
          {brief.products.length ? <table>
            <thead><tr><th>{t("Product")}</th><th>{t("Price")}</th>{brief.threshold && <th>{t("More to spend for free shipping")}</th>}</tr></thead>
            <tbody>{brief.products.map((p, index) => <tr key={p.name + index}><td>{productTitle(p.name, t)}
              {originals && productTitle(p.name, t) !== p.name && <small className="original-names">{p.name}</small>}</td><td>{p.price}</td>
              {brief.threshold && <td>{p.gap && Number.parseFloat(p.gap) === 0 ? t("Price threshold reached") : p.gap ?? t("Not confirmed")}</td>}</tr>)}</tbody>
          </table> : <p>{t("No unambiguous prices in supported homepage cards. Check the catalog manually.")}</p>}
          {brief.threshold && <p>{t("One unit at the listed price. Discounts, regions and shipping eligibility have not been tested.")}</p>}
        </section>
        <section className="policy-section stack">
          {brief.bundles.length > 0 && <article>
            <h2>{t("Cross-sell shortlist")}</h2>
            <p>{t("Pairs closest to the advertised shipping threshold. Verify stock and eligibility before launch.")}</p>
            <ol>{brief.bundles.map(pair => <li key={pair.base + pair.extra}>
              {productTitle(pair.base, t)} + {productTitle(pair.extra, t)} · <strong>{pair.total} {pair.currency}</strong>
            </li>)}</ol>
          </article>}
          <h2>{t("Customer questions & evidence")}</h2>
          {example && <article><h3>{t("How much is {name}?", { name: productTitle(example.name, t) })}</h3>
            <p>{t("The homepage lists {price}. Confirm the selected variant and final price at checkout.", { price: example.price })}</p></article>}
          {brief.findings.map(item => <article key={item.topic}>
            <h3>{t(item.question)}</h3>
            {item.quote ? <p>{t("The store publishes this guidance ·")}{" "}<q>{item.quote}</q></p>
              : item.topic === "Contact" /* i18n-ignore */ && item.url ? <p>{t("Use the contact link below.")}</p>
              : <p>{t(item.status)} {t("Ask the store to confirm before replying.")}</p>}
            <p>{t(item.topic)} · {item.url ? <a href={item.url} target="_blank" rel="noreferrer">{item.evidence} · {item.url}</a>
              : item.evidence ?? t("No matching homepage link detected.")}</p>
            <p>{t("Owner check · {suggestion}", { suggestion: t(item.suggestion) })}</p>
          </article>)}
          <p>{t("Original-language excerpts preserve the wording. Exceptions may apply. Missing matches can reflect dynamic menus or unsupported formats.")}</p>
        </section>
      </div>
      <div hidden={panel !== "simulations"}>
        <Shopper brief={brief} />
        <OpportunityDesk brief={brief} />
      </div>
      <div hidden={panel !== "email"}><div className="field">
        <label htmlFor="pitch">{t("Sales email · review before sending")}</label>
        <textarea id="pitch" onChange={() => copy(false)} key={brief.checked + host} rows={11} defaultValue={email} />
        <button type="button" className="secondary" onClick={() => {
          const field = document.getElementById("pitch") as HTMLTextAreaElement;
          field.select();
          void navigator.clipboard?.writeText(field.value).then(() => copy(true)).catch(() => field.select());
        }}>{copied ? t("Copied") : t("Copy email")}</button>
      </div></div>
    </div>
  );
}

function OpportunityDesk({ brief }: { brief: Report }) {
  const t = useT();
  const [selected, select] = useState(0);
  const [values, setValues] = useState({ carts: "1000", rate: "5", margin: "40", cost: "10",
    tickets: "300", minutes: "3", hourly: "25" });
  const pair = brief.bundles[selected];
  const field = (key: keyof typeof values, label: string, max: number, step = 1) => (
    <label className="field">{label}
      <input type="number" min={0} max={max} step={step} required value={values[key]}
        onChange={event => setValues({ ...values, [key]: event.target.validity.valid ? event.target.value : "" })} />
    </label>
  );
  const { carts, rate, margin, cost, tickets, minutes, hourly } = values;
  const accepted = Number(carts) * Number(rate) / 100;
  const extra = Number(pair?.addon ?? 0);
  const contribution = extra * Number(margin) / 100 - Number(cost);
  const hours = Number(tickets) * Number(minutes) / 60;
  const amount = (n: number) => n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return (
    <section className="stack card opportunities">
      <div>
        <p className="muted small">{t("Private planning · excluded from PDF")}</p>
        <h2>{t("Revenue & support planner")}</h2>
        <p>{t("Illustrative inputs only. Replace with your own figures. Edits stay in this tab and reset on a new review.")}</p>
      </div>
      {pair ? <>
        <label className="field">{t("Bundle to test")}
          <select value={selected} onChange={e => select(Number(e.target.value))}>
            {brief.bundles.map((option, i) => <option key={i} value={i}>
              {i + 1} · {option.total} {option.currency} · {productTitle(option.extra, t)}
            </option>)}
          </select>
        </label>
        <p>{t("Add")}{" "}<strong>{productTitle(pair.extra, t)}</strong>{" "}{t("({addon} {currency}) to {base}. The pair is {excess} {currency} above the threshold.", { addon: pair.addon, currency: pair.currency, base: productTitle(pair.base, t), excess: pair.excess })}</p>
        <div className="grid">
          {field("carts", t("Eligible carts / month"), 10000000)}
          {field("rate", t("Add-on acceptance (%)"), 100, 0.01)}
          {field("margin", t("Add-on margin (%)"), 100, 0.01)}
          {field("cost", t("Extra cost per sale incl. shipping ({currency})", { currency: pair.currency }), 1000000, 0.01)}
        </div>
        {[carts, rate, margin, cost].every(Boolean) ? <div className="note" role="status">
          <h3>{t("Monthly contribution · {accepted} {currency}", { accepted: amount(accepted * contribution), currency: pair.currency })}</h3>
          <p>{t("{sales} expected add-ons · {amount} {currency} in additional sales.", { sales: amount(accepted), amount: amount(accepted * extra), currency: pair.currency })}</p>
          <p>{t("Break-even margin · {margin}%.", { margin: amount(Number(cost) / extra * 100) })}{" "}{contribution <= 0
            ? t("This offer does not cover its extra costs. Test another pair.") : t("Compare with a control group before expanding the offer.")}</p>
          <p>{t("Assumes each acceptance adds a sale. Excludes fixed costs, returns and displaced sales.")}</p>
        </div> : <p role="alert">{t("Complete all fields with non-negative values. Percentages cannot exceed 100.")}</p>}
      </> : <p>{t("No qualifying product pair in this sample. Verify prices and the shipping threshold manually.")}</p>}
      <h3>{t("Support capacity")}</h3>
      <div className="grid">
        {field("tickets", t("Eligible tickets / month"), 10000000)}
        {field("minutes", t("Minutes saved per ticket after review"), 1440, 0.01)}
        {field("hourly", t("Hourly staff cost (local currency)"), 1000000, 0.01)}
      </div>
      {[tickets, minutes, hourly].every(Boolean) ? <div className="note" role="status">
        <h3>{t("{hours} staff hours freed per month", { hours: amount(hours) })}</h3>
        <p>{t("Equivalent time value · {hours} in local currency. Payroll savings depend on staffing changes.", { hours: amount(hours * Number(hourly)) })}</p>
      </div> : <p role="alert">{t("Enter non-negative ticket volume, time and hourly cost.")}</p>}
    </section>
  );
}

const basketSample = `order_id,line_id,sku,variation_id,qty,net_sales,unit_cost_at_sale,cost_source,cost_valid_from,occurred_at,currency,shipping_collected,carrier,payment,packaging
A,1,a,,2,12000,3000,import,2026-01-01T00:00:00Z,2026-02-01T10:00:00+01:00,PLN,1000,1500,500,200
A,2,b,,1,8000,7000,manual,2026-01-01T00:00:00Z,2026-02-01T10:00:00+01:00,PLN,1000,1500,500,200`;

function Compare({ before, after }: { before: Report; after: Report }) {
  const t = useT();
  const same = before.source === after.source;
  const rows = [
    [t("Free shipping"), before.threshold, after.threshold],
    ...before.findings.map(item => [t(item.topic), item.quote ?? item.evidence,
      after.findings.find(f => f.topic === item.topic)?.quote ?? after.findings.find(f => f.topic === item.topic)?.evidence]),
    ...before.products.map(product => [productTitle(product.name, t), product.price,
      after.products.find(other => other.name === product.name)?.price]),
    ...after.products.filter(product => !before.products.some(other => other.name === product.name))
      .map(product => [productTitle(product.name, t), null, product.price]),
  ];
  return <section className="stack card">
    <h3>{same ? t("Store change monitor") : t("Competitor comparison")}</h3>
    <p>{before.source} → {after.source} · {after.checked}</p>
    <p>{t("Exact product titles only. Check variants and currency manually. Missing evidence may reflect different samples.")}</p>
    {rows.filter(([,a,b]) => same ? a !== b : a && b).map(([label,a,b], i) =>
      <article key={i}><strong>{label}</strong><p>{a ?? t("Not observed")} → {b ?? t("Not observed")}</p></article>)}
    {same && rows.every(([,a,b]) => a === b) && <p>{t("No changes in the sampled fields.")}</p>}
    {!same && !rows.some(([,a,b]) => a && b) && <p>{t("No comparable evidence in these samples.")}</p>}
  </section>;
}

function Shopper({ brief }: { brief: Report }) {
  const t = useT();
  const [index, choose] = useState(0);
  const [budget, setBudget] = useState("");
  const [shipping, setShipping] = useState("");
  const product = brief.products[index] ?? brief.products[0];
  if (!product) return <p>{t("Shopper simulation needs a sampled product price.")}</p>;
  const [price, currency] = product.price.split(" ");
  const cents = (value: string) => Math.round(Number(value) * 100);
  const total = cents(price) + cents(shipping);
  const valid = [budget, shipping].every(v => /^\d{1,8}(\.\d{1,2})?$/.test(v));
  return <details className="card opportunities">
    <summary>{t("Mystery shopper · budget simulation")}</summary>
    <p>{t("One listed item plus your shipping estimate. No live cart, tax verification or payment.")}</p>
    <label className="field">{t("Product")}<select value={index} onChange={event => {
      choose(Number(event.target.value)); setBudget(""); setShipping("");
    }}>{brief.products.map((item, i) => <option key={i} value={i}>{productTitle(item.name, t)} · {item.price}</option>)}</select></label>
    <div className="grid">
      <label className="field">{t("Budget ({currency})", { currency })}<input type="number" step="0.01" min="0" value={budget} onChange={e => setBudget(e.target.value)} /></label>
      <label className="field">{t("Shipping estimate ({currency})", { currency })}<input type="number" step="0.01" min="0" value={shipping} onChange={e => setShipping(e.target.value)} /></label>
    </div>
    <p role="status">{valid ? `${total <= cents(budget) ? t("Within budget") : t("Over budget")} · ${(total/100).toFixed(2)} ${currency}` : t("Enter both amounts with up to two decimals.")}</p>
  </details>;
}

export function AutomationPanel({ store, data }: { store: number; data: Automation }) {
  const t = useT();
  const [state, submit, pending] = useActionState(schedule, {});
  const { watch, shopper } = data;
  return <section className="card stack">
    <h2>{t("Daily competitor watch")}</h2>
    <p>{t("One public homepage and up to two policy pages every 24 hours while the gateway runs. Replacing the domain starts a new baseline.")}</p>
    {watch.source && <p>{watch.source} · {watch.active ? t.label(watch.status) : t("Paused")}
      {watch.active && !!watch.next && " · " + t("Next check {time}", { time: t.when(new Date(watch.next * 1000).toISOString()) })}</p>}
    <form className="form" action={submit}>
      <input type="hidden" name="store" value={store} />
      <label className="field">{t("Public competitor URL")}<input type="text" name="url" required maxLength={2048} defaultValue={watch.source} /></label>
      <div className="row">
        <button className="primary" disabled={pending}>{t("Schedule daily checks")}</button>
        {watch.active && <button className="secondary" name="mode" value="pause" formNoValidate disabled={pending}>{t("Pause")}</button>}
      </div>
      {state.error && <p role="alert">{state.error}</p>}
      {state.message && <p role="status">{state.message}</p>}
    </form>
    {watch.latest && <p>{t("Last successful check · {checked} · {count} prices observed", { checked: watch.latest.checked, count: watch.latest.products.length })}</p>}
    {watch.previous && watch.latest && <Compare before={watch.previous} after={watch.latest} />}
    <h2>{t("Chromium mystery shopper")}</h2>
    <p>{t("Local synthetic checkout · no live purchases. Run make shopper to refresh.")}</p>
    {shopper.checked ? <><p>{shopper.checked}</p>{shopper.markets?.map(m => <details key={m.market}>
      <summary>{t("{market} · {passed}/{total} passed", { market: m.market.toUpperCase(), passed: Object.values(m.checks).filter(Boolean).length, total: Object.keys(m.checks).length })}</summary>
      {Object.entries(m.checks).map(([key, pass]) => <p key={key}>{t.label(key)} · {pass ? t("Passed") : t("Failed")}</p>)}
    </details>)}</> : <p>{t("No browser test recorded.")}</p>}
  </section>;
}

const campaignSample = [basketSample.split("\n")[0], ...[15800, 15200, 15000, 11000, 9000]
  .map((cost, i) => `Demo-${i + 1},1,blend-${i + 1},,1,20000,${cost},import,2026-01-01T00:00:00Z,2026-02-0${i + 1}T10:00:00+01:00,PLN,0,0,0,0`)].join("\n");
type Inspection = Awaited<ReturnType<typeof inspectCampaign>>;
type OrdersReport = NonNullable<Inspection["report"]>;
type Scenario = "coupons" | "shipping";
type Plan = typeof defaults;

const defaults = { scenario: "coupons" as Scenario, sku: "", from: "", until: "", threshold: 200, alternative: 150, fee: 15, vat: 23, sequential: false,
  first: { kind: "percent", value: 20 } as PlannedCoupon, second: { kind: "percent", value: 10 } as PlannedCoupon };
/** The first try is one simple discount. */
const simple = { ...defaults, second: { ...defaults.second, value: 0 } };
const couponKinds = { percent: msg("% off"), fixed: msg("PLN off the basket"), fixed_product: msg("PLN off each piece") };
/** Amounts are typed in PLN. The gateway expects grosz, and whole numbers for percentages. */
const coded = (coupon: PlannedCoupon): PlannedCoupon =>
  ({ kind: coupon.kind, value: Math.round(coupon.kind === "percent" ? coupon.value : coupon.value * 100) });
const couponName = (coupon: PlannedCoupon, t: Translate) =>
  coupon.kind === "percent" ? t("{percent}% off", { percent: coupon.value }) : `${coupon.value.toFixed(2)} ${t(couponKinds[coupon.kind])}`;
const productName = (sku: string, labels?: Record<string, string>) =>
  !labels?.[sku] ? sku : sku.startsWith("woo-id-") ? labels[sku] : `${labels[sku]} (${sku})`;

function matching(report: OrdersReport, plan: Plan) {
  return report.orders.filter(order => {
    const day = order.order_date.slice(0, 10);
    return (!plan.from || day >= plan.from) && (!plan.until || day <= plan.until)
      && (!plan.sku || order.cost_basis.some(line => line.sku === plan.sku));
  });
}

const planned = (orders: OrdersReport["orders"]) => orders.map(order => ({
  order_id: order.order_id, shipping: order.breakdown.shipping_collected, expenses: order.expenses,
  refunded_shipping: order.ledger.reduce((sum, event) => sum + event.shipping_amount, 0),
  // Costs are negative in the breakdown. Goods that came back to the shelf do not count as a cost.
  costs: { goods: -(order.breakdown.goods + (order.breakdown.recovered_cost ?? 0)), carrier: -order.breakdown.carrier,
    packaging: -order.breakdown.packaging, payment: -order.breakdown.payment },
  lines: order.cost_basis.map(line => ({ line_id: line.line_id, sku: line.sku, qty: line.qty, net_sales: line.net_sales,
    refunded: order.ledger.filter(event => event.line_id === line.line_id).reduce((sum, event) => sum + event.product_amount, 0) })),
}));

/** The gateway applies the coupons, with the same code that is tested against WooCommerce. */
async function runPlan(store: number, report: OrdersReport, plan: Plan): Promise<Awaited<ReturnType<typeof compareCampaign>>> {
  if (!matching(report, plan).length)
    return { result: { count: 0, change: 0, losses: 0, alternative_change: 0, extra_orders_percent: 0, steps: null, risks: [] } };
  return compareCampaign(store, planBody(report, plan));
}

function planBody(report: OrdersReport, plan: Plan) {
  return {
    scenario: plan.scenario, sku: plan.sku || null, sequential: plan.sequential, vat_bps: Math.round(plan.vat * 100),
    coupons: plan.scenario === "coupons" ? [coded(plan.first), coded(plan.second)] : [],
    threshold: Math.round(plan.threshold * 100), alternative_threshold: Math.round(plan.alternative * 100), fee: Math.round(plan.fee * 100),
    orders: planned(matching(report, plan)),
  };
}

const feeFields = { days: msg("Days"), carrier: msg("Delivery cost per order (PLN)"), packaging: msg("Packaging per order (PLN)"),
  payment: msg("Payment fee (%)") };

/** Orders from the WordPress connector, with the costs WooCommerce does not know. */
function StoreOrders({ connection, costs, busy, report, onLoad }: { connection: ConnectorStatus; costs: SavedCosts; busy: boolean;
  report?: OrdersReport; onLoad: (days: number, changes: CostChanges) => void }) {
  const t = useT();
  const [entered, setEntered] = useState<Record<string, string>>({});
  const missing = report?.missing_costs ?? [];
  const saved = { days: 30, carrier: costs.order_costs.carrier / 100, packaging: costs.order_costs.packaging / 100,
    payment: costs.order_costs.payment_bps / 100 };

  return <form className="stack" onSubmit={event => {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const grosz = (name: string) => Math.round(Number(fields.get(name)) * 100);
    const products = Object.fromEntries(missing.filter(item => Number(entered[item.sku]) > 0)
      .map(item => [item.sku, Math.round(Number(entered[item.sku]) * 100)]));
    onLoad(Number(fields.get("days")), { products,
      labels: Object.fromEntries(missing.filter(item => item.sku in products && item.label).map(item => [item.sku, item.label])),
      order_costs: { carrier: grosz("carrier"), packaging: grosz("packaging"), payment_bps: grosz("payment") } });
  }}>
    <p>{t("{orders} orders received from your store · last update {last_received}. No customer names, addresses or e-mails.", { orders: connection.orders, last_received: t.when(connection.last_received) })}</p>
    <div className="campaign-controls">
      {(Object.keys(feeFields) as (keyof typeof feeFields)[]).map(name => <label key={name} className="field">{t(feeFields[name])}
        <input name={name} type="number" required min={name === "days" ? 1 : 0} max={name === "days" ? 90 : name === "payment" ? 100 : 99999}
          step={name === "days" ? 1 : 0.01} defaultValue={saved[name]} /></label>)}
    </div>
    {missing.length > 0 && <fieldset className="stack">
      <legend>{missing.length === 200 ? t("200 or more products have no cost. Enter the net cost of one piece.")
        : t.n(missing.length, "{n} product has no cost. Enter the net cost of one piece.", "{n} products have no cost. Enter the net cost of one piece.")}</legend>
      <div className="campaign-controls">
        {missing.slice(0, 24).map(item => <label key={item.sku} className="field">{t("{sku} · {sold} sold", { sku: productName(item.sku, report?.labels), sold: item.sold })}
          <input type="number" min="0.01" max="99999" step="0.01" value={entered[item.sku] ?? ""} placeholder="PLN"
            onChange={event => setEntered({ ...entered, [item.sku]: event.target.value })} /></label>)}
      </div>
      <p>{t("Orders with an unknown cost stay out of the result.")}
        {missing.length > 24 && " " + t.n(missing.length - 24, "{n} more product appears after this step, best sellers first.", "{n} more products appear after this step, best sellers first.")}</p>
    </fieldset>}
    <div className="row"><button className="primary" disabled={busy}>{report?.missing_costs ? t("Save costs and calculate") : t("Use store orders")}</button></div>
  </form>;
}

const simpleCode = /^(?!woo-id-)[A-Za-z0-9_-]{1,40}$/;

/** "SKU;12,50" or two spreadsheet columns, one product per line. */
function readPastedCosts(text: string, labels: Record<string, string>) {
  const products: Record<string, number> = {};
  const unknown: string[] = [];
  for (const line of text.split(/\r?\n/).map(value => value.trim()).filter(Boolean)) {
    const match = /^(.+?)\s*[\t;]\s*(\d[\d\s]*(?:[.,]\d{1,2})?)\s*(?:zł|pln)?$/i.exec(line);
    const cost = match ? Math.round(Number(match[2].replace(/\s/g, "").replace(",", ".")) * 100) : 0;
    const key = match?.[1] ?? "";
    const sku = simpleCode.test(key) ? key
      : Object.keys(labels).find(code => labels[code] === key || labels[code].endsWith(" · " + key));
    if (sku && cost > 0) products[sku] = cost;
    else unknown.push(line);
  }
  return { products, unknown };
}

export function ProductCosts({ store, costs, labels }: { store: number; costs: SavedCosts; labels?: Record<string, string> }) {
  const t = useT();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [state, setState] = useState<{ error?: string; message?: string }>({});
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [search, setSearch] = useState("");
  const known = { ...labels, ...Object.fromEntries(costs.products.filter(item => item.label).map(item => [item.sku, item.label])) };
  const found = costs.products.filter(item => productName(item.sku, known).toLowerCase().includes(search.toLowerCase()));

  async function save(form: HTMLFormElement) {
    const fields = new FormData(form);
    const pasted = readPastedCosts(String(fields.get("pasted")), known);
    const products: Record<string, number | null> = { ...pasted.products };
    for (const [sku, value] of Object.entries(edits)) products[sku] = value.trim() ? Math.round(Number(value) * 100) : null;
    const count = Object.keys(products).length;
    const unread = pasted.unknown.length ? " " + t("Not recognised: {products}", {
      products: pasted.unknown.slice(0, 5).join(" | ") + (pasted.unknown.length > 5 ? " …" : "") }) : "";
    if (!count) return setState(unread ? { error: t("Nothing was saved.") + unread } : { message: t("Nothing to save.") });
    setBusy(true);
    try {
      const result = await saveCosts(store, { products, correct_past: fields.get("correct_past") === "on",
        labels: Object.fromEntries(Object.keys(products).filter(sku => known[sku]).map(sku => [sku, known[sku]])) });
      if (result.error) return setState({ error: result.error });
      setEdits({});
      form.reset();
      setState({ message: t.n(result.changed ?? 0, "{n} cost saved. Calculate again to use it.", "{n} costs saved. Calculate again to use them.") + unread });
      router.refresh();
    } catch {
      setState({ error: t("The costs were not saved. Try again.") });
    } finally {
      setBusy(false);
    }
  }

  return <form className="stack" onSubmit={event => { event.preventDefault(); void save(event.currentTarget); }}>
      <p>{t("Net cost of one piece. A cost recorded by WooCommerce at the time of sale is used first. A changed cost counts from today.")}</p>
      {costs.products.length > 24 && <label className="field">{t("Find a product")}
        <input type="text" value={search} onChange={event => setSearch(event.target.value)} /></label>}
      {found.length > 0 && <div className="campaign-controls">
        {found.slice(0, 24).map(item => <label key={item.sku} className="field">{productName(item.sku, known)}
          <input type="number" min="0.01" max="99999" step="0.01" placeholder={t("Remove")} value={edits[item.sku] ?? (item.unit_cost / 100).toFixed(2)}
            onChange={event => setEdits({ ...edits, [item.sku]: event.target.value })} /></label>)}
      </div>}
      {found.length > 24 && <p>{t("{length} more. Search to see them.", { length: found.length - 24 })}</p>}
      <label className="field">{t("Paste from a spreadsheet · SKU and net cost, one product per line")}
        <textarea name="pasted" rows={4} placeholder={"KAWA-250;12,50\nKUBEK;8,00"} /></label>
      <label className="choice"><input type="checkbox" name="correct_past" /><span>{t("Correct earlier sales too")}</span></label>
      {state.error && <p className="alert" role="alert">{state.error}</p>}
      {state.message && <p className="note" role="status">{state.message}</p>}
      <div className="row"><button className="secondary" disabled={busy}>{t("Save costs")}</button></div>
    </form>;
}

/** Delivery, packaging and payment: the costs WooCommerce does not know. */
export function OrderCostsForm({ store, costs }: { store: number; costs: SavedCosts["order_costs"] }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  const fields = [["carrier", costs.carrier], ["packaging", costs.packaging], ["payment", costs.payment_bps]] as const;
  return <section className="card stack" aria-labelledby="order-costs-h"><h2 id="order-costs-h">{t("Each order costs you")}</h2>
    <form className="campaign-controls" onSubmit={event => {
      event.preventDefault();
      const entered = new FormData(event.currentTarget);
      const value = (name: string) => Math.round(Number(entered.get(name)) * 100);
      run(async () => {
        const { error } = await saveCosts(store, { order_costs: { carrier: value("carrier"), packaging: value("packaging"), payment_bps: value("payment") } });
        return error ? { error } : { data: true };
      }, () => t("Saved."));
    }}>
      {fields.map(([name, saved]) => <label key={name} className="field">{t(feeFields[name])}
        <input name={name} type="number" required min="0" max={name === "payment" ? 100 : 99999} step="0.01" defaultValue={saved / 100} /></label>)}
      <button className="primary" disabled={pending}>{t("Save")}</button>
    </form>{notice}</section>;
}

/** Products that were sold, but have no purchase price: their orders are missing in every result. */
export function MissingCosts({ store, missing, labels }: { store: number; missing: { sku: string; label: string; sold: number }[];
  labels?: Record<string, string> }) {
  const t = useT();
  const router = useRouter();
  const { pending, run, notice } = useAction();
  const shown = missing.slice(0, 24);
  return <section className="card stack" aria-labelledby="missing-h">
    <h2 id="missing-h">{t.n(missing.length, "{n} product has no cost. Enter the net cost of one piece.", "{n} products have no cost. Enter the net cost of one piece.")}</h2>
    <form className="stack" onSubmit={event => {
      event.preventDefault();
      const entered = new FormData(event.currentTarget);
      const known = shown.filter(item => Number(entered.get(item.sku)) > 0);
      run(async () => {
        const { error } = await saveCosts(store, { products: Object.fromEntries(known.map(item => [item.sku, Math.round(Number(entered.get(item.sku)) * 100)])),
          labels: Object.fromEntries(known.filter(item => item.label).map(item => [item.sku, item.label])) });
        return error ? { error } : { data: true };
      }, () => { router.refresh(); return known.length ? t("Saved.") : t("Nothing to save."); });
    }}>
      <div className="campaign-controls">{shown.map(item => <label key={item.sku} className="field">{t("{sku} · {sold} sold", { sku: productName(item.sku, labels), sold: item.sold })}
        <input name={item.sku} type="number" min="0.01" max="99999" step="0.01" placeholder="PLN" /></label>)}</div>
      <p className="muted">{t("Orders with an unknown cost stay out of the result.")}
        {missing.length > 24 && " " + t.n(missing.length - 24, "{n} more product appears after this step, best sellers first.", "{n} more products appear after this step, best sellers first.")}</p>
      <div className="row"><button className="primary" disabled={pending}>{t("Save costs")}</button></div>
    </form>{notice}</section>;
}

const upTo = (limit: number | null, t: Translate) => limit === null ? "—" : limit === 0 ? t("No discount") : `${limit}%`;

/** The highest discount per product, measured on the baskets it was really sold in. */
function DiscountLimitsCard({ store, report, plan, onUse }: { store: number; report: OrdersReport; plan: Plan;
  onUse: (limit: DiscountLimit) => void }) {
  const t = useT();
  const [target, setTarget] = useState(10);
  const [busy, setBusy] = useState(false);
  const [shown, setShown] = useState(10);
  const [answer, setAnswer] = useState<{ error?: string; limits?: DiscountLimits; key?: string }>({});
  // The limits belong to these orders and this VAT rate. A change makes them outdated.
  const key = [target, plan.vat, plan.from, plan.until].join("|");
  const limits = answer.key === key ? answer.limits : undefined;

  async function find() {
    const orders = matching(report, { ...plan, sku: "" });
    if (!orders.length) return setAnswer({ error: t("No matching orders. Check the date range.") });
    setBusy(true);
    setShown(10);
    try {
      setAnswer({ key, ...await findDiscountLimits(store, { orders: planned(orders), target_percent: target,
        vat_bps: Math.round(plan.vat * 100) }) });
    } catch {
      setAnswer({ error: t("Could not calculate the discount limits. Try again.") });
    } finally {
      setBusy(false);
    }
  }

  const row = (limit: DiscountLimit) => <tr key={limit.sku ?? ""}>
    <td>{limit.sku === null ? <strong>{t("All products")}</strong> : productName(limit.sku, report.labels)}</td>
    <td className="num">{limit.sold}</td>
    <td className="num">{limit.margin_percent === null ? "—" : `${limit.margin_percent}%`}</td>
    <td className="num"><strong>{limit.safe === null ? t("Below your target today") : upTo(limit.safe, t)}</strong></td>
    <td className="num">{upTo(limit.on_target, t)}</td>
    <td className="num">{upTo(limit.no_new_loss, t)}</td>
    <td>{!!limit.safe && <button type="button" className="secondary" aria-label={t("Use in campaign") + ": " + (limit.sku ?? t("All products"))}
      onClick={() => onUse(limit)}>{t("Use")}</button>}</td>
  </tr>;

  return <section className="card stack" id="discount-limits">
    <h2>{t("How far can you discount?")}</h2>
    <p>{t("The highest discount on top of the prices your customers already paid. Every order keeps its own delivery, payment and packaging cost.")}</p>
    <form className="campaign-controls" onSubmit={event => { event.preventDefault(); void find(); }}>
      <label className="field">{t("Margin you want to keep (%)")}
        <input type="number" min={0} max={90} step={1} required value={Number.isNaN(target) ? "" : target}
          onChange={event => setTarget(event.target.valueAsNumber)} /></label>
      <button className="secondary" disabled={busy}>{busy ? t("Calculating…") : t("Find the limits")}</button>
    </form>
    {answer.error && <p className="alert" role="alert">{answer.error}</p>}
    {limits && <div className="stack" aria-live="polite">
      <div className="table-wrap"><table>
        <thead><tr><th>{t("Product")}</th><th className="num">{t("Sold")}</th><th className="num">{t("Margin today")}</th><th className="num">{t("Safe discount, up to")}</th><th className="num">{t("Keeps your margin")}</th><th className="num">{t("No new losing order")}</th><th>{t("Campaign")}</th></tr></thead>
        <tbody>{[limits.all, ...limits.products.slice(0, shown)].map(row)}</tbody>
      </table></div>
      {limits.products.length > shown && <div className="row"><button type="button" className="secondary"
        onClick={() => setShown(limits.products.length)}>{t("Show {length} more products", { length: limits.products.length - shown })}</button></div>}
      {limits.more_products > 0 && <p>{t("{more_products} products with fewer orders are not listed.", { more_products: limits.more_products })}</p>}
      {limits.all.losing_today > 0 && <p>{t("{losing_today} of {orders} orders lose money already, without a discount.", { losing_today: limits.all.losing_today, orders: limits.all.orders })}</p>}
      <p>{t("The margin counts the whole basket the product was sold in. The safe discount is the lower of the two limits. Sales volume stays the same.")}</p>
    </div>}
  </section>;
}

const stepNames: [keyof Steps, string][] = [["sales", msg("Products sold")], ["shipping", msg("Delivery paid by shoppers")], ["refunds", msg("Money returned")],
  ["goods", msg("Purchase of goods")], ["carrier", msg("Delivery company")], ["packaging", msg("Packaging")], ["payment", msg("Payment fees")], ["other", msg("Other costs of returns")]];

/** Every cost in its own row, before the offer and with it. */
function StepTable({ steps, title }: { steps: StepPair; title: string }) {
  const t = useT();
  const change = (key: keyof Steps) => {
    const value = steps.after[key] - steps.before[key];
    return value ? (value > 0 ? "+" : "") + t.money(value) : "—";
  };
  return <div className="table-wrap"><table className="tight steps-table">
    <thead><tr><th>{title}</th><th className="num">{t("Now")}</th><th className="num">{t("With this offer")}</th><th className="num">{t("Change")}</th></tr></thead>
    <tbody>{stepNames.filter(([key]) => steps.before[key] || steps.after[key]).map(([key, name]) => <tr key={key}><td>{t(name)}</td>
      <td className="num">{t.money(steps.before[key])}</td><td className="num">{t.money(steps.after[key])}</td><td className="num">{change(key)}</td></tr>)}
    <tr><td><strong>{t("Profit")}</strong></td><td className="num"><strong>{t.money(steps.before.profit)}</strong></td>
      <td className="num"><strong>{t.money(steps.after.profit)}</strong></td><td className="num"><strong>{change("profit")}</strong></td></tr></tbody>
  </table></div>;
}

function StockAndPrices({ review }: { review: CatalogReview }) {
  const t = useT();
  const flagged = review.items.filter(item => item.stock_short || item.not_a_new_low);
  return <section className="card stack">
    <h2>{t("Stock and earlier prices")}</h2>
    <p>{t.n(review.items.length, "{n} product checked", "{n} products checked")} · {t("store data from {day}", { day: review.day })} · {t.n(review.observed_days, "compared with {n} earlier day", "compared with {n} earlier days")}.
      {review.observed_days < 30 && " " + t("The 30-day comparison is complete after 30 daily updates.")}
      {review.missing > 0 && " " + t.n(review.missing, "{n} product is not in the latest store data.", "{n} products are not in the latest store data.")}</p>
    {!flagged.length && <p className="note">{t("No stock or price warnings.")}</p>}
    {flagged.length > 0 && <div className="table-wrap"><table>
      <thead><tr><th>{t("Product")}</th><th>{t("Net price now")}</th><th>{t("Campaign price")}</th><th>{t("Lowest seen")}</th><th>{t("Stock")}</th><th>{t("Sold in these orders")}</th><th>{t("Check")}</th></tr></thead>
      <tbody>{flagged.slice(0, 25).map(item => <tr key={item.sku}>
        <td>{productName(item.sku, { [item.sku]: item.label })}</td><td className="num">{t.money(item.price)}</td><td className="num">{t.money(item.campaign_price)}</td>
        <td className="num">{item.lowest_seen === null ? "—" : t.money(item.lowest_seen)}</td><td className="num">{item.stock ?? t("Not tracked")}</td><td className="num">{item.sold}</td>
        <td>{[item.stock_short && t("Stock is below these sales"), item.not_a_new_low && t("Not lower than an earlier price")].filter(Boolean).join(". ")}</td>
      </tr>)}</tbody>
    </table></div>}
  </section>;
}

function CouponFields({ name, coupon, onChange }: { name: string; coupon: PlannedCoupon; onChange: (coupon: PlannedCoupon) => void }) {
  const t = useT();
  return <>
    <label className="field">{name}<select value={coupon.kind}
      onChange={event => onChange({ ...coupon, kind: event.target.value as PlannedCoupon["kind"] })}>
      {(Object.keys(couponKinds) as PlannedCoupon["kind"][]).map(kind => <option key={kind} value={kind}>{t(couponKinds[kind])}</option>)}
    </select></label>
    <label className="field">{t("{name} amount ({unit})", { name, unit: coupon.kind === "percent" ? "%" : "PLN" })}
      <input type="number" required min={0} max={coupon.kind === "percent" ? 100 : 99999} step={coupon.kind === "percent" ? 1 : 0.01}
        value={Number.isNaN(coupon.value) ? "" : coupon.value} onChange={event => onChange({ ...coupon, value: event.target.valueAsNumber })} /></label>
  </>;
}

export function CampaignDemo({ store, connection, costs, initial, test, ai }: { store: number; connection: ConnectorStatus; costs: SavedCosts;
  initial: Inspection; test: boolean; ai: boolean }) {
  const t = useT();
  const router = useRouter();
  const [inspection, setInspection] = useState<Inspection>(initial);
  const [busy, setBusy] = useState(false);
  const [source, setSource] = useState<"none" | "sample" | "file" | "store">(connection.orders ? "store" : "none");
  const [catalog, setCatalog] = useState<Awaited<ReturnType<typeof checkCatalog>>>({});
  const [start, setStart] = useState(0);
  const [elapsed, setElapsed] = useState<{ id: string; seconds: number } | null>(null);
  const { report, error } = inspection;
  const dates = report?.orders.map(order => order.order_date.slice(0, 10)).sort() ?? [];
  const [draft, setDraft] = useState<Plan>(connection.orders ? simple : defaults);
  // The answer always belongs to the plan it was calculated for.
  const [answer, setAnswer] = useState<{ plan: Plan; result?: CampaignResult; error?: string } | null>(null);
  const errors = error || report?.review.map(row => row.order_id + " — " + t.label(row.reason)).join("\n");
  const change = (part: Partial<Plan>) => { setDraft({ ...draft, ...part }); setAnswer(null); setElapsed(null); setCatalog({}); };

  function reset(next: typeof source) {
    setStart(Date.now());
    if (next !== source) setDraft(next === "store" ? simple : defaults);
    setBusy(true);
    setSource(next);
    setAnswer(null);
    setElapsed(null);
    setCatalog({});
  }

  async function loadStore(days: number, changes: CostChanges) {
    reset("store");
    try {
      setInspection(await reportStoreOrders(store, days, changes));
      router.refresh();
    } catch {
      setInspection({ error: t("Could not reach the store orders. Try again.") });
    } finally {
      setBusy(false);
    }
  }

  async function compare() {
    if (!report) return;
    const plan = draft;
    setBusy(true);
    setElapsed(null);
    setCatalog({});
    try {
      setAnswer({ plan, ...await runPlan(store, report, plan) });
      if (plan.scenario === "coupons" && source !== "sample") await reviewCatalog(report, plan);
    } catch {
      setAnswer({ plan, error: t("Could not compare the campaign. Try again.") });
    } finally {
      setBusy(false);
    }
  }

  async function reviewCatalog(current: OrdersReport, plan: Plan) {
    const sold: Record<string, number> = {};
    for (const order of matching(current, plan))
      for (const line of order.cost_basis) if (!plan.sku || line.sku === plan.sku) sold[line.sku] = (sold[line.sku] ?? 0) + line.qty;
    if (!Object.keys(sold).length) return;
    // A basket coupon has no price per product, so only percentages and per-piece amounts change the product price.
    const coupons = [plan.first, plan.second].map(coded).filter(coupon => coupon.kind !== "fixed" && coupon.value > 0);
    try {
      setCatalog(await checkCatalog(store, { coupons, sequential: plan.sequential, price_vat_bps: Math.round(plan.vat * 100), sold }));
    } catch {
      setCatalog({ error: t("Could not check stock and prices. Try again.") });
    }
  }

  async function load(file?: File) {
    reset(file ? "file" : "sample");
    setInspection({});
    try {
      if (file && file.size > 250000) setInspection({ error: t("Choose a CSV under 250 KB.") });
      else {
        const data = file ? await file.text() : campaignSample;
        if (data.trim() === campaignSample) setSource("sample");
        setInspection(await inspectCampaign(store, data));
      }
    } catch {
      setInspection({ error: t("Could not read the file or reach the store. Try again.") });
    } finally {
      setBusy(false);
    }
  }

  const result = answer?.result;
  const plan = answer?.plan ?? draft;
  const single = plan.second.value === 0;
  const missing = report?.missing_costs?.length ?? 0;
  const chosen = [...new Set(report?.orders.flatMap(order => order.cost_basis.map(line => line.sku)) ?? [])].sort();
  return <div className="stack">
    {report && dates.length > 0 && <section className="card stack">
      <h2>{source === "sample" ? t("Your sale, tried on invented orders") : t("Your sale")}</h2>
      <form className="stack" onSubmit={event => { event.preventDefault(); void compare(); }}>
        <div className="campaign-controls">
          <label className="field">{t("What do you plan?")}<select value={draft.scenario} onChange={event => change({ scenario: event.target.value as Scenario })}>
            <option value="coupons">{t("A discount")}</option><option value="shipping">{t("Free delivery from an amount")}</option>
          </select></label>
          {draft.scenario === "coupons" ? <CouponFields name={t("Discount")} coupon={draft.first} onChange={first => change({ first })} />
            : (["threshold", "alternative", "fee"] as const).map(key => <label className="field" key={key}>
              {{ threshold: t("Free from (PLN)"), alternative: t("Compare with free from (PLN)"), fee: t("Shipping fee, net (PLN)") }[key]}
              <input type="number" min={0} max={999999} required step={0.01} value={Number.isNaN(draft[key]) ? "" : draft[key]}
                onChange={event => change({ [key]: event.target.valueAsNumber })} /></label>)}
          <label className="field">{t("Product")}<select value={draft.sku} onChange={event => change({ sku: event.target.value })}>
            <option value="">{t("All products")}</option>
            {chosen.map(sku => <option key={sku} value={sku}>{report.labels?.[sku] || sku}</option>)}
          </select></label>
          <button className="primary" disabled={busy}>{busy ? t("Calculating…") : t("Show the result")}</button>
        </div>
        <More summary={t("Second coupon, dates and VAT")}><div className="campaign-controls">
          {draft.scenario === "coupons" && <CouponFields name={t("Second coupon")} coupon={draft.second} onChange={second => change({ second })} />}
          {(["from", "until"] as const).map(key => <label key={key} className="field">{key === "from" ? t("From") : t("Through")}
            <input type="date" value={draft[key]} onChange={event => change({ [key]: event.target.value })} /></label>)}
          <label className="field">{t("VAT in your shop prices (%) · 0 for net prices")}
            <input type="number" min={0} max={100} step={0.01} required value={Number.isNaN(draft.vat) ? "" : draft.vat}
              onChange={event => change({ vat: event.target.valueAsNumber })} /></label>
          {draft.scenario === "coupons" && <label className="choice"><input type="checkbox" checked={draft.sequential}
            onChange={event => change({ sequential: event.target.checked })} /><span>{t("Apply percentages one after another")}</span></label>}
        </div></More>
      </form>
      <p className="muted small">{t.n(report.accepted_orders, "Calculated on {n} order, {first} – {last}.", "Calculated on {n} orders, {first} – {last}.", { first: t.day(dates[0]), last: t.day(dates.at(-1) ?? dates[0]) })}{" "}
        {t("The number of orders stays the same, only the price changes.")}</p>
    </section>}
    {missing > 0 && <p className="note">{t.n(missing, "{n} product has no cost, so its orders are not included.", "{n} products have no cost, so their orders are not included.")} <Link href={test ? "/products" : "/costs/orders"}>{t("Enter the costs")}</Link></p>}
    {errors && <div role={error ? "alert" : undefined} className={error ? "alert" : "muted small"}>{error || t.n(report?.review_orders ?? 0, "{n} order excluded.", "{n} orders excluded.")}{" "}
      <a download="issues.txt" href={"data:text/plain;charset=utf-8," + encodeURIComponent(errors)}>{t("Download error report")}</a></div>}
    {report && !dates.length && <p>{source === "store" ? t("No order has a known cost yet. Enter the product costs and calculate again.") : t("No complete orders. Fix the errors and choose the file again.")}</p>}
    {report?.more_orders && <p>{t("Only the latest 500 orders are included. Choose fewer days for a complete period.")}</p>}
    {answer?.error && <p className="alert" role="alert">{answer.error}</p>}
    {result && !result.count && <p role="status">{t("No matching orders. Check the date range and product.")}</p>}
    {result && result.count > 0 && <section className="stack" aria-live="polite">
      <p className={result.change < 0 ? "result loss" : "result gain"}>{result.change < 0
        ? t("With this offer you would earn {amount} less.", { amount: t.money(-result.change) })
        : result.change > 0 ? t("With this offer you would earn {amount} more.", { amount: t.money(result.change) }) : t("This offer would change nothing.")}</p>
      <p>{t.n(result.losses, "{n} of {count} orders would lose money.", "{n} of {count} orders would lose money.", { count: result.count })}</p>
      {result.extra_orders_percent !== 0 && <p className="note">{result.extra_orders_percent === null ? t("More orders would not make up for this. An average order no longer earns anything.") : t("You need {extra_orders_percent}% more orders like these to earn the same as before.", { extra_orders_percent: result.extra_orders_percent })}</p>}
      {result.steps && <StepTable steps={result.steps} title={t("Each cost separately")} />}
      {result.steps && <p className="muted small">{t("Goods, delivery and packaging cost the same as before. The payment fee is a share of what shoppers pay, so it changes with the price.")}</p>}
      {!result.risks.length && <p className="note">{t("No losses or declines in this scenario.")}</p>}
      {result.risks.length > 0 && <h3>{t("Orders hit the hardest")}</h3>}
      {result.risks.map(row => <details key={row.order_id} className="card">
        <summary>{t(row.current < 0 ? msg("{order} · Loss · {amount} — View breakdown") : msg("{order} · Decline · {amount} — View breakdown"), { order: row.order_id, amount: t.money(row.current) })}</summary>
        <div className="stack">
          {row.steps ? <StepTable steps={row.steps} title={t("This order")} /> : <p>{t("Recorded contribution {recorded} · Expenses {expenses}", { recorded: t.money(row.recorded), expenses: t.money(row.expenses) })}{row.refunded > 0 && " · " + t("Refunds at the campaign price {refunded}", { refunded: t.money(row.refunded) })}</p>}
          {report?.orders.find(order => order.order_id === row.order_id)?.cost_basis.map(line =>
            <div key={line.line_id}>{t("{sku} × {qty} · Sales {net_sales} · Goods {goods_cost}", { sku: productName(line.sku, report.labels), qty: line.qty, net_sales: t.money(line.net_sales), goods_cost: t.money(line.goods_cost) })}</div>)}
          <p>{plan.scenario === "coupons" ? [t("Net sales {sales}", { sales: t.money(row.sales) }), `${couponName(plan.first, t)}: ${t.money(row.first ?? 0)}`,
                ...(single ? [] : [t("with {coupon}: {amount}", { coupon: couponName(plan.second, t), amount: t.money(row.second ?? 0) })]),
                t("shipping {amount}", { amount: t.money(row.shipping) })].join(" · ") : t("Net sales {sales} · Basket shown to the shopper {shown} · shipping {shipping} at {threshold} PLN, {alternative_shipping} at {alternative} PLN", { sales: t.money(row.sales), shown: t.money(row.shown ?? 0), shipping: t.money(row.shipping), threshold: plan.threshold, alternative_shipping: t.money(row.alternative_shipping ?? 0), alternative: plan.alternative })}</p>
          <button type="button" className="secondary" onClick={() => setElapsed({ id: row.order_id, seconds: Math.ceil((Date.now() - start) / 1000) })}>
            {plan.scenario === "shipping" ? t("Try {alternative} PLN threshold", { alternative: plan.alternative }) : single ? t("Remove the coupon") : t("Remove second coupon")}</button>
          {elapsed?.id === row.order_id && <div className="note">{t("Alternative contribution {alternative} · Change {change}.", { alternative: t.money(row.alternative), change: t.money(row.alternative - row.current) })}
            {" "}{row.alternative > row.current ? t("Consider this alternative.") : t("This alternative does not improve contribution.")}
            {" "}{t("All orders: {alternative} instead of {current}. Preview only · {seconds}s from loading the orders.", { alternative: t.money(result.alternative_change), current: t.money(result.change), seconds: elapsed.seconds })}</div>}
        </div>
      </details>)}
      {report && <Explain key={JSON.stringify(plan)} on={ai} run={() => explainCampaign(store, planBody(report, plan))} />}
    </section>}
    {result && result.count > 0 && catalog.error && <p className="alert" role="alert">{catalog.error}</p>}
    {result && result.count > 0 && catalog.review?.day && <StockAndPrices review={catalog.review} />}
    {report && dates.length > 0 && <DiscountLimitsCard key={start} store={store} report={report} plan={draft}
      onUse={limit => change({ scenario: "coupons", sku: limit.sku ?? "", first: { kind: "percent", value: limit.safe ?? 0 },
        second: { kind: "percent", value: 0 } })} />}
    <details className="more card" open={!connection.orders && !test}><summary>{t("Use other orders")}</summary><div className="stack">
      {!!connection.orders && <StoreOrders connection={connection} costs={costs} busy={busy}
        onLoad={(days, changes) => void loadStore(days, changes)} report={source === "store" ? report : undefined} />}
      <h3>{{ none: t("From a file"), sample: t("Sample mode · synthetic orders"), file: t("Your CSV · private preview"), store: t("From a file") }[source]}</h3>
      <p>{t("Use anonymous order IDs only. Up to 100 PLN orders, amounts in grosz, excluding tax.")}</p>
      <div className="row">
        <a download="campaign.csv" href={"data:text/csv;charset=utf-8," + encodeURIComponent(campaignSample)}>{t("Download sample CSV")}</a>
        <button type="button" className="secondary" disabled={busy} onClick={() => void load()}>{t("Use sample orders")}</button>
        <label className="field">{t("Choose CSV")}<input type="file" accept=".csv,text/csv" disabled={busy}
          onChange={event => {
            const file = event.target.files?.[0];
            event.target.value = "";
            if (file) void load(file);
          }} /></label>
      </div>
      {!test && <details><summary>{t("Value test · Interview two stores")}</summary>
        <p>{t("Use roles or aliases only. Notes stay in this tab. Download each record before leaving or refreshing.")}</p>
        <Interview store={store} candidate="A" /><Interview store={store} candidate="B" />
      </details>}
    </div></details>
  </div>;
}

const pilotScope = msg("One paid campaign review for one store, with a loss breakdown and one retest after changes.");
const interviewPrompt = msg("Review this 200 PLN basket with two coupons. What would you do before launch?");

function Interview({ store, candidate }: { store: number; candidate: string }) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [demo, setDemo] = useState<{ started: number; first: number; second: number; cost: number;
    current: number; alternative: number } | null>(null);
  const [seconds, setSeconds] = useState<number | null>(null);
  const [dated, setDated] = useState(false);
  const [permission, setPermission] = useState(false);
  const [status, setStatus] = useState("");

  async function start() {
    setBusy(true);
    setError("");
    try {
      const { report } = await inspectCampaign(store, campaignSample);
      const row = report && (await runPlan(store, report, defaults)).result?.risks.find(item => item.order_id === "Demo-1");
      if (!row) {
        setError(t("Sample unavailable. Check your store connection and retry."));
        return;
      }
      setDemo({ started: Date.now(), first: row.first ?? 0, second: row.second ?? 0, cost: row.expenses,
        current: row.current, alternative: row.alternative });
    } catch {
      setError(t("Could not load the sample. Try again."));
    } finally {
      setBusy(false);
    }
  }

  return <details name="campaign-interview">
    <summary>{t("Store {candidate}", { candidate })} · {seconds !== null ? t("Interview notes") : demo ? t("Observation") : t("Start interview")}</summary>
    <form className="form" autoComplete="off" onChange={() => setStatus("")} onSubmit={event => {
      event.preventDefault();
      if (!demo) { if (!busy) void start(); return; }
      if (seconds === null) return;
      const fields = Object.fromEntries(new FormData(event.currentTarget));
      if (Object.entries(fields).some(([key, value]) => key !== "campaignDate" && typeof value === "string" && !value.trim())) {
        setStatus(t("Complete the notes using non-blank answers."));
        return;
      }
      const decision = dated ? t("Decision scheduled") : t("No decision date. Find another candidate.");
      const record = { candidate, started: new Date(demo.started).toISOString(), observationSeconds: seconds,
        prompt: interviewPrompt, pilotScope, decision, followUpAllowed: permission, pilotConfirmed: false, ...fields };
      const link = document.createElement("a");
      link.download = `campaign-interview-${candidate}.json`;
      link.href = "data:application/json;charset=utf-8," + encodeURIComponent(JSON.stringify(record, null, 2));
      link.click();
      setStatus(decision + " " + t("Pilot unconfirmed."));
    }}>
      <div hidden={!!demo && seconds === null}><label className="field">{t("How do they check campaigns today?")}
        <input type="text" name="currentMethod" required maxLength={400} pattern=".*\S.*" readOnly={!!demo && seconds === null} />
      </label></div>
      {!demo && <button className="primary" disabled={busy}>{busy ? t("Loading…") : t("Show sample and start observation")}</button>}
      {error && <p role="alert" className="alert">{error}</p>}
      {demo && <>
        <div className="note">{t("Synthetic example")} · {t(interviewPrompt)}</div>
        <dl className="facts">
          <div><dt>{t("After 20% off")}</dt><dd>{t.money(demo.first)}</dd></div>
          <div><dt>{t("After 30% off the original price")}</dt><dd>{t.money(demo.second)}</dd></div>
          <div><dt>{t("Expenses")}</dt><dd>{t.money(demo.cost)}</dd></div>
          <div><dt>{t("Contribution")}</dt><dd>{t.money(demo.current)}</dd></div>
          <div><dt>{t("Without the second coupon")}</dt><dd>{t.money(demo.alternative)}</dd></div>
        </dl>
        {seconds === null ? <>
          <p>{t("Observe quietly for five minutes. Resume at {time}.", { time: new Date(demo.started + 300000).toLocaleTimeString("en-GB") })}</p>
          <button type="button" className="secondary" onClick={() => setSeconds(Math.floor((Date.now() - demo.started) / 1000))}>{t("Finish observation")}</button>
        </> : <>
          <p>{t("Observation · {seconds}s", { seconds })} {seconds < 300 && t("· Shorter than the five-minute protocol")}</p>
          <label className="field">{t("Which campaign would they pause?")}<input type="text" required name="pause" maxLength={400} /></label>
          <label className="field">{t("What evidence is missing?")}<input type="text" required name="evidence" maxLength={400} /></label>
          <label className="field">{t("Next campaign date, if known")}<input type="date" name="campaignDate" /></label>
          <label className="field">{t("Decision maker’s role")}<input type="text" required name="decisionMaker" maxLength={100} /></label>
          <label className="field">{t("Technical lead’s role")}<input type="text" required name="technicalLead" maxLength={100} /></label>
          <label className="field">{t("Staging access")}<select name="staging"><option value="Unknown">{t("Unknown")}</option><option value="Available">{t("Available")}</option><option value="Unavailable">{t("Unavailable")}</option></select></label>
          <h3>{t("Pilot proposal")}</h3><p>{t(pilotScope)}</p>
          <label className="field">{t("Would they pay?")}<select required name="willingness" defaultValue=""><option value="">{t("Choose an answer")}</option>
            <option value="Yes">{t("Yes")}</option><option value="No">{t("No")}</option><option value="Undecided">{t("Undecided")}</option></select></label>
          <label className="field">{t("Budget source")}<input type="text" required name="budget" maxLength={200} /></label>
          <label className="field">{t("Objections")}<textarea required name="objections" maxLength={600} /></label>
          <label className="field">{t("Outcome")}<select required name="outcome" defaultValue="" 
            onChange={event => setDated(event.target.value === "Date given") /* i18n-ignore */}>
            <option value="">{t("Choose an outcome")}</option><option value="Date given">{t("Date given")}</option><option value="Requested evidence">{t("Requested evidence")}</option><option value="Not interested">{t("Not interested")}</option>
          </select></label>
          {dated && <label className="field">{t("Next decision date")}<input type="date" name="decisionDate" required /></label>}
          <label className="choice"><input type="checkbox" checked={permission} onChange={event => setPermission(event.target.checked)} />{t("Follow-up permitted")}</label>
          {permission && <label className="field">{t("Agreed next step")}<input type="text" required name="nextStep" maxLength={300} /></label>}
          <button className="primary">{t("Download store {candidate} notes", { candidate })}</button>
          <p role="status">{status}</p>
        </>}
      </>}
    </form>
  </details>;
}
