"use strict";

const $ = (id) => document.getElementById(id);
let salon = null;
let session = null;
let fresh = null; // id of the newest booking, to mark it in the calendar

function say(text, kind) {
  const last = $("log").lastElementChild;
  if (kind === "user" && last && last.className === kind && last.textContent === text) return;
  const item = document.createElement("li");
  item.className = kind;
  item.textContent = text;
  $("log").append(item);
  $("log").scrollTop = $("log").scrollHeight;
}

function status(text) { $("status").textContent = text; }

// Every tool answer goes back to the agent as text. A refusal is an answer too, so it can react.
async function callTool(name, body, note) {
  say(note, "tool");
  try {
    const reply = await fetch(`/api/tools/${name}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await reply.json();
    if (reply.status === 422) return { ok: false, message: "Eksik ya da yanlış bilgi gönderildi." };
    return data;
  } catch {
    return { ok: false, message: "Takvime ulaşılamadı, işlem yapılmadı." };
  }
}

const clientTools = {
  async find_slots(input) {
    const day = input.day;
    const data = await callTool("find_slots", input, "Takvime bakıyor");
    if (data.ok) showDay(day);
    return JSON.stringify(data);
  },
  async book_appointment(input) {
    const data = await callTool("book", input, "Randevuyu kaydediyor");
    if (data.ok) {
      fresh = data.booking.id;
      showDay(data.booking.start.slice(0, 10));
    }
    return JSON.stringify(data);
  },
  async find_appointments(input) {
    return JSON.stringify(await callTool("find_bookings", input, "Randevularını arıyor"));
  },
  async cancel_appointment(input) {
    const body = { ...input, booking_id: Number(input.booking_id) };
    const data = await callTool("cancel", body, "Randevuyu iptal ediyor");
    if (data.ok) showDay(data.booking.start.slice(0, 10));
    return JSON.stringify(data);
  },
};

async function showDay(day) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return;
  $("day").value = day;
  const reply = await fetch(`/api/day/${day}`);
  if (!reply.ok) return;
  const { bookings } = await reply.json();
  $("grid").replaceChildren(...salon.staff.map((person) => {
    const column = document.createElement("div");
    const title = document.createElement("h3");
    title.textContent = person;
    column.append(title);
    const mine = bookings.filter((booking) => booking.staff === person);
    for (const booking of mine) {
      const card = document.createElement("div");
      card.className = booking.id === fresh ? "visit new" : "visit";
      const hours = document.createElement("b");
      hours.textContent = `${booking.time}–${booking.end.slice(11)}`;
      card.append(hours, document.createElement("br"), `${booking.name}, ${booking.service}`);
      column.append(card);
    }
    if (!mine.length) {
      const empty = document.createElement("p");
      empty.className = "empty";
      empty.textContent = "Randevu yok";
      column.append(empty);
    }
    return column;
  }));
}

function shiftDay(days) {
  const day = new Date(`${$("day").value || salon.today}T12:00:00Z`);
  day.setUTCDate(day.getUTCDate() + days);
  showDay(day.toISOString().slice(0, 10));
}

function idle(text) {
  session = null;
  $("voice").textContent = "Konuşmaya başla";
  $("voice").classList.remove("live");
  $("voice").disabled = $("text").disabled = false;
  $("write").hidden = true;
  status(text);
}

async function start(textOnly) {
  $("voice").disabled = $("text").disabled = true;
  $("log").replaceChildren();
  status("Bağlanıyor…");
  let failed = "";
  try {
    if (!textOnly) {
      const microphone = await navigator.mediaDevices.getUserMedia({ audio: true });
      microphone.getTracks().forEach((track) => track.stop());
    }
    session = await ElevenLabsClient.Conversation.startSession({
      agentId: salon.agent_id,
      textOnly,
      clientTools,
      onMessage: ({ message, source }) => say(message, source === "user" ? "user" : "agent"),
      onModeChange: ({ mode }) => status(mode === "speaking" ? "Asistan konuşuyor" : "Seni dinliyor"),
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
      : `Bağlanamadım: ${error && error.message ? error.message : error}`);
  }
}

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
$("prev").addEventListener("click", () => shiftDay(-1));
$("next").addEventListener("click", () => shiftDay(1));
$("day").addEventListener("change", () => showDay($("day").value));

(async () => {
  salon = await (await fetch("/api/salon")).json();
  $("salon").textContent = salon.name;
  $("services").replaceChildren(...salon.services.map((service) => {
    const item = document.createElement("li");
    const name = document.createElement("span");
    const detail = document.createElement("span");
    name.textContent = service.name;
    detail.textContent = `${service.minutes} dk · ${service.price} ${salon.currency}`;
    item.append(name, detail);
    return item;
  }));
  await showDay(salon.today);
  if (!salon.agent_id) {
    $("voice").disabled = $("text").disabled = true;
    status("Asistan kimliği .env dosyasında yok.");
  }
})();
