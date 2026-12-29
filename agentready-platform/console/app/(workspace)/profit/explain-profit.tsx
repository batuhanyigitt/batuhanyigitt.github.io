"use client";

import { Explain } from "@/components/explain";
import { explainProfit } from "./actions";

export function ExplainProfit({ store, days, on }: { store: number; days: number; on: boolean }) {
  return <Explain on={on} run={() => explainProfit(store, days)} />;
}
