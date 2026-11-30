import React, { useEffect, useMemo, useState } from "react";
import { TextInput, View } from "react-native";
import { TourControl } from "./CaseTour";
import {
  Button,
  C,
  DocumentMatchBadge,
  Hit,
  Icon,
  T,
  Tile,
  box,
  row,
  wrap,
} from "./Design";

export const purposes = {
  salary: "Salary",
  internal: "Own-account transfer",
  gold: "Gold scheme",
  repair: "Repair",
  debt: "Debt",
  insurance: "Insurance",
  stocks: "Investments",
  dividend: "Dividend",
  tax: "Tax",
  transfer: "Transfer",
  unknown: "Uncategorised",
};
export const currency = (n) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: Number(n) % 100 ? 2 : 0,
    minimumFractionDigits: 0,
  }).format((Number(n) || 0) / 100);
export const day = (v, year = false) => {
  if (!v) return "";
  const d = new Date(/^\d{4}-\d{2}-\d{2}$/.test(v) ? v + "T12:00:00" : v);
  return Number.isNaN(d.getTime())
    ? ""
    : d.toLocaleDateString("en-IN", {
        day: "numeric",
        month: "short",
        ...(year ? { year: "numeric" } : {}),
      });
};
export const field = {
  borderWidth: 1,
  borderColor: "#8092aa",
  backgroundColor: C.white,
  borderRadius: 9,
  paddingHorizontal: 13,
  paddingVertical: 10,
  color: C.ink,
  fontSize: 15,
  minHeight: 43,
};
export const categories = [
  "salary",
  "internal",
  "gold",
  "repair",
  "debt",
  "insurance",
  "stocks",
  "tax",
  "transfer",
  "unknown",
];
export const isSpending = (t) => t.direction === "debit" && t.category !== "internal";
export const monthLabel = (key) => /^\d{4}-\d{2}$/.test(key)
  ? new Date(key + "-15T12:00:00").toLocaleDateString("en-IN", { month: "short", year: "numeric" })
  : "Unknown date";
export function purpose(t) {
  const name = purposes[t.category] || t.category || "Uncategorised";
  if (t.status === "conflict") return "Conflicting records";
  if (t.status === "family") return name + " · Family note";
  if (t.status === "possible") {
    const labels = (t.badges || []).map((b) =>
      typeof b === "string" ? b : b.label,
    );
    return (
      labels.find((l) => /might|possible|unknown|unclear/i.test(l || "")) ||
      (t.category === "unknown"
        ? "Purpose unknown"
        : "Possible " + name.toLowerCase())
    );
  }
  return name;
}
export const chartColors = [
  "#5146c9", "#00789d", "#8951b9", "#284778", "#356bb4", "#507f90",
];

