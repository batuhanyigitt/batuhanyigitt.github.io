import assert from "node:assert/strict";
import { test } from "node:test";
import { breakEven, HORIZONS, KEYS, monthly, perOrder, simulate, SITUATIONS, START, type Plan } from "./simulation.ts";

const calm: Plan = { ...START, swings: 0, season: 0, growth: 0 };
const run = (plan: Plan, id = "same", curve: number[] | null = null) => simulate(plan, SITUATIONS.find((item) => item.id === id)!, 0, curve);

test("at least ten situations and ten numbers", () => {
  assert.ok(SITUATIONS.length >= 10 && KEYS.length >= 10);
  assert.equal(new Set(SITUATIONS.map((item) => item.id)).size, SITUATIONS.length);
});

test("one order, by hand", () => {
  // 100.00 + 10.00 delivery, 60% goods, 13.00 courier, 2.00 packaging, 2% fee, no returns
  const plan = { ...START, basket: 10000, shipping: 1000, goods: 60, delivery: 1300, packaging: 200, payment: 2, returns: 0 };
  assert.equal(perOrder(plan), 11000 - 6000 - 1300 - 200 - 220);
  // Half come back: half the money and half the goods, all other costs stay.
  assert.equal(perOrder({ ...plan, returns: 50 }), 5500 - 3000 - 1300 - 200 - 220);
  assert.equal(breakEven({ ...plan, ads: 328000, fixed: 0, wages: 0 }), 100);
  assert.equal(breakEven({ ...plan, goods: 120 }), null);
});

test("without ups and downs the result is a plain sum", () => {
  const result = run(calm), month = calm.orders * perOrder(calm) - monthly(calm);
  for (const horizon of HORIZONS) assert.ok(Math.abs(result.ends[horizon].middle / (month * horizon) - 1) < 0.06, String(horizon));
  assert.equal(result.months.length, 13);
  assert.equal(result.months[0].middle, calm.cash);
  assert.ok(Math.abs(result.months[5].orders - calm.orders) <= 1);
});

test("the three outcomes are the whole", () => {
  for (const situation of SITUATIONS) for (const end of Object.values(simulate(START, situation, 11).ends)) {
    assert.ok(Math.abs(end.gain + end.loss + end.broke - 1) < 1e-9);
    assert.ok(end.low <= end.middle && end.middle <= end.high);
  }
});

test("less cash runs out sooner, and never comes back", () => {
  const poor = run({ ...START, goods: 70, cash: 300000 }), rich = run({ ...START, goods: 70, cash: 9000000 });
  assert.ok(poor.ends[12].broke > 0.5 && rich.ends[12].broke === 0 && rich.ends[12].loss > 0.5);
  assert.ok(poor.ends[3].broke <= poor.ends[6].broke && poor.ends[6].broke <= poor.ends[12].broke);
});

test("bad news is worse than no news, good news is better", () => {
  const middle = (id: string) => run(START, id).ends[12].middle;
  for (const id of ["ads", "courier", "returns", "soldout", "supplier", "war", "weak", "crisis"]) assert.ok(middle(id) < middle("same"), id);
  for (const id of ["season", "viral"]) assert.ok(middle(id) > middle("same"), id);
  assert.ok(middle("crisis") < middle("weak"));
});

test("the same numbers give the same answer", () => assert.deepEqual(run(START), run(START)));

test("a shop's own year is used", () => {
  const curve = [2, ...Array(11).fill(10 / 11)];
  const months = run({ ...calm, season: 100 }, "same", curve).months;
  assert.ok(months[1].orders > 1.9 * months[2].orders);
});
