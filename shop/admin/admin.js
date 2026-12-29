"use strict";
// A copy of the shop owner's admin screens for the demo shop. It reads and writes the same orders as the storefront and
// the AgentReady console (shared/oakline.js), so a decision in the console shows up here as a status and a note.
const O = window.Oakline;
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const CODE = "https://github.com/batuhanyigitt/batuhanyigitt.github.io/tree/main/agentready-platform/commerceflow-ai/woo";
const pill = (status) => `<span class="status s-${status}">${esc(O.STATUS[status])}</span>`;
const origin = (o) => (o.source === "agent-test" ? '<span class="origin">AgentReady agent test</span>' : "");
const address = (a) => `${esc(a.name)}<br>${esc(a.street)}<br>${esc(a.postcode)} ${esc(a.city)}<br>${esc(O.COUNTRIES[a.country] || a.country)}`;
const stockOf = (p) => (p.variants ? p.variants.reduce((s, v) => s + v.stock, 0) : p.stock);
const waiting = () => O.orders().filter((o) => o.review && o.review.status === "open").length;

function nav(path) {
  const hold = O.orders().filter((o) => o.status === "on-hold").length;
  const link = (href, label, extra = "", sub = false) => `<a class="${sub ? "sub" : ""}" href="#${href}" ${path === href || (href === "/orders" && path.startsWith("/order")) ? 'aria-current="page"' : ""}>${label}${extra}</a>`;
  $("side").innerHTML = link("/", "Dashboard") + '<p class="group">WooCommerce</p>' +
    link("/orders", "Orders", hold ? `<span class="count" title="On hold">${hold}</span>` : "", true) +
    link("/products", "Products", "", true) + link("/agentready", "AgentReady", waiting() ? `<span class="count" title="Waiting for a decision">${waiting()}</span>` : "", true) +
    '<button type="button" id="reset">Reset demo data</button>';
}

function ordersTable(list) {
  return `<table class="list"><thead><tr><th>Order</th><th class="hide-phone">Date</th><th>Status</th><th class="num">Total</th></tr></thead><tbody>
    ${list.map((o) => `<tr class="link" data-href="#/order/${o.id}"><td><a href="#/order/${o.id}"><strong>#${o.id} ${esc(o.customer.name)}</strong></a>${origin(o)}</td>
    <td class="hide-phone muted">${esc(O.when(o.created))}</td><td>${pill(o.status)}</td><td class="num">${O.money(o.total)}</td></tr>`).join("") ||
    '<tr><td colspan="4" class="muted">No orders with this status.</td></tr>'}</tbody></table>`;
}

