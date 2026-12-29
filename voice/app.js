"use strict";

// The ElevenLabs agent is public, but it only accepts conversations from this site's address (and localhost),
// at most 2 at a time and 40 a day. Its four tools run here, in the browser, on the same rules as engine.py.
const AGENT_ID = "agent_8001mb0p6bq5esxtxsvyg08cehsp";

const $ = (id) => document.getElementById(id);
const { SALON, Engine, tools, browserStore, salonNow } = window.Booking;
const engine = new Engine({ store: browserStore() });
const run = tools(engine);
let chosen = null; // the slot picked in the demo form
let fresh = null;  // id of the newest booking, marked in the calendar
let session = null;

const today = () => salonNow().slice(0, 10);
const addDays = (day, n) => { const d = new Date(`${day}T12:00:00Z`); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };
const isOpen = (day) => { const weekday = (new Date(`${day}T12:00:00Z`).getUTCDay() + 6) % 7; return Boolean(SALON.hours[weekday]) && !SALON.closed.includes(day); };
const nextOpen = (day) => { for (let i = 0; i < 14; i += 1) { const d = addDays(day, i); if (isOpen(d)) return d; } return day; };
const el = (tag, className, text) => { const node = document.createElement(tag); if (className) node.className = className; if (text !== undefined) node.textContent = text; return node; };

function answer(target, data, okText) {
  const box = el("p", `answer ${data.ok ? "ok" : "no"}`, data.ok ? okText : data.message);
  $(target).replaceChildren(box);
}

function toolLine(name, input) { return el("p", "tool", `${name} ${JSON.stringify(input)}`); }

// Calendar ---------------------------------------------------------------------------------------------------------

function showDay(day) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return;
  $("day").value = day;
  if (!isOpen(day)) { $("grid").replaceChildren(el("p", "closed", "Salon bu gün kapalı.")); return; }
  const bookings = engine.dayView(day);
  $("grid").replaceChildren(...SALON.staff.map((person) => {
    const column = el("div");
    column.append(el("h3", "", person));
    const mine = bookings.filter((b) => b.staff === person);
    for (const b of mine) {
      const card = el("div", b.id === fresh ? "visit new" : "visit");
      card.append(el("b", "", `${b.time}–${b.end.slice(11)}`), el("br"), `${b.name}, ${b.service}`);
      column.append(card);
    }
    if (!mine.length) column.append(el("p", "empty", "Randevu yok"));
    return column;
  }));
}

// Credit-free demo ---------------------------------------------------------------------------------------------------

function look() {
  const input = { service: $("service").value, day: $("when").value };
  if ($("staff").value) input.staff = $("staff").value;
  if ($("after").value.trim()) input.after = $("after").value.trim();
  const data = run.find_slots(input);
  chosen = null;
  $("book-form").hidden = true;
  $("slots").replaceChildren(toolLine("find_slots", input));
  if (!data.ok || !data.slots.length) { answer("demo-answer", { ok: false, message: data.message }, ""); }
  else {
    $("demo-answer").replaceChildren();
    for (const slot of data.slots) {
      const button = el("button", "", `${slot.time} · ${slot.staff}`);
      button.type = "button";
      button.setAttribute("aria-pressed", "false");
      button.addEventListener("click", () => {
        chosen = slot;
        for (const other of $("slots").querySelectorAll("button")) other.setAttribute("aria-pressed", String(other === button));
        $("book-form").hidden = false;
        $("name").focus();
      });
      $("slots").append(button);
    }
  }
  if (data.ok) showDay(input.day);
}

function book(event) {
  event.preventDefault();
  if (!chosen) return;
  const input = { service: $("service").value, staff: chosen.staff, start: chosen.start, name: $("name").value, phone: $("phone").value };
  const data = run.book_appointment(input);
  if (data.ok) {
    fresh = data.booking.id;
    answer("demo-answer", data, `Kaydedildi: ${data.booking.day}, ${data.booking.time}, ${data.booking.staff} ile ${data.booking.service}.`);
    $("demo-answer").prepend(toolLine("book_appointment", { ...input, phone: "…" }));
    $("book-form").hidden = true;
    $("slots").replaceChildren();
    $("find-phone").value = $("phone").value;
    showDay(data.booking.start.slice(0, 10));
  } else {
    answer("demo-answer", data, "");
  }
}

function find() {
  const phone = $("find-phone").value;
  const data = run.find_appointments({ phone });
  if (!data.ok) { answer("found", data, ""); return; }
  if (!data.bookings.length) { $("found").replaceChildren(el("p", "answer no", "Bu numaraya ait gelecek randevu yok.")); return; }
  const list = el("ul", "services");
  for (const b of data.bookings) {
    const row = el("li");
    const cancel = el("button", "button quiet", "İptal et");
    cancel.type = "button";
    cancel.style.padding = "4px 12px";
    cancel.addEventListener("click", () => {
      const result = run.cancel_appointment({ booking_id: b.id, phone });
      answer("found", result, `İptal edildi: ${b.day}, ${b.time}, ${b.service}.`);
      if (result.ok) showDay(b.start.slice(0, 10));
    });
    row.append(el("span", "", `${b.day}, ${b.time} · ${b.staff} · ${b.service}`), cancel);
    list.append(row);
  }
  $("found").replaceChildren(list);
}

