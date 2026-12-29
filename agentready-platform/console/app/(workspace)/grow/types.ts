export type Find = { name: string; why: string; buyers: string; reach: string; sell: string[]; buy: string; search_pl: string;
  search_en: string; test: string; risk: string };

export type ProductCheck = { name: string; cost: number; price: number; vat: number; delivery: number; delivery_paid: number;
  packaging: number; payment_bps: number; returns_percent: number; quantity: number; ads: number; buyers_bps: number;
  allegro_bps: number | null; amazon_bps: number | null };

export type Usual = Pick<ProductCheck, "delivery" | "delivery_paid" | "packaging" | "payment_bps" | "returns_percent">;

export type Channel = { kind: "own" | "allegro" | "amazon"; steps: Record<"price" | "delivery_paid" | "goods" | "delivery" | "packaging" | "fee" | "returns", number>;
  left: number; margin_percent: number; lowest_price: number | null; target_price: number | null; most_ads: number; most_per_sale: number;
  most_per_click: number; result: number; pieces_back: number | null; pieces_ads: number; state: "loss" | "ads" | "thin" | "good" };

export type CheckResult = { channels: Channel[]; best: Channel["kind"]; spend: number; stock_cost: number; target_percent: number };
export type Idea = CheckResult & { id: number; idea: ProductCheck };
