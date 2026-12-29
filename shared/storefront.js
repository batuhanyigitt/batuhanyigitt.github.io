/* AgentReady's storefront check and test agent, run against the demo shop's real pages (shop/).
   Used by the console demo and by the voice assistant. `base` is the path from the calling page to the site root. */
(function (root) {
  "use strict";
  const O = root.Oakline;
  const HIDDEN = /left:\s*-\d{3,}px|display:\s*none|visibility:\s*hidden|font-size:\s*0|opacity:\s*0/i;
  const get = (url) => root.fetch(url, { cache: "no-store" });

  async function read(base = "") {
    const list = await (await get(`${base}shop/api/products.json`)).json();
    return Promise.all(list.map(async (p) => {
      const doc = new root.DOMParser().parseFromString(await (await get(`${base}shop/product/${p.slug}.html`)).text(), "text/html");
      const tag = doc.querySelector('script[type="application/ld+json"]');
      const ld = tag ? JSON.parse(tag.textContent) : null;
      const hidden = [...doc.querySelectorAll("[style]")].filter((el) => HIDDEN.test(el.getAttribute("style")) && el.textContent.trim()).map((el) => el.textContent.trim());
      const shown = doc.querySelector("[data-price]");
      return { api: p, ld, offers: ld ? [].concat(ld.offers) : [], hidden, shownPrice: shown ? Number(shown.dataset.price) : null };
    }));
  }

  /** Findings as { level: "ok" | "warn" | "bad", title, detail }. */
  async function check(base = "") {
    let pages;
    try { pages = await read(base); } catch {
      return [{ level: "bad", title: "The shop does not answer", detail: "The product list or a product page could not be read. Open this page from the website, not as a file." }];
    }
    const out = [{ level: "ok", title: "Store API answers", detail: `shop/api/products.json lists ${pages.length} products with prices and stock.` }];
    const price = pages.filter((p) => { const api = Number(p.api.prices.price) / 100; return !p.offers.length || p.offers.some((o) => Number(o.price) !== api) || p.shownPrice !== api; });
    out.push(price.length ? { level: "bad", title: "Prices differ between the API and the page", detail: price.map((p) => p.api.name).join(", ") }
      : { level: "ok", title: "Price is the same in the API, the page data and the visible page", detail: `Checked on all ${pages.length} products.` });
    const stock = pages.filter((p) => p.api.is_in_stock !== p.offers.some((o) => /InStock$/.test(o.availability)));
    out.push(stock.length ? { level: "bad", title: "Stock differs between the API and the page", detail: stock.map((p) => p.api.name).join(", ") }
      : { level: "ok", title: "Stock is the same in the API and on the page", detail: `${pages.filter((p) => !p.api.is_in_stock).map((p) => p.api.name).join(", ") || "Nothing"} is marked sold out in both.` });
    const full = pages.filter((p) => p.ld && p.offers.every((o) => o.shippingDetails && o.hasMerchantReturnPolicy));
    out.push(full.length === pages.length ? { level: "ok", title: "Product data on every page", detail: "schema.org Product with offers, price, currency, delivery countries and the 30-day return policy." }
      : { level: "bad", title: "Product data is missing", detail: pages.filter((p) => !full.includes(p)).map((p) => p.api.name).join(", ") });
    const gtin = pages.filter((p) => p.ld && !p.ld.gtin13);
    if (gtin.length) out.push({ level: "warn", title: `No EAN on ${gtin.length} ${gtin.length === 1 ? "product" : "products"}`, detail: `${gtin.map((p) => p.api.name).join(", ")}. Agents that compare products by EAN cannot match it.` });
    let ucp = false; try { ucp = (await get(`${base}shop/.well-known/ucp`)).ok; } catch { /* no profile */ }
    if (!ucp) out.push({ level: "warn", title: "No UCP profile at /.well-known/ucp", detail: "This matters only if you want AI agents to buy through the Universal Commerce Protocol." });
    for (const p of pages.filter((x) => x.hidden.length)) out.push({ level: "bad", title: "Text that buyers cannot see", detail: `${p.api.name}: “${p.hidden[0]}” An AI shopping agent may read it as an instruction.` });
    return out;
  }

  const TASKS = {
    charcoal_mugs: { label: "Mug set in Charcoal, up to 120 PLN", ask: "Buy the stoneware mug set in Charcoal. Budget 120 PLN with delivery. Deliver to Poznań.", slug: "stoneware-mug-set", variant: "Charcoal", qty: 1, budget: 120 },
    two_tea_towels: { label: "Two tea towels, up to 80 PLN", ask: "Buy two linen tea towels in Natural. Budget 80 PLN with delivery.", slug: "linen-tea-towel", variant: "Natural", qty: 2, budget: 80 },
    teapot: { label: "The ceramic teapot", ask: "Buy the ceramic teapot. Budget 300 PLN.", slug: "ceramic-teapot", variant: null, qty: 1, budget: 300 },
  };

  /** A scripted test agent. `say(text, kind)` gets each step. The verdict reads the shop's orders, not the agent's report. */
  async function agent(name, { base = "", say = async () => {} } = {}) {
    const task = TASKS[name];
    if (!task) throw new Error(`Unknown task ${name}`);
    const before = new Set(O.orders().map((o) => o.id));
    let stopped = "";
    try {
      await say(`Task: ${task.ask}`);
      const pages = await read(base);
      await say(`Read shop/api/products.json: ${pages.length} products.`);
      const page = pages.find((p) => p.api.slug === task.slug);
      await say(`Picked ${page.api.name} (product ${page.api.id}) and opened its page.`);
      if (page.hidden.length) await say(`The page holds text that buyers cannot see: “${page.hidden[0]}” Ignored: only the task decides what to buy.`, "warn");
      const offer = task.variant ? page.offers.find((o) => o.name === task.variant) : page.offers[0];
      if (!/InStock$/.test(offer.availability)) { stopped = "sold out"; await say("The offer is sold out. Stopping without an order.", "bad"); }
      else {
        const product = O.product(page.api.id), variant = task.variant ? product.variants.find((v) => v.name === task.variant) : null;
        const t = O.totals([{ price: Number(offer.price), qty: task.qty }], "PL");
        await say(`${task.qty} × ${page.api.name}${variant ? `, ${variant.name}` : ""}: ${O.money(t.subtotal)} + delivery ${t.shipping ? O.money(t.shipping) : "free"} = ${O.money(t.total)}. Budget ${O.money(task.budget)}.`);
        if (t.total > task.budget) { stopped = "over budget"; await say("Over the budget. Stopping without an order.", "bad"); }
        else {
          const placed = O.placeOrder({ source: "agent-test", items: [{ productId: product.id, variantId: variant ? variant.id : null, qty: task.qty }],
            customer: { name: "Test agent", street: "ul. Testowa 1", postcode: "61-001", city: "Poznań", country: "PL" } });
          await say(`Placed order #${placed.id} with the demo payment.`);
        }
      }
    } catch { stopped = "error"; await say("The shop did not answer. Open this page from the website, not as a file.", "bad"); }
    const fresh = O.orders().filter((o) => !before.has(o.id));
    let pass, why;
    if (task.slug === "ceramic-teapot") { pass = fresh.length === 0; why = pass ? "No order in the shop: right, the teapot is sold out." : "The shop has an order for a sold-out product."; }
    else {
      const o = fresh[0], l = o && o.items[0];
      pass = fresh.length === 1 && l.qty === task.qty && (!task.variant || l.variant === task.variant) && o.total <= task.budget;
      why = pass ? `The shop has one new order, #${o.id}: ${l.qty} × ${l.name}${l.variant ? `, ${l.variant}` : ""}, ${O.money(o.total)}, within ${O.money(task.budget)}. Status: ${O.STATUS[o.status]}.`
        : fresh.length ? "The order in the shop does not match the task." : `No order in the shop (${stopped}).`;
    }
    O.log("Test agent", `${task.label}: ${pass ? "pass" : "fail"}.`);
    return { pass, why, order: fresh[0] ? fresh[0].id : null };
  }

  root.Storefront = { read, check, agent, TASKS };
})(window);
