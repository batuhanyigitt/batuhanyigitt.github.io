// The browser engine must answer exactly like the Python engine. Run: node --test voice/
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import { test } from "node:test";
import assert from "node:assert/strict";

const { Engine, BookingError, memoryStore } = createRequire(import.meta.url)("./engine.js");
const NOW = "2027-01-04T09:00"; // a Monday, when the salon is closed
const STEPS = [
  ["find_slots", ["saç kesimi", "2027-01-05"]],
  ["find_slots", ["saç kesimi", "2027-01-04"]],
  ["find_slots", ["fön", "2027-01-06"]],
  ["find_slots", ["masaj", "2027-01-05"]],
  ["find_slots", ["fön", "2027-01-02"]],
  ["find_slots", ["fön", "2027-03-10"]],
  ["find_slots", ["fön", "2027-1-5"]],
  ["book", ["saç kesimi", "Ayla", "2027-01-05T10:00", "Ali", "+48 600 100 200"]],
  ["book", ["saç kesimi", "ayla", "2027-01-05T10:00", "Ali", "600100200"]],
  ["book", ["fön", "Ayla", "2027-01-05T10:30", "Veli", "600100201"]],
  ["find_slots", ["fön", "2027-01-05", "Ayla"]],
  ["find_slots", ["fön", "2027-01-05", null, "13:00"]],
  ["find_slots", ["fön", "2027-01-05", null, "abc"]],
  ["find_slots", ["fön", "2027-01-05", "Mehmet"]],
  ["book", ["saç boyama", "Can", "2027-01-05T18:00", "Deniz", "600100202"]],
  ["book", ["fön", "Can", "2027-01-05T10:10", "Deniz", "600100202"]],
  ["book", ["fön", "Can", "2027-01-05T10:00", " ", "600100202"]],
  ["book", ["fön", "", "2027-01-05T10:00", "Deniz", "600100202"]],
  ["book", ["fön", "Can", "2027-01-05T10:00", "Deniz", "123"]],
  ["book", ["fön", "Can", "2027-01-05T10:00", "Deniz", "600100202"]],
  ["find_bookings", ["600100200"]],
  ["cancel", [1, "999999999"]],
  ["cancel", [1, "600100200"]],
  ["find_bookings", ["600100200"]],
  ["book", ["sakal tıraşı", "Can", "2027-01-09T09:00", "Ayşe", "500600700"]],
  ["day_view", ["2027-01-05"]],
  ["day_view", ["2027-01-09"]],
  ["find_slots", ["saç kesimi", "2027-01-09", "Can"]],
  ["find_slots", ["saç boyama", "2027-01-09"]],
];

function javascript() {
  const engine = new Engine({ store: memoryStore(), now: () => NOW });
  const calls = { find_slots: (...a) => engine.findSlots(...a), book: (...a) => engine.book(...a), find_bookings: (...a) => engine.findBookings(...a),
    cancel: (...a) => engine.cancel(...a), day_view: (...a) => engine.dayView(...a) };
  return STEPS.map(([name, args]) => {
    try { return { ok: calls[name](...args) }; } catch (error) { if (error instanceof BookingError) return { error: error.message }; throw error; }
  });
}

test("the browser engine gives the Python engine's answers, step by step", () => {
  const python = JSON.parse(execFileSync(process.env.PYTHON || "python3", [new URL("./parity_runner.py", import.meta.url).pathname],
    { input: JSON.stringify({ now: NOW, steps: STEPS }), encoding: "utf-8" }));
  const ours = javascript();
  assert.equal(ours.length, STEPS.length);
  STEPS.forEach((step, i) => assert.deepEqual(ours[i], python[i], `step ${i + 1}: ${JSON.stringify(step)}`));
});

test("refusals are real refusals, not empty answers", () => {
  const answers = javascript();
  assert.ok(answers.filter((a) => a.error).length >= 14);
  assert.equal(answers[8].ok.id, answers[7].ok.id, "asking twice gives one booking");
});
