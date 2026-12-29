import assert from "node:assert/strict";
import { test } from "node:test";
import { buyers, byDay, byProduct, byWeekday, changed, daysBetween, delivery, discount, lossReason, totals, type Order } from "./numbers.ts";

const order = (more: Partial<Order> = {}): Order => {
  const it = { id: "A", day: "2026-12-01", sales: 10000, shipping: 1000, refunds: 0, goods: 4000, carrier: 1500, packaging: 200, payment: 220, lines: [], buyer: null, ...more };
  return { ...it, profit: more.profit ?? it.sales + it.shipping - it.refunds - it.goods - it.carrier - it.packaging - it.payment, lines: more.lines ?? [[0, 1, it.sales, it.goods]] };
};

test("totals count losses apart", () => {
  const all = totals([order(), order({ goods: 12000 })]);
  assert.deepEqual([all.orders, all.revenue, all.profit, all.losing, all.lost], [2, 22000, 2160, 1, 2920]);
});

test("other costs change the profit, and nothing typed changes nothing", () => {
  assert.deepEqual(changed(order(), {}), order());
  assert.equal(changed(order(), { goods: 10 }).profit, order().profit - 400);
  assert.equal(changed(order(), { carrier: 1000 }).profit, order().profit + 500);
  assert.equal(changed(order(), { prices: -10 }).payment, 200); // the fee follows the price
  assert.equal(changed(order(), { payment: 0 }).profit, order().profit + 220);
});

test("a loss has one main reason", () => {
  assert.equal(lossReason(order({ goods: 9500 })), "price");
  assert.equal(lossReason(order({ refunds: 10000 })), "refund");
  assert.equal(lossReason(order({ sales: 2000, goods: 1000, shipping: 0, carrier: 1500 })), "delivery");
});

test("products share the profit without losing a grosz", () => {
  const orders = [order({ sales: 9000, goods: 3000, lines: [[0, 2, 6000, 2500], [1, 1, 3000, 500]] }), order({ lines: [[1, 1, 10000, 4000]] })];
  const rows = byProduct({ orders, products: [{ sku: "a", name: "A", stock: 10 }, { sku: "b", name: "B", stock: null }] }, 4);
  assert.equal(rows.reduce((sum, row) => sum + row.profit, 0), totals(orders).profit);
  assert.deepEqual(rows.map((row) => [row.name, row.qty, row.daysLeft]), [["B", 2, null], ["A", 2, 20]]);
});

test("days, weekdays and buyers", () => {
  const orders = [order({ buyer: 1 }), order({ day: "2026-12-08", buyer: 1 }), order({ day: "2026-12-02", buyer: 2 })];
  assert.equal(daysBetween("2026-12-01", "2026-12-14"), 14);
  assert.equal(byDay(orders, "2026-12-01", "2026-12-14").length, 14);
  assert.deepEqual(byWeekday(orders, "2026-12-01", "2026-12-14"), [0, 1, 0.5, 0, 0, 0, 0]); // two Tuesdays
  assert.deepEqual(buyers(orders), { all: 2, repeat: 1 });
  assert.equal(buyers([order()]), null);
});

test("a discount says how many more orders are needed", () => {
  const { now, after, needed } = discount([order()], 20);
  assert.equal(now, 5080);
  assert.equal(after, 3120);
  assert.equal(needed, 63);
  assert.equal(discount([order()], 60).needed, null); // no number of orders repairs a loss
});

test("a delivery rule: the limit counts with VAT", () => {
  const rule = { vat: 23, more: 0, near: 20 };
  assert.equal(delivery([order()], { from: 12300, fee: 1230 }, rule).change, -1000); // 100.00 + VAT = 123.00
  assert.equal(delivery([order()], { from: 12301, fee: 1230 }, rule).change, 0);
  assert.equal(delivery([order()], { from: null, fee: 2460 }, rule).change, 1000);
  const near = delivery([order()], { from: 14760, fee: 1230 }, { ...rule, more: 50 });
  assert.equal(near.change, Math.round(0.5 * (2000 * 0.6 - 1000))); // half of them add 20.00 net at a 60% margin, and stop paying 10.00
});
