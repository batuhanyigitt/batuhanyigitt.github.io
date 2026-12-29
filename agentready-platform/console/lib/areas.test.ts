import assert from "node:assert/strict";
import { test } from "node:test";
import { areasOf, here } from "./areas.ts";
import type { Me, Role, Store } from "./gateway.ts";

const shop = (role: Role, change: Partial<Store> = {}): Store => ({ id: 1, organization_id: 1, name: "Kawa", currency: "PLN", domain: null, kind: "woocommerce",
  role, capabilities: { orders: true, knowledge: true, readiness: true, ai: true }, readiness_authorization: null, ...change });
const me = (role: Role): Me => ({ user: { id: 1, email: "a@example.com", name: "Anna" },
  organizations: [{ id: 1, name: "Kawa", role, plan: { name: null, state: "none", until: null, shops: null }, stores: [] }] });
const open = (role: Role, change?: Partial<Store>) => areasOf(me(role), shop(role, change));
const hrefs = (role: Role, change?: Partial<Store>) => open(role, change).flatMap((area) => area.pages.map((page) => page.href));

test("an owner sees every part of the panel, and each page once", () => {
  assert.deepEqual(open("owner").map((area) => area.id), ["orders", "money", "books", "sell", "check", "ai", "settings"]);
  assert.equal(new Set(hrefs("owner")).size, hrefs("owner").length);
});

test("support sees only messages, answers and the own account", () => {
  assert.deepEqual(hrefs("support_agent"), ["/messages", "/reply", "/knowledge", "/account"]);
  assert.ok(!hrefs("operator").includes("/profit"));
});

test("a store without orders has no order pages, and a test shop has no connection", () => {
  assert.ok(!hrefs("owner", { capabilities: { orders: false, knowledge: false, readiness: true, ai: false } }).includes("/orders"));
  assert.ok(hrefs("owner", { kind: "test" }).includes("/products") && !hrefs("owner", { kind: "test" }).includes("/connection"));
});

test("the current page is the longest address that fits", () => {
  const at = (path: string, view: string | null = null) => here(open("owner"), path, view)?.page.href;
  assert.equal(at("/costs/orders"), "/costs/orders");
  assert.equal(at("/costs"), "/costs");
  assert.equal(at("/books"), "/books");
  assert.equal(at("/books/cash"), "/books/cash");
  assert.equal(at("/campaigns/check"), "/campaigns/check");
  assert.equal(at("/orders/1026"), "/orders");
  assert.equal(at("/pricing"), "/pricing");
  assert.equal(at("/pricing", "stock"), "/pricing?view=stock");
  assert.equal(at("/pricing", "other"), "/pricing");
  assert.equal(at("/stores/new"), "/stores");
  assert.equal(at("/"), undefined);
});
