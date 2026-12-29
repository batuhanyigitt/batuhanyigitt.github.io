"use client";

import Link from "next/link";
import { useState } from "react";
import { grosz, pln, useAction } from "@/components/action";
import { useT } from "@/components/i18n";
import { More } from "@/components/more";
import { addSamples, createOrders, deleteOrders, deleteProduct, placeOrder, saveProduct, suggestProducts,
  type Product, type Receipt } from "./actions";

const VAT = 1.23;
function ProductForm({ store, product, onDone }: { store: number; product?: Product; onDone: () => void }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  return <form className="campaign-controls" onSubmit={event => {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const stock = String(fields.get("stock")).trim();
    run(() => saveProduct(store, { sku: product?.sku ?? null, name: String(fields.get("name")), price: grosz(fields.get("price")) ?? 0,
      cost: grosz(fields.get("cost")), stock: stock ? Number(stock) : null, lowest: grosz(fields.get("lowest")) }), () => {
      form.reset();
      onDone();
      return t("Saved.");
    });
  }}>
    <label className="field">{t("Product name")}<input name="name" type="text" required maxLength={120} defaultValue={product?.name} autoFocus={!!product} /></label>
    <label className="field">{t("Price with VAT (PLN)")}
      <input name="price" type="number" required min="0.01" max="999999" step="0.01" defaultValue={pln(product?.price)} /></label>
    <label className="field">{t("What you pay for it, without VAT (PLN)")}
      <input name="cost" type="number" min="0.01" max="999999" step="0.01" defaultValue={pln(product?.cost)} /></label>
    <label className="field">{t("Pieces in stock")}
      <input name="stock" type="number" min="0" max="1000000" step="1" defaultValue={product?.stock ?? ""} /></label>
    <label className="field">{t("Lowest price in 30 days, with VAT (optional)")}
      <input name="lowest" type="number" min="0.01" max="999999" step="0.01" defaultValue={pln(product?.lowest)} /></label>
    <div className="row">
      <button className="primary" disabled={pending}>{product ? t("Save product") : t("Add product")}</button>
      {product && <button type="button" className="secondary" onClick={onDone}>{t("Cancel")}</button>}
    </div>
    {notice}
  </form>;
}

