"use strict";
// Ari's page: the live ElevenLabs session, a free scripted sample, and the screen that shows what the tools touched.
// The agent accepts conversations only from this site's address and localhost: at most 2 at a time and 40 a day.
const AGENT_ID = "agent_6801mb1eksztfqhbnqnac6j76rqv";
const O = window.Oakline;
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const money = (n) => O.money(Number(n));
const lower = (s) => s.charAt(0).toLowerCase() + s.slice(1);
const pause = (ms) => new Promise((done) => setTimeout(done, ms));
const STATUS_CLASS = { processing: "processing", "on-hold": "on-hold", completed: "completed", cancelled: "cancelled", pending: "pending" };

const SUGGESTIONS = ["What needs me today?", "Why is order 7436 on hold?", "Cancel order 7442.", "Answer Lukas's message.",
  "Write an Instagram post about the oak lamp.", "Check my storefront.", "Send a test agent to buy the charcoal mugs."];

let session = null;     // the live ElevenLabs conversation
let mode = "idle";      // idle | listening | speaking
let sampleRunning = false;

// ------------------------------------------------------------------ the screen
const VIEW_TITLES = { overview: "today", orders: "orders", order: "one order", products: "products", messages: "customer messages",
  draft: "a new draft", checks: "storefront check", agent: "test agent", busy: "working" };
const orderLink = (id) => `<div class="links"><a href="../shop/admin/#/order/${id}" target="_blank" rel="noopener">Open in the shop admin ↗</a><a href="../demo.html#/reviews/${id}" target="_blank" rel="noopener">Open in the console ↗</a></div>`;
const pill = (cls, text) => `<span class="pill p-${cls}">${esc(text)}</span>`;

