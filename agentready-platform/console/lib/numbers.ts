/** Calculations of the calculators. No imports, so that Node can test the file as it is. Amounts are net, in hundredths. */

export type Line = [product: number, qty: number, sales: number, goods: number];
export type Order = { id: string; day: string; sales: number; shipping: number; refunds: number; goods: number; carrier: number; packaging: number;
  payment: number; profit: number; lines: Line[]; buyer: number | null };
export type Product = { sku: string; name: string; stock: number | null };
export type Sources = { shop: number; file: { name: string; orders: number; from: string; to: string; saved_at: string } | null };
export type Source = "shop" | "file" | "example";
export type Numbers = { source: Source; sources: Sources; currency: string; days: number; from: string; to: string; orders: Order[]; hidden: number;
  products: Product[]; before: { orders: number; sales: number; profit: number } | null; no_cost: number; missing: string[]; left_out: number; returned: number;
  order_costs: { carrier: number; packaging: number; payment_bps: number } };

export const COSTS = ["goods", "carrier", "packaging", "payment"] as const;
export const revenue = (order: Order) => order.sales + order.shipping - order.refunds;

export function totals(orders: Order[]) {
  const all = { orders: orders.length, sales: 0, shipping: 0, refunds: 0, goods: 0, carrier: 0, packaging: 0, payment: 0, profit: 0, revenue: 0, losing: 0, lost: 0 };
  for (const order of orders) {
    for (const key of ["sales", "shipping", "refunds", "goods", "carrier", "packaging", "payment", "profit"] as const) all[key] += order[key];
    all.revenue += revenue(order);
    if (order.profit < 0) { all.losing += 1; all.lost -= order.profit; }
  }
  return all;
}

/** Other costs than the recorded ones: percent for goods, an amount for the rest. Nothing typed keeps what was paid. */
export type Change = { goods?: number; prices?: number; carrier?: number | null; packaging?: number | null; payment?: number | null };
export function changed(order: Order, change: Change): Order {
  const sales = Math.round(order.sales * (1 + (change.prices ?? 0) / 100));
  const refunds = Math.round(order.refunds * (1 + (change.prices ?? 0) / 100));
  const goods = Math.round(order.goods * (1 + (change.goods ?? 0) / 100));
  const carrier = change.carrier ?? order.carrier, packaging = change.packaging ?? order.packaging;
  const base = order.sales + order.shipping;
  // The fee is a share of what the shopper pays, so it moves with the price.
  const payment = typeof change.payment === "number" ? Math.round((sales + order.shipping) * change.payment / 100)
    : base ? Math.round(order.payment * (sales + order.shipping) / base) : order.payment;
  return { ...order, sales, refunds, goods, carrier, packaging, payment, profit: sales + order.shipping - refunds - goods - carrier - packaging - payment };
}

export type Reason = "refund" | "delivery" | "price" | "costs";
/** The one thing that explains a loss best. */
export function lossReason(order: Order): Reason {
  if (order.profit + order.refunds >= 0 && order.refunds) return "refund";
  if (order.goods >= order.sales * 0.8) return "price";
  if (order.carrier - order.shipping >= -order.profit) return "delivery";
  return "costs";
}

export type ProductRow = { name: string; qty: number; sales: number; profit: number; stock: number | null; daysLeft: number | null };
/** Delivery, packaging, fee and refunds are shared by the value of the products. */
export function byProduct(data: Pick<Numbers, "orders" | "products">, days: number): ProductRow[] {
  const rows = data.products.map((product): ProductRow => ({ name: product.name, qty: 0, sales: 0, profit: 0, stock: product.stock, daysLeft: null }));
  for (const order of data.orders) {
    const whole = order.sales || order.lines.length, shared = order.profit - (order.sales - order.goods);
    for (const [product, qty, sales, goods] of order.lines) {
      const row = rows[product];
      row.qty += qty; row.sales += sales; row.profit += sales - goods + shared * (order.sales ? sales : 1) / whole;
    }
  }
  for (const row of rows) {
    row.profit = Math.round(row.profit);
    if (row.stock !== null && row.qty) row.daysLeft = Math.floor(row.stock / (row.qty / Math.max(1, days)));
  }
  return rows.filter((row) => row.qty).sort((a, b) => b.profit - a.profit);
}

const DAY = 86_400_000;
const at = (day: string) => Date.parse(day + "T00:00:00Z");
export const daysBetween = (from: string, to: string) => Math.round((at(to) - at(from)) / DAY) + 1;

export function byDay(orders: Order[], from: string, to: string) {
  const days = new Map<string, { day: string; orders: number; revenue: number; profit: number }>();
  for (let day = at(from); day <= at(to); day += DAY) {
    const name = new Date(day).toISOString().slice(0, 10);
    days.set(name, { day: name, orders: 0, revenue: 0, profit: 0 });
  }
  for (const order of orders) {
    const row = days.get(order.day);
    if (row) { row.orders += 1; row.revenue += revenue(order); row.profit += order.profit; }
  }
  return [...days.values()];
}

/** Average orders of each weekday, Monday first. */
export function byWeekday(orders: Order[], from: string, to: string): number[] {
  const count = Array(7).fill(0), days = Array(7).fill(0);
  for (const row of byDay(orders, from, to)) {
    const weekday = (new Date(row.day + "T00:00:00Z").getUTCDay() + 6) % 7;
    count[weekday] += row.orders; days[weekday] += 1;
  }
  return count.map((value, index) => (days[index] ? value / days[index] : 0));
}

export function buyers(orders: Order[]) {
  const seen = new Map<number, number>();
  for (const { buyer } of orders) if (buyer) seen.set(buyer, (seen.get(buyer) ?? 0) + 1);
  return seen.size ? { all: seen.size, repeat: [...seen.values()].filter((count) => count > 1).length } : null;
}

/** An extra discount on every product, with the same orders. `needed` is how many more orders bring the old profit back. */
export function discount(orders: Order[], percent: number) {
  const now = totals(orders).profit, after = totals(orders.map((order) => changed(order, { prices: -percent }))).profit;
  return { now, after, needed: after > 0 && now > after ? Math.ceil((now / after - 1) * 100) : null };
}

export type Rule = { from: number | null; fee: number };
export type Assumptions = { vat: number; more: number; near: number };
/** What the same orders would have brought with another delivery rule. `from` and `fee` are with VAT, as shoppers see them. */
export function delivery(orders: Order[], rule: Rule, { vat, more, near }: Assumptions) {
  const gross = 1 + vat / 100, fee = rule.fee / gross;
  const all = totals(orders), margin = all.sales ? Math.max(0, 1 - all.goods / all.sales) : 0;
  let change = 0, free = 0, tempted = 0, extra = 0;
  for (const order of orders) {
    const basket = order.sales * gross, given = rule.from !== null && basket >= rule.from;
    const paid = given ? 0 : fee;
    if (given) free += 1;
    change += paid - order.shipping;
    if (!given && rule.from !== null && basket >= rule.from * (1 - near / 100)) {
      // Some of these shoppers add a product to reach the limit: the shop earns on it and loses the delivery fee.
      const share = more / 100, gain = (rule.from - basket) / gross * margin - fee;
      tempted += share; extra += share * gain; change += share * gain;
    }
  }
  return { change: Math.round(change), profit: Math.round(all.profit + change), free, tempted: Math.round(tempted), extra: Math.round(extra) };
}
