import React, { useContext, useMemo, useState } from "react";
import { Platform, View, useWindowDimensions } from "react-native";
import { Button, C, Hit, Icon, T, box, row, wrap } from "./Design";
import { TourScreen } from "./CaseTour";
import { masked } from "./Answers";
import { currency, hasDocumentMatch, isSpending, monthLabel, purpose, purposes } from "./Records";
import { activityCsv, flowTotals, orderActivity, recordMonth, recurringPayments } from "../transactionActivity";
import { SpendingBreakdown } from "./SpendingBreakdown";
import { TransactionLedger } from "./TransactionLedger";

const all = "all";
const SELECTION_LIMIT = 500;
const EMPTY_ROWS = [];
const cardPadding = 18;
const tabular = { fontVariant: ["tabular-nums"] };
const countLabel = (count, singular, plural = singular + "s") => count + " " + (count === 1 ? singular : plural);
const groupKey = (t, mode) => mode === "month" ? recordMonth(t) || "undated" : t.category || "unknown";
const groupLabel = (key, mode) => mode === "month" ? monthLabel(key) : purposes[key] || key;

function SummaryTile({ title, icon, value, detail, color, tint, amountSize, small, stacked, first, comparison }) {
  if (stacked) {
    return <View style={{ ...row, gap: 10, minHeight: 47, paddingHorizontal: 12, paddingVertical: 6,
      borderTopWidth: first ? 0 : 1, borderColor: C.line }}>
      <View style={{ padding: 5, borderRadius: 7, backgroundColor: tint }}><Icon name={icon} size={15} color={color}/></View>
      <View style={{ flex: 1, minWidth: 0 }}>
        <T size={12} weight="600" color={C.text}>{title}</T>
        <T size={11} color={C.muted}>{comparison || detail}</T>
      </View>
      <T size={17} weight="600" style={[tabular, { flexShrink: 1, textAlign: "right" }]}>{currency(value)}</T>
    </View>;
  }
  return (
    <View style={[box, { flex: 1, minWidth: 0, padding: small ? 12 : cardPadding, gap: small ? 9 : 12 }]}>
      <View style={{ ...row, gap: 6, flexWrap: "wrap" }}>
        {!small && <View style={{ padding: 5, borderRadius: 7, backgroundColor: tint }}><Icon name={icon} size={15} color={color}/></View>}
        <T size={small ? 12 : 14} weight="600" color={C.text}>{title}</T>
      </View>
      <T size={amountSize} weight="600" style={{ ...tabular, letterSpacing: -0.6 }}>{currency(value)}</T>
      <T color={comparison ? C.accent : C.muted} size={small ? 11 : 12}>{comparison || detail}</T>
    </View>
  );
}

function Repeats({ entries, onPick, activeKey }) {
  const [expanded, setExpanded] = useState(false);
  return (
    <View style={[box, { padding: cardPadding, gap: 12 }]}>
      <View style={{ ...row, gap: 8 }}><Icon name="repeat" size={18}/><T accessibilityRole="header" weight="600" size={17}>Recurring payments</T></View>
      {!entries.length && <T size={13} color={C.muted}>No payments in this view repeat at the same amount across multiple months.</T>}
      {entries.slice(0, expanded ? entries.length : 4).map((group, index) =>
        <Hit key={group.key} label={'View recurring payments to ' + group.name + ', ' + currency(group.amount) + ' each'}
          selected={group.key === activeKey} onPress={() => onPick(group.key)}
          style={{ ...row, gap: 9, paddingVertical: 10, minHeight: 53, borderTopColor: C.line, borderTopWidth: index ? 1 : 0,
            backgroundColor: group.key === activeKey ? C.lavender : C.white }}>
          <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
            <T size={13} weight="600" numberOfLines={2}>{group.name}</T>
            <T size={12} color={C.muted}>{countLabel(group.months.size, "month")} on record</T>
          </View>
          <View style={{ alignItems: "flex-end", flexShrink: 1 }}>
            <T size={13} weight="600" style={tabular}>{currency(group.amount)}</T>
            <T size={11} color={C.muted}>each</T>
          </View><Icon name="right" size={13} color={C.faint}/>
        </Hit>)}
      {entries.length > 4 && <Button small label={expanded ? "Show fewer recurring payments" : "Show all " + entries.length + " recurring payments"} onPress={() => setExpanded(!expanded)}/>}
    </View>
  );
}

