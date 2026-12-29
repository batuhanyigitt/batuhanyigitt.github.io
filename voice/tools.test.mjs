// Ari's tools against the demo shop's data, without a browser and without a model.
// Run from the repository root: node --test voice/tools.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

function shop() {
  const store = new Map();
  const window = {
    localStorage: { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) },
    addEventListener() {},
  };
  window.window = window;
  const context = vm.createContext({ window, Intl, Date, Math, JSON, Object, Array, String, Number, Error, Set, Map, Promise });
  for (const file of ["shared/catalog.js", "shared/oakline.js", "voice/tools.js"]) vm.runInContext(readFileSync(file, "utf8"), context, { filename: file });
  const shown = [];
  const tools = window.AriTools(window.Oakline, { TASKS: {}, check: async () => [], agent: async () => ({}) }, { show: (s) => shown.push(s) });
  return { O: window.Oakline, tools, shown };
}

const PRIVATE = ["Jan Testowy", "Kwiatowa", "Anna Przykładowa", "Półwiejska", "Kastanienallee", "Ewa Próbna", "Głogowska", "Długa 5"];

test("the overview lists the orders that wait, without names or streets", async () => {
  const { tools } = shop();
  const answer = await tools.shop_overview();
  assert.equal(answer.ok, true);
  assert.deepEqual([...answer.waiting_for_decision.map((w) => w.order)].sort(), [7436, 7439, 7442]);
  assert.equal(answer.unanswered_customer_messages, 3);
  for (const text of PRIVATE) assert.ok(!JSON.stringify(answer).includes(text), text);
});

test("an order shows the rules and the suggestion, but no name or street", async () => {
  const { tools } = shop();
  const answer = await tools.get_order({ order_number: "#7442" });
  assert.equal(answer.ok, true);
  assert.equal(answer.review.suggestion, "Cancel");
  assert.match(answer.review.rules.join(" "), /31-999 is not a Kraków postcode/);
  for (const text of PRIVATE) assert.ok(!JSON.stringify(answer).includes(text), text);
  const all = await tools.list_orders({ status: "all", limit: 20 });
  for (const text of PRIVATE) assert.ok(!JSON.stringify(all).includes(text), text);
});

test("a decision needs the owner's yes first", async () => {
  const { O, tools } = shop();
  const refused = await tools.decide_order({ order_number: 7442, decision: "cancel" });
  assert.equal(refused.ok, false);
  assert.match(refused.message, /clear yes/);
  assert.equal(O.order(7442).status, "on-hold");
  const done = await tools.decide_order({ order_number: 7442, decision: "cancel", owner_confirmed: true });
  assert.deepEqual([done.ok, done.status_in_woocommerce], [true, "Cancelled"]);
  assert.ok(O.order(7442).notes.some((n) => n.by === "Ari"));
  assert.equal((await tools.decide_order({ order_number: 7442, decision: "approve", owner_confirmed: true })).ok, false);
});

test("only flagged orders can be decided, and the decision must be known", async () => {
  const { tools } = shop();
  assert.match((await tools.decide_order({ order_number: 7441, decision: "approve", owner_confirmed: true })).message, /not waiting/);
  assert.match((await tools.decide_order({ order_number: 7439, decision: "ship it", owner_confirmed: true })).message, /approve, ask_customer or cancel/);
  assert.match((await tools.get_order({ order_number: 1 })).message, /no order 1/);
});

test("approving sends the order back to processing", async () => {
  const { O, tools } = shop();
  await tools.decide_order({ order_number: 7439, decision: "approve", owner_confirmed: true });
  assert.equal(O.order(7439).status, "processing");
  assert.equal((await tools.shop_overview()).waiting_for_decision.length, 2);
});

test("status changes and notes are written to the order", async () => {
  const { O, tools } = shop();
  assert.equal((await tools.set_order_status({ order_number: 7441, status: "completed" })).ok, false);
  assert.equal((await tools.set_order_status({ order_number: 7441, status: "completed", owner_confirmed: true })).ok, true);
  assert.equal(O.order(7441).status, "completed");
  assert.equal((await tools.add_order_note({ order_number: 7441, text: " " })).ok, false);
  await tools.add_order_note({ order_number: 7441, text: "Customer asked for gift wrap." });
  assert.ok(O.order(7441).notes.some((n) => n.by === "Ari" && n.text === "Customer asked for gift wrap."));
});

test("answering a message needs a yes, then marks it answered", async () => {
  const { O, tools } = shop();
  const list = await tools.customer_messages();
  assert.equal(list.messages.length, 3);
  assert.equal((await tools.answer_message({ message_id: 2, reply: "Leider nein." })).ok, false);
  const sent = await tools.answer_message({ message_id: 2, reply: "Hallo Lukas, leider nein.", owner_confirmed: true });
  assert.equal(sent.sent_to, "Lukas");
  assert.equal(O.messages().find((m) => m.id === 2).sent, "Hallo Lukas, leider nein.");
  assert.equal((await tools.customer_messages()).messages.length, 2);
});

test("drafts are saved and shown", async () => {
  const { O, tools, shown } = shop();
  assert.equal((await tools.save_draft({ title: "Lamp", text: "" })).ok, false);
  const saved = await tools.save_draft({ title: "Oak lamp description", kind: "product_description", text: "Turned from one piece of oak." });
  assert.equal(saved.ok, true);
  assert.equal(O.drafts()[0].title, "Oak lamp description");
  assert.equal(shown.at(-1).kind, "draft");
});

test("product facts include stock per colour", async () => {
  const { tools } = shop();
  const answer = await tools.product_info({ product: "mug" });
  assert.equal(answer.products[0].name, "Stoneware mug set, 4 pieces");
  assert.deepEqual([...answer.products[0].sold_out_colours], ["Sage"]);
  assert.equal((await tools.product_info({ product: "sofa" })).ok, false);
});
