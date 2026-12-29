/* The booking rules of voice-booking-agent/src/bookingagent/engine.py, for the browser.
   The voice model may ask, but only this code decides. Tested against the Python engine: voice/parity.test.mjs.

   All times are the salon's wall-clock time (Europe/Warsaw), written as 2027-01-05T14:00. The salon is closed on
   Sundays, when the clocks change, so wall-clock arithmetic and Python's aware datetimes agree. */
(function (root) {
  "use strict";

  const DAYS = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"];

  const SALON = {
    name: "Örnek Kuaför",
    zone: "Europe/Warsaw",
    currency: "PLN",
    services: [
      { name: "saç kesimi", minutes: 45, price: 120 },
      { name: "sakal tıraşı", minutes: 30, price: 60 },
      { name: "saç boyama", minutes: 120, price: 320 },
      { name: "fön", minutes: 30, price: 80 },
    ],
    staff: ["Ayla", "Can"],
    hours: { 1: ["10:00", "19:00"], 2: ["10:00", "19:00"], 3: ["10:00", "19:00"], 4: ["10:00", "19:00"], 5: ["09:00", "16:00"] }, // Monday is 0
    closed: ["2027-01-01", "2027-01-06"],
    stepMinutes: 15,
    daysAhead: 60,
  };

  class BookingError extends Error {}

  const pad = (n) => String(n).padStart(2, "0");
  // Minutes since 1970 for a wall-clock time; only differences and order matter.
  const minutes = (day, clock = "00:00") => Date.UTC(+day.slice(0, 4), +day.slice(5, 7) - 1, +day.slice(8, 10), +clock.slice(0, 2), +clock.slice(3, 5)) / 60000;
  const wall = (m) => { const d = new Date(m * 60000); return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}T${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`; };
  const weekday = (day) => (new Date(minutes(day) * 60000).getUTCDay() + 6) % 7; // Monday is 0
  const dayName = (start) => `${DAYS[weekday(start.slice(0, 10))]} ${start.slice(8, 10)}.${start.slice(5, 7)}.${start.slice(0, 4)}`;
  const fold = (text) => text.trim().toLocaleLowerCase("tr");

  /** The salon's wall-clock time now, as 2027-01-05T14:00. */
  function salonNow(zone = SALON.zone, date = new Date()) {
    const parts = Object.fromEntries(new Intl.DateTimeFormat("en-GB", { timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(date).map((p) => [p.type, p.value]));
    return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
  }

  function cleanPhone(phone) {
    const digits = String(phone ?? "").replace(/\D/g, "");
    if (digits.length < 9 || digits.length > 15) throw new BookingError("Telefon numarası eksik görünüyor, en az 9 rakam olmalı.");
    return digits.slice(-9); // the same number with and without a country code must match
  }

  /** Bookings live in `store`: { load(): object[], save(rows) }. The default keeps them in memory. */
  class Engine {
    constructor({ salon = SALON, store = memoryStore(), now = () => salonNow() } = {}) {
      this.salon = salon; this.store = store; this.now = now;
    }

    _rows() { return this.store.load(); }

    _service(name) {
      const wanted = fold(String(name ?? ""));
      const found = this.salon.services.find((s) => fold(s.name) === wanted);
      if (!found) throw new BookingError(`Bu hizmet yok. Hizmetler: ${this.salon.services.map((s) => s.name).join(", ")}.`);
      return found;
    }

    _staff(name) {
      if (!name || !String(name).trim()) return this.salon.staff;
      const found = this.salon.staff.find((p) => fold(p) === fold(String(name)));
      if (!found) throw new BookingError(`Bu isimde çalışan yok. Çalışanlar: ${this.salon.staff.join(", ")}.`);
      return [found];
    }

    _day(text) {
      if (typeof text !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(text) || wall(minutes(text)).slice(0, 10) !== text) throw new BookingError("Tarihi anlayamadım.");
      const today = this.now().slice(0, 10);
      if (text < today) throw new BookingError("Bu tarih geçmişte kaldı.");
      if (minutes(text) > minutes(today) + this.salon.daysAhead * 1440) throw new BookingError(`En fazla ${this.salon.daysAhead} gün sonrasına randevu verilir.`);
      return text;
    }

    _opening(day) {
      const hours = this.salon.hours[weekday(day)];
      if (!hours || this.salon.closed.includes(day)) throw new BookingError(`${DAYS[weekday(day)]} ${day.slice(8, 10)}.${day.slice(5, 7)}.${day.slice(0, 4)} günü salon kapalı.`);
      return [minutes(day, hours[0]), minutes(day, hours[1])];
    }

    _busy(rows, staff, start, end) {
      return rows.some((r) => !r.cancelled && r.staff === staff && minutes(r.start.slice(0, 10), r.start.slice(11)) < end && minutes(r.end.slice(0, 10), r.end.slice(11)) > start);
    }

    findSlots(service, day, staff = null, after = null, limit = 6) {
      const wanted = this._service(service), people = this._staff(staff), when = this._day(day);
      const [opens, closes] = this._opening(when);
      const length = wanted.minutes;
      const now = this.now();
      let earliest = Math.max(opens, minutes(now.slice(0, 10), now.slice(11)));
      if (after) {
        const m = /^(\d{2})(?::(\d{2})(?::(\d{2}))?)?$/.exec(String(after));
        if (!m || +m[1] > 23 || +(m[2] ?? 0) > 59) throw new BookingError("Saati anlayamadım.");
        earliest = Math.max(earliest, minutes(when, `${m[1]}:${m[2] ?? "00"}`) + (m[3] ? +m[3] / 60 : 0));
      }
      const rows = this._rows(), slots = [];
      for (let start = opens; start + length <= closes && slots.length < limit; start += this.salon.stepMinutes) {
        if (start < earliest) continue;
        for (const person of people) {
          if (!this._busy(rows, person, start, start + length)) {
            const s = wall(start); slots.push({ staff: person, start: s, day: dayName(s), time: s.slice(11) }); break;
          }
        }
      }
      return slots;
    }

    book(service, staff, start, name, phone) {
      const wanted = this._service(service); this._staff(staff); const number = cleanPhone(phone);
      const person = this._staff(staff)[0];
      if (!String(staff ?? "").trim()) throw new BookingError("Çalışan seçilmedi.");
      if (!String(name ?? "").trim()) throw new BookingError("İsim gerekli.");
      const m = /^(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?)?$/.exec(String(start ?? ""));
      if (!m || wall(minutes(m[1])).slice(0, 10) !== m[1] || +(m[2] ?? 0) > 23 || +(m[3] ?? 0) > 59) throw new BookingError("Saati anlayamadım.");
      const [opens, closes] = this._opening(this._day(m[1]));
      const begin = minutes(m[1], `${m[2] ?? "00"}:${m[3] ?? "00"}`) + (m[4] ? +m[4] / 60 : 0), end = begin + wanted.minutes;
      const onStep = (begin - opens) % this.salon.stepMinutes === 0;
      if (begin < opens || end > closes || !onStep) throw new BookingError("Bu saatte randevu verilmiyor, boş saatlere tekrar bak.");
      const now = this.now();
      if (begin <= minutes(now.slice(0, 10), now.slice(11))) throw new BookingError("Bu saat geçti.");
      const rows = this._rows(), at = wall(begin);
      let same = rows.find((r) => !r.cancelled && r.staff === person && r.start === at && r.phone === number && r.service === wanted.name);
      if (!same) {
        if (this._busy(rows, person, begin, end)) throw new BookingError("Bu saat az önce doldu, başka bir saat seçelim.");
        same = { id: rows.reduce((top, r) => Math.max(top, r.id), 0) + 1, service: wanted.name, staff: person, start: at, end: wall(end),
          name: String(name).trim().slice(0, 80), phone: number, cancelled: false };
        rows.push(same); this.store.save(rows);
      }
      return this._booking(same);
    }

    findBookings(phone) {
      const number = cleanPhone(phone), now = this.now();
      return this._rows().filter((r) => !r.cancelled && r.phone === number && r.start > now).sort((a, b) => a.start.localeCompare(b.start)).map((r) => this._booking(r));
    }

    cancel(bookingId, phone) {
      const number = cleanPhone(phone), now = this.now(), rows = this._rows();
      const row = rows.find((r) => r.id === Number(bookingId) && r.phone === number && !r.cancelled && r.start > now);
      if (!row) throw new BookingError("Bu numaraya ait böyle bir randevu bulamadım.");
      row.cancelled = true; this.store.save(rows);
      return this._booking(row);
    }

    dayView(day) {
      if (typeof day !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(day)) throw new BookingError("Tarihi anlayamadım.");
      return this._rows().filter((r) => !r.cancelled && r.start.slice(0, 10) === day)
        .sort((a, b) => a.start.localeCompare(b.start) || a.staff.localeCompare(b.staff)).map((r) => this._booking(r));
    }

    _booking(r) { return { id: r.id, service: r.service, staff: r.staff, start: r.start, end: r.end, day: dayName(r.start), time: r.start.slice(11), name: r.name }; }
  }

  function memoryStore(rows = []) { return { load: () => rows, save: (next) => { rows = next; } }; }

  function browserStore(key = "voice-booking-demo") {
    let rows = [];
    try { rows = JSON.parse(localStorage.getItem(key) || "[]"); } catch { rows = []; }
    return { load: () => rows, save: (next) => { rows = next; try { localStorage.setItem(key, JSON.stringify(rows)); } catch { /* private mode: keep in memory */ } } };
  }

  /** The same answers as the routes in app.py: { ok, ... } or { ok: false, message }. */
  function tools(engine) {
    const guard = (fn) => (input = {}) => { try { return fn(input); } catch (error) {
      if (error instanceof BookingError) return { ok: false, message: error.message }; throw error; } };
    return {
      find_slots: guard(({ service, day, staff, after }) => { const slots = engine.findSlots(service, day, staff || null, after || null);
        return { ok: true, slots, message: slots.length ? "" : "Bu gün için uygun boş saat yok, başka bir gün dene." }; }),
      book_appointment: guard(({ service, staff, start, name, phone }) => ({ ok: true, booking: engine.book(service, staff, start, name, phone) })),
      find_appointments: guard(({ phone }) => ({ ok: true, bookings: engine.findBookings(phone) })),
      cancel_appointment: guard(({ booking_id, phone }) => ({ ok: true, booking: engine.cancel(Number(booking_id), phone) })),
    };
  }

  const api = { SALON, Engine, BookingError, tools, memoryStore, browserStore, salonNow, cleanPhone };
  if (typeof module === "object" && module.exports) module.exports = api; else root.Booking = api;
})(typeof window !== "undefined" ? window : globalThis);