function Choices({ title, options, selected, onSelect, labelOf = value => value }) {
  return <View style={{ gap: 7 }}>
    <T size={12} color={C.muted} weight="600">{title}</T>
    <View style={wrap}>{options.map(option =>
      <Button small key={option} label={labelOf(option)} selected={selected === option} onPress={() => onSelect(option)}/>
    )}</View>
  </View>;
}

export function Transactions({ state, headingRef, onAddDocument, exportText, onOpen, selected, setSelected, recategorize, askSelected, busy }) {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState(all);
  const [matchedOnly, setMatchedOnly] = useState(false);
  const [year, setYear] = useState(all);
  const [month, setMonth] = useState(all);
  const [openPanel, setOpenPanel] = useState(null);
  const [groupBy, setGroupBy] = useState("purpose");
  const [drill, setDrill] = useState(null);
  const [sort, setSort] = useState({ key: "date", order: "desc" });
  const [tab, setTab] = useState("activity");
  const { width, fontScale } = useWindowDimensions();
  const [measured, setMeasured] = useState(null);
  const panelWidth = measured || Math.min(1240, width >= 840 ? width - 260 : width - 30);
  const available = panelWidth / Math.max(fontScale, 1);
  const dual = available >= 930;
  const phone = available < 600;
  const railWidth = dual ? Math.min(322, Math.max(255, Math.round(panelWidth * .26))) : 0;
  const ledgerWidth = dual ? panelWidth - railWidth - 16 : panelWidth;
  const tour = useContext(TourScreen) === "Transactions";

  const rows = state.transactions || EMPTY_ROWS;
  const months = useMemo(() => [...new Set(rows.map(recordMonth).filter(Boolean))].sort().reverse(), [rows]);
  const years = useMemo(() => [...new Set(months.map(m => m.slice(0, 4)))], [months]);
  const categoryKeys = useMemo(() => [...new Set(rows.map(t => t.category || "unknown"))].sort((a,b) => groupLabel(a, "purpose").localeCompare(groupLabel(b, "purpose"))), [rows]);
  const matching = useMemo(() => {
    const phrase = query.trim().toLowerCase();
    return rows.filter(t =>
      (category === all || (t.category || "unknown") === category) && (!matchedOnly || hasDocumentMatch(t)) &&
      (!phrase || [t.name, t.reference, t.date, purpose(t), groupLabel(t.category || "unknown", "purpose")].join(" ").toLowerCase().includes(phrase)));
  }, [rows, query, category, matchedOnly]);
  const pool = useMemo(() => matching.filter(t => {
    const date = recordMonth(t);
    return (year === all || date.startsWith(year + "-")) && (month === all || date === month);
  }), [matching, year, month]);
  // An all-dates archive has no prior period. Only compare months represented in the case.
  const previous = useMemo(() => {
    if (month === all) return null;
    const [y,m] = month.split("-").map(Number);
    const prior = m === 1 ? (y - 1) + "-12" : y + "-" + String(m - 1).padStart(2, "0");
    if (!months.includes(prior)) return null;
    return { ...flowTotals(matching.filter(t => recordMonth(t) === prior)), label: monthLabel(prior) };
  }, [matching, month, months]);
  const scopedIds = useMemo(() => new Set(pool.map(t => t.id)), [pool]);
  const repeatGroups = useMemo(() => recurringPayments(rows), [rows]);
  const repeats = useMemo(() => repeatGroups.filter(group => [...group.ids].some(id => scopedIds.has(id)))
    .sort((a,b) => b.months.size - a.months.size || b.amount - a.amount || a.name.localeCompare(b.name)), [scopedIds, repeatGroups]);
  const chartEntries = useMemo(() => {
    const groups = new Map();
    for (const t of pool) {
      if (!isSpending(t)) continue;
      const key = groupKey(t, groupBy);
      if (!groups.has(key)) groups.set(key, { key, label: groupLabel(key, groupBy), amount: 0, needsConfirmation: false });
      const entry = groups.get(key);
      entry.amount += Math.abs(t.amountPaise || 0);
      if (groupBy === "purpose" && key !== "unknown" && (t.status === "possible" || t.status === "conflict")) entry.needsConfirmation = true;
    }
    return [...groups.values()].filter(entry => entry.amount > 0)
      .sort((a,b) => groupBy === "month" ? a.key.localeCompare(b.key) : b.amount - a.amount || a.label.localeCompare(b.label));
  }, [pool, groupBy]);
  const activeRepeat = drill?.type === "repeat" ? repeats.find(g => g.key === drill.key) : null;
  const activeGroup = drill?.type === "chart" ? chartEntries.find(g => g.key === drill.key) : null;
  const display = useMemo(() => {
    if (activeRepeat) return pool.filter(t => activeRepeat.ids.has(t.id));
    if (activeGroup) return pool.filter(t => isSpending(t) && groupKey(t, groupBy) === activeGroup.key);
    return pool;
  }, [pool, groupBy, activeRepeat, activeGroup]);
  const ordered = useMemo(() => orderActivity(display, sort), [display, sort]);
  const totals = useMemo(() => flowTotals(pool), [pool]);
  const selectedRows = useMemo(() => {
    const ids = new Set(selected);
    return rows.filter(t => ids.has(t.id));
  }, [rows, selected]);
  const selectedTotals = useMemo(() => flowTotals(selectedRows), [selectedRows]);
  const filterCount = Number(category !== all) + Number(matchedOnly);
  const dateLabel = month !== all ? monthLabel(month) : year !== all ? year : "All dates";
  const hasFilters = Boolean(query.trim() || filterCount || year !== all || month !== all || activeGroup || activeRepeat);
  const resetKey = JSON.stringify([state.caseId, query, category, matchedOnly, year, month, activeGroup?.key, activeRepeat?.key]);

  function apply(set, value) { set(value); setDrill(null); }
  function clearFilters() {
    setQuery(""); setCategory(all); setMatchedOnly(false); setYear(all); setMonth(all); setDrill(null);
  }
  function pick(type, key) {
    setDrill(current => current?.type === type && current.key === key ? null : {type, key});
  }
  const dateOptions = years.length > 1 && year === all && months.length > 12 ? [] : months.filter(m => year === all || m.startsWith(year + "-"));
  const dates = openPanel === "dates" && (
    <View style={[box, { padding: 16, gap: 14 }]}>
      <View style={{ ...row, justifyContent: "space-between" }}>
        <T size={16} weight="600">Date range</T>
        <Button small label="Done" onPress={() => setOpenPanel(null)}/>
      </View>
      <Button small label="All dates" selected={year === all && month === all}
        style={{ alignSelf: "flex-start" }}
        onPress={() => {apply(setYear, all); setMonth(all); setOpenPanel(null);}}/>
      {years.length > 0 && <Choices title="Year" options={years} selected={year}
        onSelect={y => {apply(setYear, y); setMonth(all);}}/>}
      {dateOptions.length > 0 && <Choices title="Month" options={dateOptions} selected={month} labelOf={monthLabel}
        onSelect={m => {apply(setMonth, m); setYear(m.slice(0,4)); setOpenPanel(null);}}/>}
      {years.length > 1 && !dateOptions.length && <T size={13} color={C.muted}>Choose a year to view its months.</T>}
    </View>
  );
  const filters = <View style={{ backgroundColor: C.pale, padding: 13, borderRadius: 10, gap: 12 }}>
    <Choices title="Recorded purpose" options={[all, ...categoryKeys]} selected={category}
      onSelect={k => apply(setCategory, k)} labelOf={k => k === all ? "All purposes" : groupLabel(k, "purpose")}/>
    {(matchedOnly || rows.some(hasDocumentMatch)) && <Button small icon="shield" label="Document matched" selected={matchedOnly}
        style={{ alignSelf: "flex-start" }} onPress={() => apply(setMatchedOnly, !matchedOnly)}/>}
  </View>;
  const selectionActions = selectedRows.length > 0 ? <View style={{ backgroundColor: C.lavender, padding: 13, borderRadius: 10, gap: 6 }}>
    <T weight="600">{selectedRows.length} selected · Debits {currency(selectedTotals.debit)} · Credits {currency(selectedTotals.credit)}</T>
    <T size={12} color={C.muted}>Net debit {currency(selectedTotals.debit - selectedTotals.credit)}. Category changes are saved as family notes.</T>
    {selectedRows.length >= SELECTION_LIMIT && <T size={12} color={C.text} accessibilityLiveRegion="polite">500 entries selected. Deselect an entry to choose another.</T>}
    <View style={wrap}>
      <Button small label="Ask about selection" icon="chat" disabled={busy} onPress={askSelected}/>
      <Button small label="Change category" disabled={busy} onPress={recategorize}/>
      <Button small label="Clear selection" onPress={() => setSelected([])}/>
    </View>
  </View> : null;
  const drilldown = (activeGroup || activeRepeat) ? <View style={{ ...wrap, justifyContent: "space-between", paddingHorizontal: 11, borderRadius: 8, backgroundColor: C.lavender }}>
    <T size={13} weight="600" style={{ flexShrink: 1 }}>{activeGroup ? activeGroup.label + " debit rows" : activeRepeat.name + " · " + currency(activeRepeat.amount) + " payments"}</T>
    {activeGroup?.needsConfirmation && <T size={12} color={C.muted}>Includes suggested purposes</T>}
    <Button small kind="quiet" label={activeGroup ? "Clear chart filter" : "Clear recurring filter"} onPress={() => setDrill(null)}/>
  </View> : null;

  const metricWidth = (ledgerWidth - (phone ? 14 : 24)) / 3;
  const smallMetrics = metricWidth < 170 || phone;
  const gross = totals.debit + totals.credit;
  const amountSize = Math.min(smallMetrics ? 24 : 32, Math.floor((metricWidth / Math.max(fontScale, 1) - (smallMetrics ? 25 : 36)) * 1.64 / currency(gross).length));
  const stacked = available < 315 || amountSize < 14;
  function changeFrom(current, before) {
    if (!previous || !before) return null;
    const delta = (current - before) * 100 / before;
    const magnitude = Math.abs(delta).toLocaleString("en-IN", { maximumFractionDigits: 1 });
    return (delta > 0 ? "+" : delta < 0 ? "−" : "") + magnitude + "% vs " + previous.label;
  }
  const metrics = { amountSize, small: smallMetrics, stacked };
  const summary = <View style={stacked ? box : { flexDirection: "row", gap: phone ? 7 : 12 }}>
    <SummaryTile {...metrics} first title="Net movement" icon="arrows" value={totals.credit - totals.debit} detail={countLabel(pool.length, "transaction")} color={C.accent} tint={C.lavender}/>
    <SummaryTile {...metrics} title="Money in" icon="inflow" value={totals.credit} comparison={changeFrom(totals.credit, previous?.credit)} detail={countLabel(totals.creditCount, "credit")} color="#136b57" tint="#e8f5ef"/>
    <SummaryTile {...metrics} title="Money out" icon="outflow" value={totals.debit} comparison={changeFrom(totals.debit, previous?.debit)} detail={countLabel(totals.debitCount, "debit")} color="#90522e" tint="#fcf0e7"/>
  </View>;
  const activity = <TransactionLedger rows={ordered} selected={selected} selectionFull={selectedRows.length >= SELECTION_LIMIT}
    sort={sort} onSort={key => setSort(prev => ({ key, order: prev.key === key && prev.order === "desc" ? "asc" : "desc" }))}
    onToggle={id => setSelected(previous => previous.includes(id) ? previous.filter(item => item !== id)
      : previous.length < SELECTION_LIMIT ? [...previous, id] : previous)}
    onOpen={onOpen} search={query} onSearch={v => apply(setQuery,v)} filtersOpen={openPanel === "filters"}
    onToggleFilters={() => setOpenPanel(openPanel === "filters" ? null : "filters")} filterCount={filterCount}
    filters={filters} selectionActions={selectionActions} drilldown={drilldown} resetKey={resetKey}
    compact={ledgerWidth / Math.max(fontScale, 1) < 595} clearFilters={clearFilters} hasFilters={hasFilters} hasCaseRows={rows.length > 0}/>;
  function exportCsv() {
    return exportText(activityCsv(ordered, purpose, masked), "tavomi-transactions.csv", "text/csv");
  }
  const rail = <View style={{ gap: 14, width: dual ? railWidth : "100%" }}>
    <SpendingBreakdown entries={chartEntries} groupBy={groupBy} onGroupChange={v => apply(setGroupBy, v)}
      activeKey={activeGroup?.key} onPick={key => pick("chart", key)} hasInternal={pool.some(t => t.direction === "debit" && t.category === "internal")} formatAmount={currency}/>
    <Repeats entries={repeats} onPick={key => pick("repeat", key)} activeKey={activeRepeat?.key}/>
    {!dual && drill && <Button small label="View matching payments" onPress={() => setTab("activity")} />}
  </View>;
  return <View style={{ gap: phone ? 13 : 20 }} onLayout={event => {
    const w = Math.round(event.nativeEvent.layout.width);
    if (w > 0 && w !== measured) setMeasured(w);
  }}>
    <View style={{ flexDirection: available >= 710 ? "row" : "column", alignItems: available >= 710 ? "center" : "stretch", gap: 12, justifyContent: "space-between" }}>
      <View style={{ flexShrink: 1, gap: 3 }}>
        <T ref={headingRef} accessibilityRole="header" {...(Platform.OS === "web" ? {tabIndex: -1} : {})}
          size={phone ? 27 : 32} weight="600" style={{ letterSpacing: -1 }}>Transactions</T>
        {!tour && <T color={C.muted} size={13}>Follow money in and out of your family’s accounts.</T>}
      </View>
      {!tour && <View style={wrap}>
        <Button small={phone} icon="calendar" label={dateLabel} selected={openPanel === "dates" || dateLabel !== "All dates"}
          onPress={() => setOpenPanel(openPanel === "dates" ? null : "dates")}/>
        {available < 315 ? <Hit label="Export CSV" disabled={!ordered.length}
          onPress={exportCsv} style={{ ...box, width: 38, minHeight: 34, borderRadius: 8, alignItems: "center", justifyContent: "center" }}>
          <Icon name="download" size={16}/>
        </Hit> : <Button small={phone} icon="download" label="Export CSV" disabled={!ordered.length} onPress={exportCsv}/>}
        <Button small={phone} icon="plus" label={phone ? "Add file" : "Add document"} kind="primary" onPress={onAddDocument}/>
      </View>}
    </View>
    {dates}
    {dual ? <View style={{ flexDirection: "row", alignItems: "flex-start", gap: 16 }}>
      <View style={{ flex: 1, minWidth: 0, gap: 16 }}>{summary}{activity}</View>
      {rail}
    </View> : <>
      {!tour && summary}
      {!tour && <View style={{ ...row, alignSelf: "flex-start", gap: 3, backgroundColor: C.pale, padding: 3, borderRadius: 10 }}>
        {["activity", "insights"].map(k => <Hit key={k} label={k === "activity" ? "Activity" : "Insights"} selected={tab === k} aria-pressed={tab === k} onPress={() => setTab(k)}
          style={{ ...row, minHeight: 38, borderRadius: 8, paddingHorizontal: 15, backgroundColor: tab === k ? C.white : C.pale, gap: 7 }}>
          <Icon name={k === "activity" ? "rows" : "grid"} size={15} color={tab === k ? C.accent : C.muted}/>
          <T size={13} weight="600" color={tab === k ? C.accent : C.muted}>{k === "activity" ? "Activity" : "Insights"}</T>
        </Hit>)}
      </View>}
      {tour || tab === "activity" ? activity : rail}
    </>}
  </View>;
}
