import assert from "node:assert/strict";
import { test } from "node:test";
import { activityCsv, flowTotals, orderActivity, recurringPayments } from "../src/transactionActivity.js";

const debit = (id, name, date, amountPaise) => ({id, name, date, amountPaise, direction: "debit"});

test("a recurring outgoing amount needs separate months, including across a year boundary", () => {
  const records = [
    debit("1", "Jeweller", "2025-12-01", 200000),
    debit("2", "Jeweller", "2025-12-18", 200000),
    debit("3", "JEWELLER", "2026-01-01", 200000),
    debit("4", "Jeweller", "2026-02-01", 400000),
    debit("5", "Jeweller", "", 200000),
    {...debit("6", "Jeweller", "2026-02-01", 200000), direction: "credit"},
  ];
  assert.equal(recurringPayments(records.slice(0, 2)).length, 0);
  const [group] = recurringPayments(records);
  assert.deepEqual([...group.ids], ["1", "2", "3"]);
  assert.equal(group.months.size, 2);
  assert.equal(group.amount, 200000);
  assert.deepEqual(flowTotals(records), { credit: 200000, debit: 1200000, creditCount: 1, debitCount: 5 });
});

test("CSV preserves paise, quotes and literal spreadsheet cells after masking", () => {
  const entry = { ...debit("1", '  =TEST("x")', "2026-06-05", 25409), reference: "private-reference" };
  const csv = activityCsv([entry], () => "Unknown, review", s => s === "private-reference" ? "[masked]" : s);
  assert.match(csv, /"'  =TEST\(""x""\)"/);
  assert.ok(csv.endsWith('"Unknown, review","debit","254.09","[masked]"'));
  assert.equal(activityCsv([], () => "", s => s).trim().split("\r\n").length, 1);
});

test("CSV follows the same signed amount order as the activity table", () => {
  const entries = [debit("1", "Shop", "2026-01-01", 20000), debit("2", "Bus", "", 100),
    { ...debit("3", "Employer", "2025-12-01", 30000), direction: "credit" }];
  const ordered = orderActivity(entries, {key: "amount", order: "desc"});
  assert.deepEqual(ordered.map(t => t.id), ["3", "2", "1"]);
  assert.deepEqual(orderActivity(entries, {key: "date", order: "asc"}).map(t => t.id), ["3", "1", "2"]);
  assert.deepEqual(activityCsv(ordered, () => "Transfer", s => s).split("\r\n").slice(1).map(row => row.split(",")[1]), ['"Employer"','"Bus"','"Shop"']);
  assert.equal(entries[0].id, "1");
});