const PAGES = {
  "/": () => {
    const orders = O.orders(), sold = orders.filter((o) => o.status === "processing" || o.status === "completed");
    return `<h1>Dashboard</h1>
      <div class="notice">This is a demo copy of a shop owner's admin screens, built for this portfolio. It is not WordPress. Orders you place in the <a href="../index.html">demo shop</a> appear here and in the <a href="../../demo.html">AgentReady console</a>.</div>
      <div class="boxes"><div class="box stat"><b>${orders.length}</b><span>orders in total</span></div>
        <div class="box stat"><b>${O.money(sold.reduce((s, o) => s + o.total, 0))}</b><span>processing and completed</span></div>
        <div class="box stat"><b>${orders.filter((o) => o.status === "on-hold").length}</b><span>on hold</span></div></div>
      <div class="box review"><h2>AgentReady</h2><p>${waiting() ? `<strong>${waiting()} ${waiting() === 1 ? "order waits" : "orders wait"} for a decision.</strong> They are on hold, so nobody packs them by mistake.` : "No order waits for a decision."}</p>
        <p style="margin-top:10px"><a class="btn" href="../../demo.html#/reviews">Open the panel</a> <a class="btn light" href="#/agentready">Plugin settings</a></p></div>
      <div class="box"><h2>Latest orders</h2>${ordersTable(orders.slice(0, 6))}</div>`;
  },
  "/orders": (query) => {
    const want = query.get("status") || "all", orders = O.orders();
    const tabs = ["all", "processing", "on-hold", "completed", "cancelled"].map((s) => {
      const n = s === "all" ? orders.length : orders.filter((o) => o.status === s).length;
      return `<a href="#/orders${s === "all" ? "" : `?status=${s}`}" ${want === s ? 'aria-current="page"' : ""}>${s === "all" ? "All" : esc(O.STATUS[s])} (${n})</a>`;
    }).join(" | ");
    return `<h1>Orders <a class="btn light" href="../index.html">Add an order in the shop</a></h1><div class="filters">${tabs}</div>
      ${ordersTable(want === "all" ? orders : orders.filter((o) => o.status === want))}
      <p class="small muted" style="margin-top:10px">Orders marked “AgentReady agent test” were placed by a test agent from the console's storefront page.</p>`;
  },
  "/products": () => `<h1>Products</h1><table class="list"><thead><tr><th></th><th>Name</th><th class="hide-phone">SKU</th><th>Stock</th><th class="num">Price</th><th class="hide-phone">EAN</th></tr></thead><tbody>
    ${O.catalog.products.map((p) => `<tr><td class="thumb">${p.svg}</td><td><a href="../product/${p.slug}.html"><strong>${esc(p.name)}</strong></a><br><span class="small muted">${esc(p.category)}${p.variants ? ` · ${p.variants.map((v) => `${esc(v.name)} ${v.stock}`).join(", ")}` : ""}</span></td>
    <td class="hide-phone">${esc(p.sku)}</td><td>${stockOf(p) ? `<span class="ok">In stock (${stockOf(p)})</span>` : '<span class="no">Out of stock</span>'}</td><td class="num">${O.money(p.price)}</td>
    <td class="hide-phone">${p.gtin ? esc(p.gtin) : '<span class="no">missing</span>'}</td></tr>`).join("")}</tbody></table>`,
  "/agentready": () => `<h1>AgentReady</h1>
    <div class="notice agent">In a real shop this page is under WooCommerce → AgentReady, added by the plugin. Its code is public: <a href="${CODE}">commerceflow-ai/woo</a>.</div>
    <div class="box review"><h2>Connection</h2><p><span class="ok">Connected</span> to the AgentReady store “Oakline Home”. The plugin sends from WP-Cron after an administrator opted in.</p>
      <p style="margin-top:10px"><a class="btn" href="../../demo.html">Open the panel</a> <button class="btn light" type="button" disabled title="Not in the demo">Disconnect</button></p></div>
    <div class="box"><h2>What the plugin sends</h2><table><tbody>
      <tr><td>Products, prices, stock and costs</td><td class="ok">Sent</td></tr>
      <tr><td>Orders and refunds: amounts and products</td><td class="ok">Sent</td></tr>
      <tr><td>Customer names, addresses, phones and e-mails</td><td class="no">Never</td></tr>
      <tr><td>Anything in the checkout path</td><td class="no">Never</td></tr></tbody></table></div>
    <div class="box"><h2>Order review</h2><p>Unusual orders are put <strong>on hold</strong> and get a private note saying why. When the owner decides in the panel, the order goes back to <strong>Processing</strong> or to <strong>Cancelled</strong>, with a second note. Customers are not e-mailed about these notes.</p>
      <p class="small muted" style="margin-top:8px">For order review the panel receives signed order webhooks from WooCommerce. The rules run first; a model only suggests, and never sees names, contacts or addresses.</p></div>`,
};

