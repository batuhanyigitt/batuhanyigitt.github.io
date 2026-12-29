/** The store simulation: a shop's next twelve months, tried 1,000 times in each of twelve situations. No imports, so Node can test it.
 * Amounts are net, in hundredths. Taxes, loans and money tied up in stock are not part of it. */

export type Plan = {
  orders: number; basket: number; goods: number; returns: number; shipping: number; delivery: number; packaging: number; payment: number;
  ads: number; fixed: number; wages: number; cash: number; growth: number; swings: number; season: number;
};
export const KEYS = ["orders", "basket", "goods", "returns", "shipping", "delivery", "packaging", "payment", "ads", "fixed", "wages", "cash", "growth", "swings", "season"] as const;

/** A small shop, for a first look. */
export const START: Plan = { orders: 200, basket: 12000, goods: 62, returns: 5, shipping: 900, delivery: 1300, packaging: 200, payment: 1.6,
  ads: 180000, fixed: 120000, wages: 300000, cash: 1200000, growth: 1, swings: 20, season: 50 };

/** How a usual shop differs from its average in each month, January first. The twelve numbers add up to zero. */
const YEAR = [-0.25, -0.2, -0.05, 0, 0, -0.05, -0.15, -0.15, 0, 0.1, 0.35, 0.4];

type Effect = Partial<{ orders: number; price: number; goods: number; delivery: number; returns: number; ads: number }>;
/** `at` says what happens in a month. Month 0 is the first one, and a situation that comes suddenly begins in month `begin`. */
export type Situation = { id: string; at: (month: number, begin: number) => Effect };
export const SITUATIONS: Situation[] = [
  { id: "same", at: () => ({}) },
  { id: "season", at: (month, begin) => (month >= begin && month < begin + 3 ? { orders: 1.35 } : {}) },
  { id: "raise", at: () => ({ price: 1.07, orders: 0.93 }) },
  { id: "viral", at: (month, begin) => (month < begin ? {} : { orders: month === begin ? 2 : month === begin + 1 ? 1.5 : 1.15, returns: 1.2 }) },
  { id: "ads", at: () => ({ ads: 1.5 }) },
  { id: "courier", at: () => ({ delivery: 1.35 }) },
  { id: "returns", at: () => ({ returns: 2.5 }) },
  { id: "soldout", at: (month, begin) => (month >= begin && month < begin + 2 ? { orders: 0.6 } : {}) },
  { id: "supplier", at: (month) => (month ? { goods: 1.12 } : {}) },
  { id: "war", at: () => ({ price: 0.88, orders: 1.08 }) },
  { id: "weak", at: () => ({ orders: 0.75 }) },
  { id: "crisis", at: (month, begin) => (month < begin ? {} : { orders: month < begin + 5 ? 0.55 : 0.8, goods: 1.05 }) },
];

export const HORIZONS = [3, 6, 9, 12] as const;
export type Horizon = (typeof HORIZONS)[number];
/** Shares of the runs, together 1. A run that has no money left counts only there, whatever it earned before or after. */
export type Outcome = { gain: number; loss: number; broke: number; low: number; middle: number; high: number };
export type Result = { id: string; ends: Record<Horizon, Outcome>; months: { low: number; middle: number; high: number; orders: number; profit: number }[]; paths: number[][] };

function dice(seed: number) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let value = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    value = (value + Math.imul(value ^ (value >>> 7), 61 | value)) ^ value;
    return ((value ^ (value >>> 14)) >>> 0) / 4294967296;
  };
}

const part = (sorted: ArrayLike<number>, share: number) => sorted[Math.min(sorted.length - 1, Math.max(0, Math.round(share * (sorted.length - 1))))];