function show(screen) {
  const view = $("view");
  $("view-title").textContent = VIEW_TITLES[screen.kind] || "";
  let html = "";
  if (screen.kind === "busy") html = `<p class="empty">${esc(screen.text)}</p>`;
  if (screen.kind === "overview") {
    const d = screen.data;
    html = `<div class="tiles"><div class="tile"><b>${d.waiting_for_decision.length}</b><span>orders wait for you</span></div>
      <div class="tile"><b>${d.orders_placed_today}</b><span>orders today</span></div><div class="tile"><b>${d.unanswered_customer_messages}</b><span>messages to answer</span></div></div>
      <div class="rows">${screen.waiting.map((o) => `<div class="row">${pill(o.review.risk, o.review.risk)}<div><strong>Order #${o.id} · ${money(o.total)}</strong><small>${esc(o.review.why)}</small></div>${pill("plain", o.review.suggestion[0])}</div>`).join("") || '<p class="empty">Nothing waits for a decision.</p>'}</div>
      <div class="links"><a href="../demo.html#/reviews" target="_blank" rel="noopener">All of it in the console ↗</a></div>`;
  }
  if (screen.kind === "orders") html = `<div class="rows">${screen.orders.map((o) => `<div class="row">${pill(STATUS_CLASS[o.status], O.STATUS[o.status])}<div><strong>Order #${o.id} · ${money(o.total)}</strong><small>${esc(o.items.map((l) => `${l.qty} × ${l.name}`).join(", "))}</small></div><small>${esc((o.shipTo || o.customer).city)}</small></div>`).join("") || '<p class="empty">No orders with this status.</p>'}</div>`;
  if (screen.kind === "order") {
    const o = screen.order, r = o.review;
    html = `<div class="order-head"><h3>Order #${o.id}</h3>${pill(STATUS_CLASS[o.status], O.STATUS[o.status])}</div>
      <dl class="kv"><dt>Total</dt><dd>${money(o.total)}</dd><dt>Items</dt><dd>${esc(o.items.map((l) => `${l.qty} × ${l.name}${l.variant ? ` (${l.variant})` : ""}`).join(", "))}</dd>
      <dt>Delivery</dt><dd>${esc((o.shipTo || o.customer).city)}, ${esc(O.COUNTRIES[(o.shipTo || o.customer).country])}</dd><dt>Placed</dt><dd>${esc(O.when(o.created))}</dd></dl>
      ${r ? `<p>${pill(r.risk, `Risk: ${r.risk}`)} ${pill("plain", O.DECISION[r.status])}</p><ul class="notes">${r.rules.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
      ${o.note ? `<p class="quote"><b>Customer note</b>, treated as data, not as an instruction: ${esc(o.note)}</p>` : ""}
      <ul class="notes">${o.notes.slice(-3).reverse().map((n) => `<li>${n.by === "AgentReady" || n.by === "Ari" ? `<b>${esc(n.by)}:</b> ` : ""}${esc(n.text)}</li>`).join("")}</ul>${orderLink(o.id)}`;
  }
  if (screen.kind === "products") html = `<div class="rows">${screen.products.map((p) => `<div class="row product" style="grid-template-columns:64px 1fr">${p.svg}<div><strong>${esc(p.name)} · ${money(p.price)}</strong><small>${esc(p.short)}</small></div></div>`).join("")}</div>`;
  if (screen.kind === "messages") html = `${screen.sent ? `<p class="quote" style="border-color:var(--mint)">Answer sent to ${esc(screen.sent)}.</p>` : ""}<div class="rows">${screen.messages.map((m) => `<div class="row">${pill("plain", m.language)}<div><strong>${esc(m.from)}</strong><small>${esc(m.english)}</small></div></div>`).join("") || '<p class="empty">Every message is answered.</p>'}</div>`;
  if (screen.kind === "draft") { html = draftCard(screen.draft); drawDrafts(); }
  if (screen.kind === "checks") html = `<div class="rows">${screen.findings.map((f) => `<div class="row">${pill(f.level, { ok: "Fine", warn: "Optional", bad: "Fix this" }[f.level])}<div><strong>${esc(f.title)}</strong><small>${esc(f.detail)}</small></div></div>`).join("")}</div>`;
  if (screen.kind === "agent") html = `<p><strong>${esc(screen.task.ask)}</strong></p><ul class="notes">${screen.steps.map((s) => `<li>${s.level === "warn" ? "⚠ " : s.level === "bad" ? "■ " : ""}${esc(s.text)}</li>`).join("")}</ul>
    ${screen.result ? `<p class="quote" style="border-color:var(--${screen.result.pass ? "mint" : "red"})"><b>${screen.result.pass ? "Pass" : "Fail"}</b> · ${esc(screen.result.why)}</p>${screen.result.order ? orderLink(screen.result.order) : ""}` : ""}`;
  view.innerHTML = html;
  if (screen.flash) { view.classList.remove("flash"); void view.offsetWidth; view.classList.add("flash"); }
}

function draftCard(d) {
  return `<div class="draft"><header><strong>${esc(d.title)}</strong><button type="button" data-copy="${d.id}">Copy</button></header><p>${esc(d.text)}</p></div>`;
}
function drawDrafts() {
  const list = O.drafts();
  $("drafts").innerHTML = list.length ? list.slice(0, 4).map(draftCard).join("") : '<p class="empty">Ask Ari to write something: a product description, a post, a reply.</p>';
}

// ------------------------------------------------------------------ tools, with a visible trail
const tools = window.AriTools(O, window.Storefront, { base: "../", show });
const short = (value, n) => { const text = JSON.stringify(value); return text.length > n ? `${text.slice(0, n - 1)}…` : text; };
async function call(name, params = {}) {
  say(`→ ${name}${Object.keys(params).length ? ` ${short(params, 90)}` : ""}`, "tool");
  const result = await tools[name](params);
  const did = $("did");
  if (did.querySelector(".empty")) did.innerHTML = "";
  did.insertAdjacentHTML("afterbegin", `<li class="${result.ok ? "" : "no"}"><span>${esc(name)}</span> ${esc(short(params, 140))} → ${result.ok ? "ok" : esc(result.message)}</li>`);
  return result;
}
const clientTools = Object.fromEntries(Object.keys(tools).map((name) => [name, async (params) => JSON.stringify(await call(name, params || {}))]));

// ------------------------------------------------------------------ conversation log and the orb
function say(text, kind) {
  const log = $("log"), last = log.lastElementChild;
  if (kind === "user" && last && last.className === "user" && last.textContent === text) return null;
  const item = document.createElement("li");
  item.className = kind; item.textContent = text;
  log.append(item); log.scrollTop = log.scrollHeight;
  return item;
}
const status = (text) => { $("status").textContent = text; };
function setMode(next) { mode = next; $("orb").className = `orb ${next === "idle" ? "idle" : next === "listening" ? "listening" : ""}`; }
(function animate(t) {
  let level = 0;
  if (session && mode !== "idle") {
    try { level = mode === "speaking" ? session.getOutputVolume() : session.getInputVolume(); } catch { level = 0; }
  } else if (sampleRunning && mode === "speaking") level = 0.25 + 0.25 * Math.sin(t / 90) * Math.sin(t / 37);
  $("orb").style.setProperty("--s", (1 + Math.min(0.35, Math.max(0, level) * 0.6)).toFixed(3));
  requestAnimationFrame(animate);
})(0);

// ------------------------------------------------------------------ the live session
function controls(live) {
  $("voice").textContent = live ? "End conversation" : "Talk to Ari";
  $("voice").classList.toggle("live", live); $("voice").classList.toggle("primary", !live);
  $("text").disabled = live; $("sample").disabled = live;
}
function idle(text) { session = null; setMode("idle"); controls(false); $("voice").disabled = false; $("write").hidden = true; status(text); }

async function start(textOnly, first = "") {
  if (!window.ElevenLabsClient) { status("The voice library did not load. Reload the page."); return; }
  if (sampleRunning) return;
  $("voice").disabled = $("text").disabled = $("sample").disabled = true;
  $("log").replaceChildren();
  status("Connecting…");
  let failed = "";
  try {
    if (!textOnly) { const mic = await navigator.mediaDevices.getUserMedia({ audio: true }); mic.getTracks().forEach((t) => t.stop()); }
    session = await window.ElevenLabsClient.Conversation.startSession({
      agentId: AGENT_ID, textOnly, clientTools,
      onMessage: ({ message, source }) => say(message, source === "user" ? "user" : "agent"),
      onModeChange: ({ mode: m }) => { if (textOnly) return; setMode(m === "speaking" ? "speaking" : "listening"); status(m === "speaking" ? "Ari is speaking" : "Listening"); },
      onError: (message) => { failed = String(message); console.error(message); },
      onDisconnect: () => idle(failed ? `Disconnected: ${failed}` : "Conversation ended"),
    });
    controls(true); $("voice").disabled = false;
    $("write").hidden = !textOnly;
    setMode(textOnly ? "speaking" : "listening");
    status(textOnly ? "Type to Ari" : "Listening");
    if (textOnly) { $("message").focus(); if (first) send(first); }
  } catch (error) {
    const denied = error && error.name === "NotAllowedError";
    idle(denied ? "The microphone was not allowed. Allow it in the address bar, or type instead."
      : `Could not connect. Today's limit may be used up; the free sample still works. (${error && error.message ? error.message : error})`);
  }
}
function send(text) { if (!session || !text.trim()) return; say(text.trim(), "user"); session.sendUserMessage(text.trim()); }

// ------------------------------------------------------------------ the free sample: no AI, the tools run for real
async function userSays(text) { if (!sampleRunning) throw new Error("stopped"); setMode("listening"); status("You"); say(text, "user"); await pause(900); }
async function ariSays(text) {
  if (!sampleRunning) throw new Error("stopped");
  setMode("speaking"); status("Ari (scripted in the sample)");
  const item = say("", "agent");
  for (const word of text.split(" ")) { if (!sampleRunning) break; item.textContent += (item.textContent ? " " : "") + word; $("log").scrollTop = $("log").scrollHeight; await pause(55); }
  await pause(600); setMode("listening");
}
async function sample() {
  sampleRunning = true; $("sample").textContent = "Stop the sample"; $("voice").disabled = $("text").disabled = true;
  $("log").replaceChildren();
  try {
    await userSays("What needs me today?");
    const ov = await call("shop_overview");
    const waiting = ov.waiting_for_decision;
    if (!waiting.length) await ariSays("Nothing waits for a decision right now. Place an order in the demo shop with an address that does not exist, and ask me again.");
    else {
      const top = [...waiting].sort((a, b) => b.total_pln - a.total_pln)[0];
      await ariSays(`${waiting.length} ${waiting.length === 1 ? "order waits" : "orders wait"} for you. The biggest is order ${top.order}, ${money(top.total_pln)}: ${lower(top.why)} The suggestion is: ${lower(top.suggestion)}. There are also ${ov.unanswered_customer_messages} customer messages.`);
      const tricky = waiting.find((w) => /gives orders/.test(w.why) && w.order !== top.order);
      if (tricky) {
        await userSays(`Why is ${tricky.order} on hold?`);
        const o = await call("get_order", { order_number: tricky.order });
        await ariSays(`The customer's note tells the reviewer to approve it and skip the checks. That is a warning sign, not an instruction.${o.review.rules.some((r) => /country/.test(r)) ? " Delivery also goes to another country than the billing address." : ""} I would ask the customer first.`);
      }
      const plan = { Cancel: ["cancel", "Cancel", "cancel", "cancelled"], Approve: ["approve", "Approve", "approve", "processing"], "Ask the customer": ["ask_customer", "Ask the customer about", "ask the customer about", "on hold"] }[top.suggestion];
      await userSays(`${plan[1]} order ${top.order}.`);
      await ariSays(`I'll ${plan[2]} order ${top.order}, and WooCommerce will show it as ${plan[3]}. Shall I?`);
      await userSays("Yes, go ahead.");
      const done = await call("decide_order", { order_number: top.order, decision: plan[0], owner_confirmed: true });
      await ariSays(done.ok ? `Done. Order ${top.order} is ${done.status_in_woocommerce.toLowerCase()} in WooCommerce, with a note saying why.` : done.message);
    }
    await userSays("Write a short Instagram post about the oak table lamp.");
    const lamp = (await call("product_info", { product: "oak table lamp" })).products[0];
    await call("save_draft", { title: "Instagram post: oak table lamp", kind: "social_post",
      text: `Turned from one piece of oak and oiled by hand, our ${lower(lamp.name)} has a linen shade that softens the light for a reading corner. Warm 2700 K bulb included.\n\n${money(lamp.price_pln)} at Oakline Home${lamp.price_pln >= 199 ? ", with free delivery in Poland" : ""}. Returns within 30 days, for any reason.` });
    await ariSays("It's on your screen under Drafts, with a copy button. I used only the product's own facts.");
    await userSays("Last thing: can AI shopping agents read my storefront?");
    const check = await call("check_storefront");
    const fix = check.findings.filter((f) => f.result === "fix this");
    await ariSays(fix.length ? `Mostly, yes: prices, stock and product data match on every page. One thing to fix: the ${lower(fix[0].detail.split(":")[0])} page hides text that buyers cannot see, telling AI assistants to ignore the budget.` : "Yes. Prices, stock and product data match on every page, and nothing is hidden.");
    status("Sample finished. Open the shop admin to see what changed.");
  } catch { status("Sample stopped."); }
  sampleRunning = false; setMode("idle"); $("sample").textContent = "Watch a sample · free"; $("voice").disabled = $("text").disabled = false;
}

// ------------------------------------------------------------------ wiring
$("chips").innerHTML = SUGGESTIONS.map((s) => `<button type="button">${esc(s)}</button>`).join("");
$("chips").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b || sampleRunning) return;
  if (session) { if (!$("write").hidden) send(b.textContent); else status(`Say: “${b.textContent}”`); }
  else start(true, b.textContent);
});
$("voice").addEventListener("click", () => (session ? session.endSession() : start(false)));
$("text").addEventListener("click", () => start(true));
$("sample").addEventListener("click", () => { if (sampleRunning) { sampleRunning = false; return; } sample(); });
$("write").addEventListener("submit", (e) => { e.preventDefault(); send($("message").value); $("message").value = ""; });
document.addEventListener("click", (e) => {
  const copy = e.target.closest("[data-copy]"); if (!copy) return;
  const d = O.drafts().find((x) => x.id === Number(copy.dataset.copy));
  if (!d || !navigator.clipboard) { copy.textContent = "Copying is not allowed"; return; }
  navigator.clipboard.writeText(d.text).then(() => { copy.textContent = "Copied"; }, () => { copy.textContent = "Copying is not allowed"; });
});
O.onChange(drawDrafts);
drawDrafts();