export function Products({ store, products, orders, ai }: { store: number; products: Product[]; orders: number; ai: boolean }) {
  const t = useT();
  const [editing, setEditing] = useState<Product | "new" | null>(null);
  const table = useAction();
  const samples = useAction();
  const ideas = useAction();
  const added = (data: { saved: string[] }) => data.saved.length
    ? t.n(data.saved.length, "{n} product added.", "{n} products added.") : t("These products are already in the shop.");

  const samplesForm = <form className="campaign-controls" onSubmit={event => {
        event.preventDefault();
        const kind = String(new FormData(event.currentTarget).get("kind"));
        samples.run(() => addSamples(store, kind), added);
      }}>
        <label className="field">{t("Samples")}<select name="kind">
          <option value="coffee">{t("8 coffee products")}</option><option value="cosmetics">{t("8 cosmetics products")}</option>
          <option value="home">{t("8 home products")}</option></select></label>
        <button className={products.length ? "secondary" : "primary"} disabled={samples.pending}>{t("Add samples")}</button>
        {samples.notice}
      </form>;
  if (!products.length) return <>
    <section className="card stack" aria-labelledby="products-h"><h2 id="products-h">{t("Start with ready products")}</h2>
      <p>{t("The fastest way to try everything. You can change or delete them later.")}</p>{samplesForm}</section>
    <section className="card stack" aria-labelledby="own-h"><h2 id="own-h">{t("Or add your own product")}</h2>
      <ProductForm key={editing && editing !== "new" ? JSON.stringify(editing) : "new"} store={store} product={editing && editing !== "new" ? editing : undefined} onDone={() => setEditing(null)} /></section>
  </>;

  return <>
    {!orders && <div className="note row between"><span>{t("The products are ready. Next, create orders for them.")}</span>
      <Link className="button" href="/products?view=orders">{t("Create test orders")}</Link></div>}
    {editing && <section className="card stack" aria-labelledby="edit-h">
      <h2 id="edit-h">{editing === "new" ? t("Add your own product") : t("Edit {name}", { name: editing.name })}</h2>
      <ProductForm key={editing && editing !== "new" ? JSON.stringify(editing) : "new"} store={store} product={editing && editing !== "new" ? editing : undefined} onDone={() => setEditing(null)} /></section>}
    {!editing && <div className="row"><button type="button" className="primary" onClick={() => setEditing("new")}>{t("Add a product")}</button></div>}
    {table.notice}
    <div className="table-wrap"><table>
      <thead><tr><th>{t("Product")}</th><th className="num">{t("Price with VAT")}</th><th className="num">{t("Cost without VAT")}</th>
        <th className="num">{t("Left per piece")}</th><th className="num">{t("Stock")}</th><th>{t("Actions")}</th></tr></thead>
      <tbody>{products.map(product => {
        const left = product.cost === null ? null : Math.round(product.price / VAT) - product.cost;
        return <tr key={product.sku}>
          <td><strong>{product.name}</strong><br /><span className="muted small">{product.sku}</span></td>
          <td className="num">{t.money(product.price)}</td>
          <td className="num">{product.cost === null ? <span className="badge warn">{t("Not known")}</span> : t.money(product.cost)}</td>
          <td className="num">{left === null ? "—" : left <= 0 ? <span className="badge bad">{t.money(left)}</span> : t.money(left)}</td>
          <td className="num">{product.stock ?? "—"}</td>
          <td><div className="row">
            <button type="button" className="link-button dark" onClick={() => { setEditing(product); window.scrollTo({ top: 0 }); }}>{t("Edit")}</button>
            <button type="button" className="link-button dark" disabled={table.pending} onClick={() => {
              if (confirm(t("Delete {name}? Orders that contain it stay.", { name: product.name })))
                table.run(() => deleteProduct(store, product.sku), () => { if (editing !== "new" && editing?.sku === product.sku) setEditing(null); });
            }}>{t("Delete")}</button>
          </div></td>
        </tr>;
      })}</tbody>
    </table></div>
    <p className="muted small">{t("Left per piece: the price without VAT minus what you pay for it. Delivery, packaging and payment fees come later.")}</p>
    <details className="more"><summary>{t("Add ready samples")}</summary>{samplesForm}</details>
    <details className="more"><summary>{t("Let AI invent products")}</summary>
      {ai ? <form className="campaign-controls" onSubmit={event => {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        ideas.run(() => suggestProducts(store, String(fields.get("description")), Number(fields.get("count"))), added);
      }}>
        <label className="field">{t("What does the shop sell?")}
          <input name="description" type="text" required minLength={3} maxLength={500} placeholder={t("Handmade candles and gift sets")} /></label>
        <label className="field">{t("How many products")}<input name="count" type="number" required min="1" max="20" defaultValue={8} /></label>
        <button className="secondary" disabled={ideas.pending}>{ideas.pending ? t("Writing…") : t("Invent products")}</button>
        {ideas.notice}
      </form> : <p className="muted">{t("AI is off.")} <Link href="/ai">{t("Turn on AI")}</Link></p>}
    </details>
  </>;
}

function DeliveryFields() {
  const t = useT();
  return <>
    <label className="field">{t("Delivery price for the shopper (PLN)")}
      <input name="fee" type="number" required min="0" max="999" step="0.01" defaultValue={14.99} /></label>
    <label className="field">{t("Free delivery from (PLN, empty: never)")}
      <input name="free_from" type="number" min="0" max="999999" step="0.01" defaultValue={200} /></label>
  </>;
}

export function MonthOfOrders({ store, orders }: { store: number; orders: number }) {
  const t = useT();
  const create = useAction();
  const remove = useAction();
  const number = { type: "number", required: true, step: 1 } as const;
  return <section className="card stack" aria-labelledby="orders-h">
    <h2 id="orders-h">{t("Create many orders at once")}</h2>
    <p>{t("The shop sells your products for a few weeks in one second. Some orders use a coupon, some come back.")}</p>
    <form className="stack" onSubmit={event => {
      event.preventDefault();
      const fields = new FormData(event.currentTarget);
      const whole = (name: string) => Number(fields.get(name));
      create.run(() => createOrders(store, { count: whole("count"), days: whole("days"), coupon_percent: whole("coupon_percent"),
        coupon_share: whole("coupon_share"), refund_share: whole("refund_share"), fee: grosz(fields.get("fee")) ?? 0,
        free_from: grosz(fields.get("free_from")) }), data => t.n(data.orders, "{n} order created.", "{n} orders created."));
    }}>
      <div className="campaign-controls">
        <label className="field">{t("Number of orders")}<input name="count" {...number} min="1" max="300" defaultValue={60} /></label>
        <label className="field">{t("Spread over the last days")}<input name="days" {...number} min="1" max="365" defaultValue={30} /></label>
        <button className="primary" disabled={create.pending}>{create.pending ? t("Creating…") : t("Create orders")}</button>
      </div>
      <More summary={t("Coupons, returns and delivery")}><div className="campaign-controls">
        <label className="field">{t("Coupon (%)")}<input name="coupon_percent" {...number} min="0" max="90" defaultValue={10} /></label>
        <label className="field">{t("Orders with the coupon (%)")}<input name="coupon_share" {...number} min="0" max="100" defaultValue={25} /></label>
        <label className="field">{t("Orders sent back (%)")}<input name="refund_share" {...number} min="0" max="100" defaultValue={5} /></label>
        <DeliveryFields />
      </div></More>
    </form>
    {create.notice}
    {orders > 0 && <div className="row">
      <span>{t.n(orders, "{n} test order in this shop.", "{n} test orders in this shop.")}</span>
      <Link className="button" href="/profit">{t("See the profit")}</Link>
      <Link href="/campaigns/check">{t("Try a sale")}</Link>
      <button type="button" className="link-button dark" disabled={remove.pending} onClick={() => {
        if (confirm(t("Delete all test orders? The products stay."))) remove.run(() => deleteOrders(store), () => t("All test orders are deleted."));
      }}>{t("Delete all test orders")}</button>
    </div>}
    {remove.notice}
  </section>;
}