// Real agent -------------------------------------------------------------------------------------------------------

function say(text, kind) {
  const last = $("log").lastElementChild;
  if (kind === "user" && last && last.className === kind && last.textContent === text) return;
  $("log").append(el("li", kind, text));
  $("log").scrollTop = $("log").scrollHeight;
}

const status = (text) => { $("status").textContent = text; };

// Each tool answer goes back to the agent as text. A refusal is an answer too, so it can react to it.
function clientTool(name, note, after) {
  return async (input = {}) => {
    say(note, "tool");
    let data;
    try { data = run[name](input); } catch { data = { ok: false, message: "Takvime ulaşılamadı, işlem yapılmadı." }; }
    if (data.ok && after) after(data, input);
    return JSON.stringify(data);
  };
}

const clientTools = {
  find_slots: clientTool("find_slots", "Takvime bakıyor", (_, input) => showDay(input.day)),
  book_appointment: clientTool("book_appointment", "Randevuyu kaydediyor", (data) => { fresh = data.booking.id; showDay(data.booking.start.slice(0, 10)); }),
  find_appointments: clientTool("find_appointments", "Randevularını arıyor"),
  cancel_appointment: clientTool("cancel_appointment", "Randevuyu iptal ediyor", (data) => showDay(data.booking.start.slice(0, 10))),
};

function idle(text) {
  session = null;
  $("voice").textContent = "Konuşmaya başla";
  $("voice").classList.remove("live");
  $("voice").disabled = $("text").disabled = false;
  $("write").hidden = true;
  status(text);
}

async function start(textOnly) {
  if (!window.ElevenLabsClient) { status("Konuşma aracı yüklenemedi. Sayfayı yenile."); return; }
  $("voice").disabled = $("text").disabled = true;
  $("log").replaceChildren();
  status("Bağlanıyor…");
  let failed = "";
  try {
    if (!textOnly) {
      const microphone = await navigator.mediaDevices.getUserMedia({ audio: true });
      microphone.getTracks().forEach((track) => track.stop());
    }
    session = await window.ElevenLabsClient.Conversation.startSession({
      agentId: AGENT_ID,
      textOnly,
      clientTools,
      onMessage: ({ message, source }) => say(message, source === "user" ? "user" : "agent"),
      onModeChange: ({ mode }) => { if (!textOnly) status(mode === "speaking" ? "Asistan konuşuyor" : "Seni dinliyor"); },
      onError: (message) => { failed = String(message); console.error(message); },
      onDisconnect: () => idle(failed ? `Bağlantı kesildi: ${failed}` : "Görüşme bitti"),
    });
    $("voice").disabled = false;
    $("voice").textContent = "Görüşmeyi bitir";
    $("voice").classList.add("live");
    $("write").hidden = !textOnly;
    status(textOnly ? "Yazabilirsin" : "Seni dinliyor");
    if (textOnly) $("message").focus();
  } catch (error) {
    const denied = error && error.name === "NotAllowedError";
    idle(denied ? "Mikrofona izin verilmedi. Adres çubuğundan izin ver ve tekrar dene."
      : `Bağlanamadım. Günlük sınır dolmuş olabilir; kredisiz demoyu deneyebilirsin. (${error && error.message ? error.message : error})`);
  }
}

// Wiring -----------------------------------------------------------------------------------------------------------

function selectTab(name) {
  for (const tab of ["demo", "agent"]) {
    $(`tab-${tab}`).setAttribute("aria-selected", String(tab === name));
    $(tab).hidden = tab !== name;
  }
}

$("tab-demo").addEventListener("click", () => selectTab("demo"));
$("tab-agent").addEventListener("click", () => selectTab("agent"));
$("look").addEventListener("click", look);
$("book-form").addEventListener("submit", book);
$("find").addEventListener("click", find);
$("voice").addEventListener("click", () => (session ? session.endSession() : start(false)));
$("text").addEventListener("click", () => start(true));
$("write").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = $("message").value.trim();
  if (!text || !session) return;
  say(text, "user");
  session.sendUserMessage(text);
  $("message").value = "";
});
$("prev").addEventListener("click", () => showDay(addDays($("day").value || today(), -1)));
$("next").addEventListener("click", () => showDay(addDays($("day").value || today(), 1)));
$("day").addEventListener("change", () => showDay($("day").value));
$("reset").addEventListener("click", () => { engine.store.save([]); fresh = null; $("found").replaceChildren(); showDay($("day").value || today()); });

for (const s of SALON.services) {
  $("service").append(new Option(s.name, s.name));
  const item = el("li");
  item.append(el("span", "", s.name), el("span", "", `${s.minutes} dk · ${s.price} ${SALON.currency}`));
  $("services").append(item);
}
for (const person of SALON.staff) $("staff").append(new Option(person, person));
// Start on the first open day that still has free times (late in the evening, that is tomorrow or later).
let first = nextOpen(today());
if (!(run.find_slots({ service: SALON.services[0].name, day: first }).slots || []).length) first = nextOpen(addDays(first, 1));
$("when").value = first;
$("when").min = today();
$("when").max = addDays(today(), SALON.daysAhead);
if (location.hash === "#agent") selectTab("agent");
showDay(first);
