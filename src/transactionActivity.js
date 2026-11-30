// Statement amounts are unsigned integer paise. Direction determines money in or out.
export function flowTotals(rows) {
  const result = { credit: 0, debit: 0, creditCount: 0, debitCount: 0 };
  for (const row of rows) {
    if (row.direction !== "credit" && row.direction !== "debit") continue;
    result[row.direction] += Math.abs(row.amountPaise || 0);
    result[row.direction + "Count"]++;
  }
  return result;
}

export const recordMonth = (row) => /^\d{4}-(0[1-9]|1[0-2])(?:-|$)/.test(row.date || "")
  ? row.date.slice(0, 7) : "";

// Same counterparty, amount and direction in two distinct months, as in server.finance.repeated.
// A case can contain several different repeating amounts for the same recipient.
export function recurringPayments(rows) {
  const groups = new Map();
  for (const row of rows) {
    const month = recordMonth(row);
    const name = row.name?.trim();
    if (!month || !name || row.direction !== "debit" || !row.amountPaise) continue;
    const key = JSON.stringify([name.toLowerCase(), row.amountPaise]);
    if (!groups.has(key)) groups.set(key, { key, name, amount: Math.abs(row.amountPaise), months: new Set(), ids: new Set() });
    const group = groups.get(key);
    group.months.add(month);
    group.ids.add(row.id);
  }
  return [...groups.values()].filter(group => group.months.size >= 2);
}

// Sort before paging so the export and every page follow the same ordering.
export function orderActivity(rows, { key, order }) {
  const sign = order === "asc" ? 1 : -1;
  const signedAmount = t => (t.direction === "credit" ? 1 : -1) * Math.abs(t.amountPaise || 0);
  return [...rows].sort((a, b) => {
    if (key === "amount") return sign * (signedAmount(a) - signedAmount(b));
    if (!a.date || !b.date) return Number(Boolean(b.date)) - Number(Boolean(a.date));
    return sign * a.date.localeCompare(b.date);
  });
}

export function activityCsv(rows, purposeOf, mask) {
  function cell(value) {
    let s = String(value ?? "");
    // Uploaded descriptions and references must stay literal when opened in a spreadsheet.
    if (/^[\s\uFEFF]*[=+@-]|^[\t\r\n]/.test(s)) s = "'" + s;
    return '"' + s.replace(/"/g, '""') + '"';
  }
  const grid = [["Date", "Counterparty", "Recorded purpose", "Direction", "Amount (INR)", "Reference"]];
  for (const t of rows) {
    grid.push([t.date, mask(t.name), mask(purposeOf(t)), t.direction,
      (Math.abs(t.amountPaise || 0) / 100).toFixed(2), mask(t.reference)]);
  }
  return "\uFEFF" + grid.map(line => line.map(cell).join(",")).join("\r\n");
}