function tint(t) {
  if (t.category === "gold" || t.category === "repair") return [C.lavender, C.accent, "gold"];
  if (t.direction === "credit") return ["#e8f6fa", "#126781", "wallet"];
  if (t.category === "stocks") return ["#eaf1fb", "#36598d", "bank"];
  return [C.pale, C.muted, "arrows"];
}
export function Empty({ icon = "folder", title, body, children }) {
  return (
    <View style={{ alignItems: "flex-start", gap: 8, padding: 17, backgroundColor: "#f8f8fc", borderRadius: 12 }}>
      <Tile icon={icon} size={34} />
      <T size={17} weight="600">
        {title}
      </T>
      {body && <T color={C.muted} style={{ maxWidth: 530 }}>{body}</T>}
      {children}
    </View>
  );
}
export function Panel({ title, icon, action, children, style }) {
  return (
    <View style={[box, { padding: 20, gap: 12 }, style]}>
      <View style={{ ...row, justifyContent: "space-between", gap: 10 }}>
        <View style={{ ...row, gap: 8, flexShrink: 1 }}>
          {icon && <Icon name={icon} />}
          <T
            accessibilityRole="header"
            size={19}
            weight="600"
            style={{ letterSpacing: -0.4, flexShrink: 1 }}
          >
            {title}
          </T>
        </View>
        {action}
      </View>
      {children}
    </View>
  );
}
export function Tag({ label, tone = "accent", onPress }) {
  const inks = {
    accent: [C.lavender, C.accent],
    warning: ["#fff3dc", "#865213"],
    neutral: [C.pale, C.muted],
  };
  const [bg, fg] = inks[tone] || inks.accent;
  const style = {
    ...row,
    alignSelf: "flex-start",
    paddingHorizontal: 8,
    paddingVertical: 3,
    backgroundColor: bg,
    borderRadius: 5,
    gap: 4,
    flexShrink: 1,
  };
  const content = (
    <>
      <T size={11} color={fg} weight="600" style={{ flexShrink: 1 }}>
        {label}
      </T>
      {onPress && <Icon name="info" size={12} color={fg} />}
    </>
  );
  return onPress ? (
    <Hit label={"Why " + label + "?"} onPress={onPress} style={style}>
      {content}
    </Hit>
  ) : (
    <View style={style}>{content}</View>
  );
}
export function DocumentRow({ doc, onPress, last = false }) {
  const spreadsheet = /csv|xls|statement|bank/i.test(
    (doc.kind || "") + " " + doc.name,
  );
  const review = doc.status === "review";
  const kind = doc.kind ? doc.kind.charAt(0).toUpperCase() + doc.kind.slice(1).toLowerCase() : "";
  const status = { ready: "Ready", review: "Needs review", queued: "Queued", processing: "Processing" }[doc.status] || doc.status;
  return (
    <Hit
      label={"Inspect " + doc.name}
      onPress={onPress}
      style={{
        ...row,
        gap: 11,
        paddingVertical: 12,
        borderBottomWidth: last ? 0 : 1,
        borderBottomColor: C.line,
      }}
    >
      <Tile
        icon={spreadsheet ? "rows" : "file"}
        size={35}
        bg={spreadsheet ? "#eaf1fb" : C.lavender}
        color={spreadsheet ? "#36598d" : C.accent}
      />
      <View style={{ flex: 1, minWidth: 0, gap: 1 }}>
        <T weight="600" size={14} numberOfLines={2}>
          {doc.name}
        </T>
        <T size={12} color={review ? "#825219" : C.muted}>
          {[kind, status, doc.searchCoverage === "partial" && "Partly readable"].filter(Boolean).join(" · ")}
        </T>
      </View>
      <Icon name="right" size={14} color={C.faint} />
    </Hit>
  );
}
function hasDocumentMatch(transaction) {
  return transaction.status === "documented" && transaction.evidence?.some(
    item => item.documentId && item.documentId !== transaction.documentId && item.category === transaction.category,
  );
}
export function TransactionRow({
  item,
  onOpen,
  wide = false,
  onToggle,
  checked = false,
  last = false,
}) {
  const [bg, fg, icon] = tint(item);
  const matched = hasDocumentMatch(item);
  return (
    <View
      style={{
        ...row,
        gap: 9,
        borderBottomColor: C.line,
        borderBottomWidth: last ? 0 : 1,
      }}
    >
      {onToggle && (
        <Hit
          label={
            (checked ? "Deselect " : "Select ") +
            item.name +
            " " +
            day(item.date)
          }
          onPress={onToggle}
          selected={checked}
          style={{
            width: 32,
            minHeight: 44,
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          <View
            style={{
              width: 18,
              height: 18,
              borderWidth: 1,
              borderColor: checked ? C.accent : "#8092aa",
              backgroundColor: checked ? C.accent : C.white,
              borderRadius: 4,
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            {checked && <Icon name="check" size={13} color={C.white} />}
          </View>
        </Hit>
      )}
      <Hit
        label={
          "View " +
          item.name +
          ", " +
          currency(item.amountPaise) +
          ", " +
          day(item.date, true) + (matched ? ", matched to a supporting document" : "")
        }
        onPress={() => onOpen(item)}
        style={{ ...row, flex: 1, gap: 11, paddingVertical: 12, minWidth: 0 }}
      >
        <Tile icon={icon} size={35} bg={bg} color={fg} />
        <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
          <View style={{ ...row, gap: 4 }}>
            <T weight="600" size={14} numberOfLines={2} style={{ flexShrink: 1 }}>
              {item.name || "Unnamed transaction"}
            </T>
            {matched && <DocumentMatchBadge />}
          </View>
          <T size={12} color={C.muted}>
            {day(item.date, true)}
            {!wide ? " · " + purpose(item) : ""}
          </T>
        </View>
        {wide && (
          <View style={{ width: 98 }}>
            <Tag
              label={purpose(item)}
              tone={item.status === "conflict" ? "warning" : "accent"}
            />
          </View>
        )}
        <T
          size={14}
          weight="600"
          style={{ fontVariant: ["tabular-nums"] }}
          color={item.direction === "credit" ? C.accent : C.ink}
        >
          {item.direction === "credit" ? "+" : "−"}
          {currency(Math.abs(item.amountPaise))}
        </T>
      </Hit>
    </View>
  );
}
// The server's fixed IDs for the receipts a guest can add to the sample (server/fixtures.py).
const sampleReceiptIds = {
  july: "1ad2e449-94ff-5fde-bfd0-a32b59e5a3f8",
  mismatch: "bb914a1c-de07-5e06-b366-8050cd54375d",
};
export function FileManager({ state, onOpen, upload, demoReceipt, resetSample, busy, createFolder, moveDocuments, openArchive,
  routeFolder, onFolderChange }) {
  const [q, setQ] = useState("");
  const [folderId, setFolderId] = useState(routeFolder ?? null);
  const [newFolder, setNewFolder] = useState(false), [name, setName] = useState("");
  const [selecting, setSelecting] = useState(false), [selected, setSelected] = useState([]), [moving, setMoving] = useState(false);
  const [message, setMessage] = useState("");
  const allDocs = state.documents || [], folders = state.folders || [];
  const folder = folders.find(f => f.id === folderId);
  const currentFolder = folder?.id ?? null;
  const inFolder = allDocs.filter(d => (d.folderId ?? null) === currentFolder);
  const search = q.trim().toLowerCase();
  const docs = (!folder && search ? allDocs : inFolder).filter(d => d.name.toLowerCase().includes(search));
  function clearSelection() {
    setSelecting(false); setMoving(false); setSelected([]);
  }
  function resetFolderView(id) {
    setFolderId(id); setQ(""); setMessage(""); setNewFolder(false); setName(""); clearSelection();
  }
  useEffect(() => {
    if (routeFolder !== undefined && routeFolder !== folderId) resetFolderView(routeFolder);
  }, [routeFolder, folderId]);
  function openFolder(id) {
    resetFolderView(id);
    onFolderChange?.(id);
  }
  async function addFolder() {
    const trimmed = name.trim();
    if (!trimmed || busy) return;
    if (folders.some(f => f.name.toLowerCase() === trimmed.toLowerCase())) {
      setMessage("A folder with that name already exists."); return;
    }
    const result = await createFolder(trimmed);
    if (result) {
      const created = result.folders.find(f => !folders.some(previous => previous.id === f.id) && f.name.toLowerCase() === trimmed.toLowerCase())
        || result.folders.find(f => !folders.some(previous => previous.id === f.id));
      openFolder(created?.id ?? null);
      setMessage("Folder created.");
    }
  }
  async function moveFiles(destination) {
    if (busy || !selected.length) return;
    const result = await moveDocuments(selected, destination);
    if (result) {
      const count = selected.length;
      openFolder(destination);
      setMessage(`${count} ${count === 1 ? "file" : "files"} moved.`);
    }
  }
  const hasSampleReceipt = (which) =>
    allDocs.some((d) => d.id === sampleReceiptIds[which]);
  return (
    <View style={{ gap: 18 }}>
      {openArchive && <Hit label="Open four-year sample records" onPress={openArchive} disabled={busy}
        style={[box, row, { padding: 16, gap: 12, backgroundColor: "#faf9ff" }]}>
        <Tile icon="folder" size={40} />
        <View style={{ flex: 1, minWidth: 0 }}>
          <T weight="600">Four-year sample records</T>
          <T color={C.muted} size={13}>View bank statements, payslips and receipts in your private sample workspace.</T>
        </View>
        <Icon name="right" size={17} />
      </Hit>}
      <View style={[box, { padding: 22, gap: 14, backgroundColor: C.white }]}>
        <T size={24} display>
          {state.isFamilyArchive ? "Four years of family records" : "Bring a statement or receipt."}
        </T>
        <T color={C.muted}>
          {state.isFamilyArchive
            ? "Explore fictional statements, payslips and receipts from April 2022 through March 2026. Open a folder or search by filename."
            : "Choose a PDF, spreadsheet, Word file or photo. Each finding keeps its source."}
        </T>
        <View style={wrap}>
          <TourControl screen="Documents">
            <Button icon="upload" label="Choose a file" kind="primary" disabled={busy} onPress={() => upload(currentFolder)} />
          </TourControl>
          {state.isSampleCase && !hasSampleReceipt("july") && (
            <Button
              label="Add July demo receipt"
              icon="plus"
              disabled={busy}
              onPress={() => demoReceipt("july")}
            />
          )}
          {state.isSampleCase && !hasSampleReceipt("mismatch") && (
            <Button
              label="Add receipt with another reference"
              icon="plus"
              disabled={busy}
              onPress={() => demoReceipt("mismatch")}
            />
          )}
          {state.isDemo && state.isSampleCase &&
            Object.keys(sampleReceiptIds).some(hasSampleReceipt) && (
              <Button kind="quiet" label="Reset sample" disabled={busy} onPress={resetSample} />
            )}
        </View>
        {state.isDemo && (
          <T size={12} color={C.muted}>
            Use fictional files in this demo case.
          </T>
        )}
      </View>
      <Panel title={folder ? folder.name : "Document library"}
        action={!folder && <Button small icon="plus" label="New folder" disabled={busy} onPress={() => {setNewFolder(!newFolder); setName(""); setMessage("");}} />}>
        {!!folder && <Hit label="Back to document library" onPress={() => openFolder(null)} style={{ ...row, alignSelf: "flex-start", gap: 7, minHeight: 36 }}>
          <Icon name="folder" size={16} /><T size={13} weight="600" color={C.accent}>Document library</T>
        </Hit>}
        {newFolder && <View style={{ gap: 9, padding: 14, borderRadius: 12, backgroundColor: C.pale }}>
          <T size={13} weight="600">Folder name</T>
          <TextInput accessibilityLabel="Folder name" placeholder="e.g. Insurance receipts" placeholderTextColor={C.muted} maxLength={120}
            value={name} onChangeText={setName} onSubmitEditing={addFolder} style={field} />
          <View style={wrap}><Button label="Create folder" icon="folder" disabled={busy || !name.trim()} onPress={addFolder} kind="primary" />
            <Button label="Cancel" onPress={() => {setNewFolder(false);setName("");setMessage("");}} /></View>
        </View>}
        {!!message && <T accessibilityLiveRegion="polite" size={13} color={C.accent}>{message}</T>}
        {!folder && !search && folders.length > 0 && <View style={{ gap: 7 }}>
          <T size={13} weight="600" color={C.muted}>Folders</T>
          {folders.map(f => {
            const count = allDocs.filter(d => d.folderId === f.id).length;
            return <Hit key={f.id} label={"Open folder " + f.name} onPress={() => openFolder(f.id)}
              style={{ ...row, minHeight: 54, gap: 12, padding: 10, backgroundColor: C.pale, borderRadius: 12 }}>
              <Icon name="folder" size={23} />
              <T weight="600" style={{ flex: 1 }} numberOfLines={2}>{f.name}</T>
              <T size={12} color={C.muted}>{count} {count === 1 ? "file" : "files"}</T>
              <Icon name="right" size={15} color={C.faint} />
            </Hit>;
          })}
        </View>}
        {docs.length > 0 && <View style={{ ...row, justifyContent: "space-between", gap: 8 }}>
          <T size={14} weight="600">{selecting ? selected.length + " selected" : "Files · " + docs.length}</T>
          <Button small label={selecting ? "Done selecting" : "Select files"} onPress={() => selecting ? clearSelection() : setSelecting(true)} />
        </View>}
        <TextInput
          accessibilityLabel="Search documents"
          placeholder={folder ? "Search this folder" : "Search workspace files"}
          placeholderTextColor={C.muted}
          value={q}
          onChangeText={setQ}
          style={field}
        />
        {selecting && <View style={wrap}>
          <Button small label="Select all shown" disabled={!docs.length} onPress={() => setSelected(docs.slice(0,500).map(d => d.id))} />
          <Button small kind="primary" icon="folder" label="Move files" disabled={!selected.length || busy} onPress={() => setMoving(!moving)} />
        </View>}
        {moving && <View style={{ padding: 12, gap: 8, borderRadius: 10, backgroundColor: C.pale }}>
          <T size={14} weight="600">Move to</T>
          <View style={wrap}>
            {!!folder && <Button label="Workspace files" disabled={busy} onPress={() => moveFiles(null)} />}
            {folders.filter(f => f.id !== currentFolder).map(f => <Button key={f.id} label={f.name} icon="folder" disabled={busy} onPress={() => moveFiles(f.id)} />)}
            {!folder && !folders.length && <T size={13}>Create a folder using New folder above.</T>}
          </View>
        </View>}
        {docs.map((d,i) => <View key={d.id} style={{ ...row, gap: 9 }}>
          {selecting && <Hit label={(selected.includes(d.id) ? "Deselect " : "Select ") + d.name} selected={selected.includes(d.id)}
            disabled={busy || (!selected.includes(d.id) && selected.length >= 500)}
            onPress={() => setSelected(prev => prev.includes(d.id) ? prev.filter(id => id !== d.id) : [...prev,d.id])}
            style={{ justifyContent: "center", alignItems: "center", width: 32, minHeight: 44 }}>
            <View style={{ width: 21, height: 21, alignItems: "center", justifyContent: "center", borderRadius: 6,
              borderWidth: 1, borderColor: selected.includes(d.id) ? C.accent : C.faint, backgroundColor: selected.includes(d.id) ? C.accent : C.white }}>
              {selected.includes(d.id) && <Icon name="check" size={14} color={C.white} />}
            </View>
          </Hit>}
          <View style={{ flex: 1, minWidth: 0 }}><DocumentRow doc={d} onPress={() => onOpen(d)} last={i === docs.length-1} /></View>
        </View>)}
        {!docs.length && (search || folder || !folders.length) && (
          <Empty
            title={
              q ? "No matching documents" : folder ? "This folder is empty" : allDocs.length ? "No files at the top level" : "Your case has no documents yet"
            }
            body={
              q
                ? "Try another filename."
                : "Add a statement or receipt to begin."
            }
          />
        )}
      </Panel>
    </View>
  );
}
function totals(list) {
  return list.reduce(
    (a, t) => {
      const v = Math.abs(t.amountPaise || 0);
      if (t.direction === "credit") a.credits += v;
      else a.debits += v;
      return a;
    },
    { debits: 0, credits: 0 },
  );
}
export function Transactions({
  state,
  onOpen,
  selected,
  setSelected,
  recategorize,
  askSelected,
  busy,
}) {
  const [category, setCategory] = useState("all"),
    [q, setQ] = useState(""),
    [year, setYear] = useState("all"),
    [month, setMonth] = useState("all"),
    [matchedOnly, setMatchedOnly] = useState(false),
    [rowLimit, setRowLimit] = useState(30),
    [groupBy, setGroupBy] = useState("purpose"),
    [bar, setBar] = useState(null);
  const rows = state.transactions || [];
  const pool = useMemo(
    () =>
      rows.filter(
        (t) =>
          (category === "all" || t.category === category) &&
          (year === "all" || t.date?.slice(0, 4) === year) &&
          (month === "all" || t.date?.slice(0, 7) === month) &&
          (!matchedOnly || hasDocumentMatch(t)) &&
          [t.name, t.reference, t.date, purpose(t)]
            .join(" ")
            .toLowerCase()
            .includes(q.toLowerCase()),
      ),
    [rows, category, q, year, month, matchedOnly],
  );
  const categoryKeys = Array.from(
    new Set(rows.map((t) => t.category).filter(Boolean)),
  );
  const months = Array.from(
    new Set(rows.map((t) => t.date?.slice(0, 7)).filter(Boolean)),
  ).sort();
  const years = Array.from(new Set(months.map(m => m.slice(0, 4)))).reverse();
  const shownMonths = months.length <= 12 ? months : months.filter(m => m.startsWith(year + "-"));
  const setFilter = (setter, value) => {
    setter(value);
    setBar(null);
    setRowLimit(30);
  };
  const groupKey = (t) => groupBy === "month" ? t.date?.slice(0, 7) || "undated" : t.category || "unknown";
  const groupLabel = (k) => groupBy === "month" ? monthLabel(k) : purposes[k] || k;
  const display = pool.filter((t) => !bar || (isSpending(t) && groupKey(t) === bar));
  const selectedRows = rows.filter((t) => selected.includes(t.id));
  const highlighted = totals(selectedRows);
  const chart = Object.entries(
    pool
      .filter(isSpending)
      .reduce((g, t) => {
        const key = groupKey(t);
        g[key] = (g[key] || 0) + Math.abs(t.amountPaise);
        return g;
      }, {}),
  ).filter(([,value]) => value > 0).sort((a, b) => groupBy === "month" ? a[0].localeCompare(b[0]) : b[1] - a[1]);
  const largest = chart.reduce((max, [,value]) => Math.max(max, value), 0);
  const range = pool
    .map((t) => t.date)
    .filter(Boolean)
    .sort();
  return (
    <View style={{ gap: 16 }}>
      <Panel title="Filter transactions">
        <TourControl screen="Transactions">
          <TextInput
            accessibilityLabel="Search transactions"
            placeholder="Search a name, reference or date"
            placeholderTextColor={C.muted}
            value={q}
            onChangeText={(v) => setFilter(setQ, v)}
            style={field}
          />
        </TourControl>
        <T size={12} weight="600" color={C.muted}>
          Purpose
        </T>
        <View style={wrap}>
          {["all", ...categoryKeys].map((k) => (
            <Button
              small
              key={k}
              label={k === "all" ? "All purposes" : purposes[k] || k}
              selected={category === k}
              onPress={() => setFilter(setCategory, k)}
            />
          ))}
        </View>
        {rows.some(hasDocumentMatch) && <Button small label="Document matched" selected={matchedOnly}
          onPress={() => setFilter(setMatchedOnly, !matchedOnly)} />}
        {months.length > 12 && <>
          <T size={12} weight="600" color={C.muted}>Year</T>
          <View style={wrap}>
            {["all", ...years].map(y => <Button small key={y} label={y === "all" ? "All years" : y}
              selected={year === y} onPress={() => { setFilter(setYear, y); setMonth("all"); }} />)}
          </View>
        </>}
        {!!shownMonths.length && (
          <>
            <T size={12} weight="600" color={C.muted}>
              Period
            </T>
            <View style={wrap}>
              {["all", ...shownMonths].map((m) => (
                <Button
                  small
                  key={m}
                  label={
                    m === "all"
                      ? "All dates"
                      : new Date(m + "-15T12:00:00").toLocaleDateString(
                          "en-IN",
                          { month: "short", year: "numeric" },
                        )
                  }
                  selected={m === month}
                  onPress={() => setFilter(setMonth, m)}
                />
              ))}
            </View>
          </>
        )}
      </Panel>
      {!!chart.length && (
        <Panel title={groupBy === "month" ? "Debits by month" : "Debits by recorded purpose"}>
          <View style={wrap}>
            <Button small label="By purpose" selected={groupBy === "purpose"} onPress={() => setFilter(setGroupBy, "purpose")} />
            <Button small label="By month" selected={groupBy === "month"} onPress={() => setFilter(setGroupBy, "month")} />
          </View>
          <T color={C.muted} size={12}>
            {day(range[0], true)} – {day(range[range.length - 1], true)} · Tap a
            bar to see its payments.
          </T>
          {pool.some(t => t.category === "internal") && <T size={12} color={C.muted}>Transfers between your own accounts are excluded from this chart.</T>}
          {chart.map(([k, n], i) => (
            <Hit
              label={
                groupLabel(k) + ", " + currency(n) + ". View payments"
              }
              selected={bar === k}
              onPress={() => { setBar(bar === k ? null : k); setRowLimit(30); }}
              key={k}
              style={{ gap: 5, paddingVertical: 3 }}
            >
              <View style={{ ...row, justifyContent: "space-between" }}>
                <T size={13} weight="600">
                  {groupLabel(k)}
                </T>
                <T size={13}>{currency(n)}</T>
              </View>
              <View
                style={{
                  height: 9,
                  borderRadius: 5,
                  backgroundColor: C.pale,
                  overflow: "hidden",
                }}
              >
                <View
                  style={{
                    height: 9,
                    width: Math.max((n / largest) * 100, 1) + "%",
                    borderRadius: 5,
                    backgroundColor: chartColors[i % chartColors.length],
                  }}
                />
              </View>
            </Hit>
          ))}
        </Panel>
      )}
      <Panel
        title={
          bar ? groupLabel(bar) + " debit rows" : "Matching transactions"
        }
        action={
          bar ? (
            <Button
              label="Clear chart filter"
              small
              kind="quiet"
              onPress={() => setBar(null)}
            />
          ) : null
        }
      >
        {display.slice(0, rowLimit)
          .map((t) => (
            <TransactionRow
              key={t.id}
              item={t}
              onOpen={onOpen}
              onToggle={() =>
                setSelected(
                  selected.includes(t.id)
                    ? selected.filter((x) => x !== t.id)
                    : [...selected, t.id],
                )
              }
              checked={selected.includes(t.id)}
            />
          ))}
        {display.length > rowLimit && <Button small label={`Show ${Math.min(display.length - rowLimit, 30)} more transactions`}
          onPress={() => setRowLimit(limit => limit + 30)} />}
        {!display.length && (
          <Empty
            icon="search"
            title="No matching transactions"
            body="Adjust the filters or add another document."
          />
        )}
        {!!selectedRows.length && (
          <View
            style={{
              gap: 8,
              backgroundColor: C.pale,
              padding: 13,
              borderRadius: 8,
            }}
          >
            <T weight="600">
              {selectedRows.length} selected · Debits{" "}
              {currency(highlighted.debits)} · Credits{" "}
              {currency(highlighted.credits)}
            </T>
            <T size={12} color={C.muted}>
              Net debit {currency(highlighted.debits - highlighted.credits)}. A
              category correction is recorded as a family note.
            </T>
            <View style={wrap}>
              <Button
                small
                label="Ask about selection"
                icon="chat"
                onPress={askSelected}
                disabled={busy}
              />
              <Button
                small
                label="Change category"
                disabled={busy}
                onPress={recategorize}
              />
              <Button
                small
                label="Clear selection"
                onPress={() => setSelected([])}
              />
            </View>
          </View>
        )}
      </Panel>
    </View>
  );
}
export function TransactionDetail({ t, state, source, onFile }) {
  const linked = t.evidence || [],
    sourceName = (id) =>
      state.documents?.find((d) => d.id === id)?.name || "Source document";
  const [which, setWhich] = useState(null);
  const badges = Array.isArray(t.badges) ? t.badges : t.badge ? [t.badge] : [];
  const details = [
    ["Date", day(t.date, true)],
    ["Direction", t.direction === "credit" ? "Credit" : "Debit"],
    ["Recorded purpose", purpose(t)],
    ["Reference", t.reference],
  ];
  return (
    <View style={{ gap: 14 }}>
      <View style={{ ...row, flexWrap: "wrap", columnGap: 12, rowGap: 3,
        paddingBottom: 8, borderBottomColor: C.line, borderBottomWidth: 1 }}>
        <T size={12} color={C.muted}>Amount</T>
        <T
          testID="transaction-detail-amount"
          size={24}
          weight="600"
          style={{ flexGrow: 1, maxWidth: "100%", textAlign: "right",
            lineHeight: 30, fontVariant: ["tabular-nums"] }}
        >
          {currency(Math.abs(t.amountPaise))}
        </T>
      </View>
      {hasDocumentMatch(t) && <View style={{ ...row, gap: 9, borderRadius: 10, padding: 12, backgroundColor: "#fff8e7" }}>
        <DocumentMatchBadge size={24} />
        <View style={{ flex: 1 }}>
          <T weight="600" color="#704900">Document matched</T>
          <T size={13} color="#634e2c">A supporting record matches this payment’s reference and amount. Open it under Source records.</T>
        </View>
      </View>}
      {details.map(([k, v]) =>
        v ? (
          <View
            key={k}
            style={{
              ...row,
              justifyContent: "space-between",
              gap: 9,
              borderBottomColor: C.line,
              borderBottomWidth: 1,
              paddingBottom: 7,
            }}
          >
            <T size={12} color={C.muted}>
              {k}
            </T>
            <T
              size={13}
              weight="600"
              style={{ flexShrink: 1, textAlign: "right" }}
            >
              {v}
            </T>
          </View>
        ) : null,
      )}
      <T weight="600">Evidence labels</T>
      <View style={wrap}>
        {badges.length ? (
          badges.map((b, i) => (
            <Tag
              key={i}
              label={typeof b === "string" ? b : b.label || b.title || b.text}
              tone={/conflict/i.test(typeof b === "string" ? b : b.label || b.title || "") ? "warning" : "accent"}
              onPress={() => setWhich(i)}
            />
          ))
        ) : (
          <Tag
            label={
              t.status === "family"
                ? "Family note"
                : t.status === "possible"
                  ? "Purpose needs confirmation"
                  : t.status === "documented"
                    ? "Purpose documented"
                    : "Purpose unknown"
            }
            tone={t.status === "conflict" ? "warning" : "neutral"}
            onPress={() => setWhich(0)}
          />
        )}
      </View>
      {which !== null && (
        <View
          style={{
            backgroundColor: C.pale,
            borderRadius: 8,
            padding: 12,
            gap: 6,
          }}
        >
          <T>
            {(typeof badges[which] === "object" &&
              (badges[which].reason || badges[which].detail)) ||
              t.reason ||
              (t.status === "family"
                ? "The family supplied this category. Inspect the original record for its wording."
                : t.status === "documented"
                  ? "A linked source supports this payment purpose."
                  : "The available record leaves the payment purpose open.")}
          </T>
          {typeof badges[which] === "object" && badges[which].next && (
            <T size={12} color={C.muted}>
              {badges[which].next}
            </T>
          )}
        </View>
      )}
      <T weight="600">Source records</T>
      {[
        ...(t.documentId
          ? [
              {
                documentId: t.documentId,
                locator: t.locator,
                label: "Statement entry",
              },
            ]
          : []),
        ...linked,
      ]
        .filter(
          (x, i, a) =>
            a.findIndex(
              (y) => y.documentId === x.documentId && y.locator === x.locator,
            ) === i,
        )
        .map((e, i) => (
          <Hit
            key={i}
            label={"Open " + sourceName(e.documentId) + " " + (e.locator || "")}
            onPress={() => onFile(e.documentId, e.locator)}
            style={{ ...row, gap: 10, paddingVertical: 6 }}
          >
            <Tile icon="file" size={32} />
            <View style={{ flex: 1 }}>
              <T size={13} weight="600" color={C.accent}>
                {sourceName(e.documentId)}
              </T>
              <T color={C.muted} size={12}>
                {[e.label, e.locator].filter(Boolean).join(" · ")}
              </T>
            </View>
            <Icon name="right" size={15} />
          </Hit>
        ))}
    </View>
  );
}
