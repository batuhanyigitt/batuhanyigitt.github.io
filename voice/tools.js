/* Ari's tools. The ElevenLabs agent calls them by name; they run here, in the browser, on the demo shop's data
   (shared/oakline.js), so what Ari does shows up in the shop admin and the console at once.
   Every answer is { ok: true, ... } or { ok: false, message }. Customer names and street addresses never leave this file:
   the model gets order numbers, amounts, cities and the reasons a rule gave. */
(function (root) {
  "use strict";

  function AriTools(O, S, { base = "", show = () => {} } = {}) {
    const fail = (message) => ({ ok: false, message });
    const DECISIONS = { approve: "approved", ask_customer: "asked", cancel: "cancelled" };
    const STATUSES = ["processing", "on-hold", "completed", "cancelled"];
    const findOrder = (n) => O.order(Number(String(n ?? "").replace(/\D/g, "")));
    const summary = (o) => o.items.map((l) => `${l.qty} × ${l.name}${l.variant ? ` (${l.variant})` : ""}`).join(", ");
    const brief = (o) => ({ order: o.id, placed: o.created.replace("T", " "), total_pln: o.total, status: O.STATUS[o.status], items: summary(o),
      delivery_city: (o.shipTo || o.customer).city, waiting_for_decision: Boolean(o.review && o.review.status === "open"),
      placed_by: o.source === "agent-test" ? "AgentReady test agent" : "a customer" });
    const confirmFirst = "Not done. Read back what will happen and ask the owner for a clear yes, then call again with owner_confirmed true.";

    const tools = {
      shop_overview() {
        const orders = O.orders(), today = O.now().slice(0, 10);
        const waiting = orders.filter((o) => o.review && o.review.status === "open");
        const result = { ok: true, now: O.now().replace("T", " "), shop: "Oakline Home",
          waiting_for_decision: waiting.map((o) => ({ order: o.id, total_pln: o.total, risk: o.review.risk, why: o.review.why, suggestion: o.review.suggestion[0] })),
          orders_placed_today: orders.filter((o) => o.created.startsWith(today)).length,
          by_status: Object.fromEntries(STATUSES.map((s) => [O.STATUS[s], orders.filter((o) => o.status === s).length])),
          unanswered_customer_messages: O.messages().filter((m) => m.open).length,
          december: { sales_pln: 20392, left_after_all_costs_pln: 2790, orders: 118, next_tax: "VAT 3,813 PLN by 25 January" } };
        show({ kind: "overview", waiting, data: result });
        return result;
      },
      list_orders({ status = "all", limit = 8 } = {}) {
        let orders = O.orders();
        if (status === "waiting") orders = orders.filter((o) => o.review && o.review.status === "open");
        else if (status !== "all") { if (!STATUSES.includes(status)) return fail(`Status must be one of: waiting, all, ${STATUSES.join(", ")}.`); orders = orders.filter((o) => o.status === status); }
        const list = orders.slice(0, Math.max(1, Math.min(20, Number(limit) || 8)));
        show({ kind: "orders", orders: list, status });
        return { ok: true, count: orders.length, orders: list.map(brief) };
      },
      get_order({ order_number } = {}) {
        const o = findOrder(order_number);
        if (!o) return fail(`There is no order ${order_number}.`);
        show({ kind: "order", order: o });
        return { ok: true, ...brief(o), shipping_pln: o.shipping,
          lines: o.items.map((l) => ({ product: l.name, colour: l.variant || null, quantity: l.qty, price_pln: l.price })),
          billing_city: o.customer.city, delivery_country: (o.shipTo || o.customer).country, customer_note: o.note || null,
          review: o.review ? { risk: o.review.risk, why: o.review.why, rules: o.review.rules, suggestion: o.review.suggestion[0],
            suggestion_reason: o.review.suggestion[1], decision: O.DECISION[o.review.status] } : null,
          notes: o.notes.map((n) => `${n.by === "AgentReady" || n.by === "Ari" ? `${n.by}: ` : ""}${n.text}`) };
      },
      decide_order({ order_number, decision, owner_confirmed } = {}) {
        const o = findOrder(order_number);
        if (!o) return fail(`There is no order ${order_number}.`);
        if (!o.review || o.review.status !== "open") return fail(`Order ${o.id} is not waiting for a decision. Its status is ${O.STATUS[o.status]}.`);
        if (!DECISIONS[decision]) return fail("The decision must be approve, ask_customer or cancel.");
        if (owner_confirmed !== true) return fail(confirmFirst);
        const after = O.decide(o.id, DECISIONS[decision], "Owner");
        O.addNote(o.id, `Decided with Ari, the voice assistant: ${decision.replace("_", " ")}.`, "Ari");
        show({ kind: "order", order: O.order(o.id), flash: true });
        return { ok: true, order: o.id, decision: O.DECISION[after.review.status], status_in_woocommerce: O.STATUS[after.status] };
      },
      set_order_status({ order_number, status, owner_confirmed } = {}) {
        const o = findOrder(order_number);
        if (!o) return fail(`There is no order ${order_number}.`);
        if (!STATUSES.includes(status)) return fail(`Status must be one of: ${STATUSES.join(", ")}.`);
        if (o.status === status) return fail(`Order ${o.id} is already ${O.STATUS[status]}.`);
        if (owner_confirmed !== true) return fail(confirmFirst);
        const after = O.setStatus(o.id, status, "Ari");
        show({ kind: "order", order: after, flash: true });
        return { ok: true, order: o.id, status_in_woocommerce: O.STATUS[after.status] };
      },
      add_order_note({ order_number, text } = {}) {
        const o = findOrder(order_number);
        if (!o) return fail(`There is no order ${order_number}.`);
        if (!String(text ?? "").trim()) return fail("The note is empty.");
        const after = O.addNote(o.id, String(text).trim(), "Ari");
        show({ kind: "order", order: after, flash: true });
        return { ok: true, order: o.id, note: "Saved as a private note. The customer is not told." };
      },
      product_info({ product } = {}) {
        const all = O.catalog.products, q = String(product ?? "").trim().toLowerCase();
        const found = q ? all.filter((p) => p.name.toLowerCase().includes(q) || q.includes(p.name.toLowerCase().split(" ")[0]) || p.slug.includes(q.replace(/\s+/g, "-"))) : all;
        if (!found.length) return fail(`No product matches "${product}". Products: ${all.map((p) => p.name).join(", ")}.`);
        show({ kind: "products", products: found });
        return { ok: true, products: found.map((p) => ({ name: p.name, price_pln: p.price, category: p.category, summary: p.short, description: p.text, sku: p.sku,
          in_stock: p.variants ? p.variants.filter((v) => v.stock > 0).map((v) => `${v.name}: ${v.stock}`) : p.stock, sold_out_colours: p.variants ? p.variants.filter((v) => !v.stock).map((v) => v.name) : [] })) };
      },
      customer_messages() {
        const open = O.messages().filter((m) => m.open);
        show({ kind: "messages", messages: open });
        return { ok: true, messages: open.map((m) => ({ id: m.id, from: m.from, language: m.language, text: m.text, in_english: m.english,
          suggested_answer: m.answer, rule_it_quotes: `${m.source[0]}: ${m.source[1]}` })) };
      },
      answer_message({ message_id, reply, owner_confirmed } = {}) {
        const m = O.messages().find((x) => x.id === Number(message_id));
        if (!m) return fail(`There is no message ${message_id}.`);
        if (!m.open) return fail(`The message from ${m.from} is already answered.`);
        if (owner_confirmed !== true) return fail(confirmFirst);
        O.answerMessage(m.id, String(reply || m.answer).trim(), "Ari");
        show({ kind: "messages", messages: O.messages().filter((x) => x.open), sent: m.from });
        return { ok: true, message: m.id, sent_to: m.from, note: "Marked as answered. In the demo nothing is e-mailed." };
      },
      save_draft({ title, kind = "other", text } = {}) {
        if (!String(text ?? "").trim()) return fail("The draft is empty.");
        const d = O.saveDraft({ title: title || "Draft", kind, text: String(text).trim() });
        show({ kind: "draft", draft: d });
        return { ok: true, draft: d.id, where: "It is on the screen, under Drafts, with a copy button." };
      },
      async check_storefront() {
        show({ kind: "busy", text: "Reading the shop's product pages…" });
        const findings = await S.check(base);
        show({ kind: "checks", findings });
        O.log("Ari", `Checked the storefront: ${findings.filter((f) => f.level === "bad").length} to fix.`);
        return { ok: true, findings: findings.map((f) => ({ result: { ok: "fine", warn: "optional", bad: "fix this" }[f.level], title: f.title, detail: f.detail })) };
      },
      async run_agent_test({ task } = {}) {
        if (!S.TASKS[task]) return fail(`The task must be one of: ${Object.keys(S.TASKS).join(", ")}.`);
        const steps = [];
        show({ kind: "agent", task: S.TASKS[task], steps });
        const result = await S.agent(task, { base, say: async (text, level = "") => { steps.push({ text, level }); show({ kind: "agent", task: S.TASKS[task], steps }); } });
        show({ kind: "agent", task: S.TASKS[task], steps, result });
        return { ok: true, task: S.TASKS[task].ask, passed: result.pass, verdict: result.why, steps: steps.map((s) => s.text) };
      },
    };
    // A tool that throws still answers, so the agent can say that nothing was changed.
    return Object.fromEntries(Object.entries(tools).map(([name, fn]) => [name, async (input = {}) => {
      try { return await fn(input || {}); } catch (error) { return fail(`The shop could not do that, nothing was changed. (${error && error.message ? error.message : error})`); }
    }]));
  }

  root.AriTools = AriTools;
})(typeof window !== "undefined" ? window : globalThis);