function orderPage(id) {
  const o = O.order(id);
  if (!o) return `<h1>Order not found</h1><p><a href="#/orders">Back to the orders</a></p>`;
  const r = o.review;
  return `<h1>Order #${o.id} details ${origin(o)}</h1>
    <div class="order"><div>
      <div class="box"><p class="muted">Payment via Demo payment (no money moved). Placed on ${esc(O.when(o.created))}.</p>
        <div class="cols" style="margin-top:14px">
          <div><h3>General</h3><label for="status">Status</label><select id="status">${Object.entries(O.STATUS).map(([k, v]) => `<option value="${k}" ${k === o.status ? "selected" : ""}>${esc(v)}</option>`).join("")}</select>
            <p style="margin-top:8px"><button class="btn" type="button" id="update">Update</button></p></div>
          <div><h3>Billing</h3><p>${address(o.customer)}</p></div>
          <div><h3>Shipping</h3><p>${o.shipTo ? address(o.shipTo) : "Same as billing"}</p>${o.note ? `<h3 style="margin-top:10px">Customer note</h3><p class="muted">${esc(o.note)}</p>` : ""}</div></div></div>
      <div class="box"><table><thead><tr><th>Item</th><th class="num">Cost</th><th class="num">Qty</th><th class="num">Total</th></tr></thead><tbody>
        ${o.items.map((l) => `<tr><td>${esc(l.name)}${l.variant ? `<br><span class="small muted">Colour: ${esc(l.variant)}</span>` : ""}</td><td class="num">${O.money(l.price)}</td><td class="num">× ${l.qty}</td><td class="num">${O.money(l.price * l.qty)}</td></tr>`).join("")}
        <tr><td colspan="3" class="num">Shipping</td><td class="num">${O.money(o.shipping)}</td></tr><tr><td colspan="3" class="num"><strong>Order total</strong></td><td class="num"><strong>${O.money(o.total)}</strong></td></tr></tbody></table></div>
    </div><div>
      ${r ? `<div class="box review"><h2>AgentReady review</h2><p><span class="risk-${r.risk}">Risk: ${esc(r.risk)}</span> · ${esc(O.DECISION[r.status])}</p><p class="small" style="margin-top:6px">${esc(r.why)}</p>
        <p style="margin-top:10px"><a class="btn" href="../../demo.html#/reviews/${o.id}">${r.status === "open" ? "Decide in the panel" : "See it in the panel"}</a></p></div>` : ""}
      <div class="box"><h2>Order notes</h2><ul class="notes">${o.notes.slice().reverse().map((n) => `<li class="${n.by === "AgentReady" ? "agent" : ""}">${n.by === "AgentReady" ? '<span class="by">AgentReady:</span> ' : ""}${esc(n.text)}<small>${esc(O.when(n.at))}${n.by !== "AgentReady" && n.by !== "System" ? ` by ${esc(n.by)}` : ""} · private note</small></li>`).join("")}</ul>
        <label for="new-note" style="margin-top:12px">Add a note</label><textarea id="new-note" rows="2"></textarea><p style="margin-top:6px"><button class="btn light" type="button" id="add-note">Add</button></p></div>
    </div></div>`;
}

function render() {
  const [path, raw = ""] = (location.hash.replace(/^#/, "") || "/").split("?");
  const m = path.match(/^\/order\/(\d+)$/);
  nav(path);
  $("page").innerHTML = m ? orderPage(+m[1]) : (PAGES[path] || PAGES["/"])(new URLSearchParams(raw));
  document.title = `${m ? `Order #${m[1]}` : { "/orders": "Orders", "/products": "Products", "/agentready": "AgentReady" }[path] || "Dashboard"} · Shop admin (demo)`;
  $("side").classList.remove("shown"); $("menu-button").setAttribute("aria-expanded", "false");
}

document.addEventListener("click", (e) => {
  const row = e.target.closest("tr[data-href]");
  if (row && !e.target.closest("a")) { location.hash = row.dataset.href; return; }
  const id = Number((location.hash.match(/\/order\/(\d+)/) || [])[1]);
  if (e.target.id === "update") { O.setStatus(id, $("status").value); render(); return; }
  if (e.target.id === "add-note") { const text = $("new-note").value.trim(); if (text) { O.addNote(id, text); render(); } return; }
  if (e.target.id === "reset") { if (confirmReset()) { O.reset(); render(); } }
});
// No browser dialog: a second click within five seconds confirms.
let armed = 0;
function confirmReset() {
  if (Date.now() - armed < 5000) return true;
  armed = Date.now(); $("reset").textContent = "Click again to reset"; setTimeout(() => { const b = $("reset"); if (b) b.textContent = "Reset demo data"; }, 5000);
  return false;
}
$("menu-button").onclick = () => { const shown = !$("side").classList.contains("shown"); $("side").classList.toggle("shown", shown); $("menu-button").setAttribute("aria-expanded", String(shown)); };
window.addEventListener("hashchange", () => { render(); window.scrollTo(0, 0); });
O.onChange(render);
render();
