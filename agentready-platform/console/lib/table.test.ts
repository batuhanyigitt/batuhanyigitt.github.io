import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { amount, dayReader, decode, guess, parseCsv, read, readXlsx, TEMPLATE, toTable } from "./table.ts";

const mapped = (header: string[]) => Object.fromEntries(Object.entries(guess(header)).map(([field, column]) => [field, header[column]]));

test("amounts in every spelling", () => {
  for (const [text, value] of [["1 234,56 zł", 1234.56], ["1,234.56", 1234.56], ["1.234,56 €", 1234.56], ["12,5", 12.5], ["1,234", 1234], ["1.234.567", 1234567], ["0,125", 0.125],
    ["PLN 49.00", 49], ["-12.50", -12.5], ["(12.50)", -12.5], ["", null], ["n/a", null], ["7", 7]] as const) assert.equal(amount(text), value, text);
});

test("days in every spelling", () => {
  const day = dayReader(["25.12.2026"]);
  for (const text of ["2026-12-25", "2026-12-25 13:02:11", "2026-12-25T13:02:11Z", "25.12.2026", "25/12/2026 9:00", "25-12-2026", "46381", "46381.75", "Dec 25, 2026"]) assert.equal(day(text), "2026-12-25", text);
  for (const text of ["", "31.02.2026", "yesterday", "12"]) assert.equal(day(text), null, text);
  assert.equal(day("03/04/2026"), "2026-04-03");
  assert.equal(dayReader(["03/04/2026", "12/25/2026"])("03/04/2026"), "2026-03-04"); // the column is American
});

test("CSV with quotes, other separators and an old encoding", () => {
  assert.deepEqual(parseCsv('a;b\r\n"x;1";"say ""hi"""\n"two\nlines";3'), [["a", "b"], ["x;1", 'say "hi"'], ["two\nlines", "3"]]);
  assert.deepEqual(parseCsv('\uFEFFDate,"A;B;C;D"\n1,2'), [["Date", "A;B;C;D"], ["1", "2"]]);
  assert.equal(decode(new Uint8Array([0x9c, 0x77, 0x69, 0x65, 0x63, 0x61])), "świeca");
});

test("the export of WooCommerce Analytics needs no choice", () => {
  const header = ["Date", "Order #", "N. Revenue (formatted)", "N. Revenue", "Status", "Customer", "Customer type", "Product(s)", "Items sold", "Coupon(s)", "Attribution"];
  assert.deepEqual(mapped(header), { day: "Date", order: "Order #", sales: "N. Revenue", status: "Status", buyer: "Customer", product: "Product(s)", qty: "Items sold" });
});

test("the template reads itself", () => {
  const table = toTable(parseCsv(TEMPLATE));
  assert.ok(table);
  const mapping = guess(table.header);
  assert.equal(Object.keys(mapping).length, 12);
  const { rows, unreadable, noCost } = read(table, mapping, { vat: 23, onePiece: true });
  assert.deepEqual([rows.length, unreadable.length, noCost], [3, 0, 0]);
  assert.deepEqual(rows[0], { order: "1001", day: "2026-12-01", product: "Ceramic mug", qty: 2, sales: 7967, goods: 3200, shipping: 1219, carrier: 1350, packaging: 150, payment: 170, stock: 40 });
  assert.equal(rows[1].shipping, undefined);
});

test("an Excel file with a title, real dates and no e-mail in the result", async () => {
  const table = toTable(await readXlsx(new Uint8Array(await readFile(new URL("./testdata/orders.xlsx", import.meta.url)))));
  assert.ok(table);
  assert.deepEqual(mapped(table.header), { day: "Data zamówienia", order: "Nr zamówienia", product: "Produkt", qty: "Ilość", sales: "Wartość brutto (zł)", goods: "Cena zakupu", buyer: "Klient", status: "Status" });
  const result = read(table, guess(table.header), { vat: 0, onePiece: true });
  assert.deepEqual([result.rows.length, result.cancelled, result.noCost], [2, 1, 1]);
  assert.deepEqual(result.rows[0], { order: "1001", day: "2026-12-01", product: "Świeca & wosk", qty: 2, sales: 9800, goods: 3300, buyer: 1 });
  assert.equal(result.rows[1].buyer, 1); // the same person, written another way
  assert.ok(!JSON.stringify(result).includes("example.com"));
});

test("rows that cannot be read are named, not guessed", () => {
  const table = toTable(parseCsv("Date,Total\n2026-12-01,10\nsoon,20\n2026-12-03,free\n2026-12-04,-5"));
  assert.ok(table);
  const result = read(table, guess(table.header), { vat: 0, onePiece: true });
  assert.deepEqual(result.unreadable, [3, 4]);
  assert.deepEqual(result.rows[1], { order: "row 5", day: "2026-12-04", product: "", qty: 1, sales: 0, refund: 500 });
  assert.equal(toTable([["only"], ["one"]]), null);
});