export function Till({ store, products }: { store: number; products: Product[] }) {
  const t = useT();
  const { pending, run, notice } = useAction();
  const [basket, setBasket] = useState<Record<string, number>>({});
  const [kind, setKind] = useState("none");
  const [receipt, setReceipt] = useState<Receipt>();
  const lines = products.filter(product => basket[product.sku] > 0).map(product => ({ sku: product.sku, qty: basket[product.sku] }));
  const total = products.reduce((sum, product) => sum + product.price * (basket[product.sku] || 0), 0);
  if (!products.length) return null;
  return <section className="card stack" aria-labelledby="till-h">
    <h2 id="till-h">{t("Place one order")}</h2>
    <p>{t("Fill a basket like a shopper and see what you would earn on it.")}</p>
    <form className="stack" onSubmit={event => {
      event.preventDefault();
      const fields = new FormData(event.currentTarget);
      const value = Number(fields.get("value"));
      setReceipt(undefined);
      run(() => placeOrder(store, { lines, fee: grosz(fields.get("fee")) ?? 0, free_from: grosz(fields.get("free_from")),
        coupon: kind === "none" ? null : { kind: kind === "fixed" ? "fixed" : "percent", value: kind === "fixed" ? Math.round(value * 100) : value } }),
      data => { setReceipt(data); setBasket({}); });
    }}>
      <div className="campaign-controls">{products.map(product => <label key={product.sku} className="field">
        <span>{product.name} <span className="muted">· {t.money(product.price)}</span></span>
        <input type="number" min="0" max="1000" step="1" value={basket[product.sku] || ""} placeholder="0" aria-label={t("Pieces of {name}", { name: product.name })}
          onChange={event => { setBasket({ ...basket, [product.sku]: event.target.valueAsNumber || 0 }); setReceipt(undefined); }} /></label>)}</div>
      <div className="campaign-controls">
        <label className="field">{t("Coupon")}<select value={kind} onChange={event => setKind(event.target.value)}>
          <option value="none">{t("No coupon")}</option><option value="percent">{t("Percent off")}</option>
          <option value="fixed">{t("PLN off the basket")}</option></select></label>
        {kind !== "none" && <label className="field">{kind === "fixed" ? t("Coupon value (PLN)") : t("Coupon value (%)")}
          <input name="value" type="number" required min="0" max={kind === "fixed" ? 99999 : 100} step={kind === "fixed" ? 0.01 : 1} defaultValue={10} /></label>}
        <button className="primary" disabled={pending || !lines.length}>{pending ? t("Ordering…") : t("Place the order")}</button>
        {total > 0 && <span className="muted">{t("Basket {amount}, before the coupon and delivery", { amount: t.money(total) })}</span>}
      </div>
      <More summary={t("Delivery")}><div className="campaign-controls"><DeliveryFields /></div></More>
    </form>
    {notice}
    {receipt && <div className={(receipt.profit ?? 0) < 0 ? "alert" : "note"} role="status">
      <strong>{receipt.profit === null ? t("Order {order}: the profit is not known, because a product has no cost", { order: receipt.order_id })
        : receipt.profit < 0 ? t("Order {order}: you lose {amount}", { order: receipt.order_id, amount: t.money(-receipt.profit) })
        : t("Order {order}: you earn {amount}", { order: receipt.order_id, amount: t.money(receipt.profit) })}</strong>
      <p>{t("Products {before} · coupon −{discount} · delivery {delivery} · the shopper pays {charged}", { before: t.money(receipt.before),
        discount: t.money(receipt.discount), delivery: t.money(receipt.delivery), charged: t.money(receipt.charged) })}</p>
    </div>}
  </section>;
}