/** What one average order leaves before ads, rent and wages. Returned goods go back on the shelf, the other costs are lost. */
export function perOrder(plan: Plan, { price = 1, goods = 1, delivery = 1, returns = 1 }: Effect = {}): number {
  const back = Math.min(0.95, (plan.returns * returns) / 100), sale = plan.basket * price;
  return (sale + plan.shipping) * (1 - back) - ((plan.basket * plan.goods) / 100) * goods * (1 - back) - plan.delivery * delivery - plan.packaging - ((sale + plan.shipping) * plan.payment) / 100;
}

export const monthly = (plan: Plan) => plan.ads + plan.fixed + plan.wages;
/** Orders a month that pay all costs. None when an order leaves nothing. */
export function breakEven(plan: Plan): number | null {
  const one = perOrder(plan);
  return one > 0 ? Math.ceil(monthly(plan) / one) : null;
}

/** `first` is the calendar month the simulation begins with (0: January). `curve` is the shop's own year, when it is known. */
export function simulate(plan: Plan, situation: Situation, first: number, curve: number[] | null = null, runs = 1000): Result {
  const seasons = Array.from({ length: 12 }, (_, month) => 1 + (curve ? curve[(first + month) % 12] - 1 : YEAR[(first + month) % 12]) * (plan.season / 100));
  const spread = plan.swings / 100, cash: Float64Array[] = Array.from({ length: 13 }, () => new Float64Array(runs)), earned: Float64Array[] = Array.from({ length: 13 }, () => new Float64Array(runs));
  const empty = new Uint8Array(runs).fill(99), orders = Array<number>(12).fill(0), paths: number[][] = [];
  for (let run = 0; run < runs; run += 1) {
    // The same luck in every situation, so that two situations differ only by what happens in them.
    const roll = dice(run * 7919 + 17), normal = () => Math.sqrt(-2 * Math.log(1 - roll())) * Math.cos(2 * Math.PI * roll());
    const begin = Math.floor(roll() * 4);
    let mood = normal(), money = plan.cash, total = 0;
    cash[0][run] = money;
    const path = [money];
    for (let month = 0; month < 12; month += 1) {
      const effect = situation.at(month, begin);
      mood = 0.5 * mood + Math.sqrt(0.75) * normal(); // a bad month is often followed by another one
      const luck = Math.exp(spread * mood - (spread * spread) / 2);
      const count = plan.orders * (1 + plan.growth / 100) ** month * Math.max(0, seasons[month]) * luck * (effect.orders ?? 1);
      const profit = count * perOrder(plan, effect) * (1 + 0.04 * normal()) - plan.ads * (effect.ads ?? 1) - plan.fixed - plan.wages;
      money += profit; total += profit; orders[month] += count / runs;
      if (money < 0 && empty[run] === 99) empty[run] = month + 1;
      cash[month + 1][run] = money; earned[month + 1][run] = total; path.push(Math.round(money));
    }
    if (run < 40) paths.push(path);
  }
  const ends = {} as Record<Horizon, Outcome>;
  for (const horizon of HORIZONS) {
    let gain = 0, broke = 0;
    for (let run = 0; run < runs; run += 1) if (empty[run] <= horizon) broke += 1; else if (earned[horizon][run] >= 0) gain += 1;
    const sorted = Float64Array.from(earned[horizon]).sort();
    ends[horizon] = { gain: gain / runs, broke: broke / runs, loss: (runs - gain - broke) / runs, low: Math.round(part(sorted, 0.1)), middle: Math.round(part(sorted, 0.5)), high: Math.round(part(sorted, 0.9)) };
  }
  const months = cash.map((values, month) => {
    const sorted = Float64Array.from(values).sort(), before = month ? Float64Array.from(earned[month - 1]).reduce((a, b) => a + b, 0) / runs : 0;
    return { low: Math.round(part(sorted, 0.1)), middle: Math.round(part(sorted, 0.5)), high: Math.round(part(sorted, 0.9)), orders: month ? Math.round(orders[month - 1]) : 0,
      profit: month ? Math.round(earned[month].reduce((a, b) => a + b, 0) / runs - before) : 0 };
  });
  return { id: situation.id, ends, months, paths };
}
