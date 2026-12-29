"use client";

import { Explain } from "@/components/explain";
import { explainBooks } from "./actions";

export function ExplainBooks({ store, on }: { store: number; on: boolean }) {
  return <Explain on={on} run={() => explainBooks(store)} />;
}
