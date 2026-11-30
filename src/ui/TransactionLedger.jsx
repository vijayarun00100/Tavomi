import React, { useEffect, useState } from "react";
import { StyleSheet, TextInput, View } from "react-native";
import { TourControl } from "./CaseTour";
import { Button, C, DocumentMatchBadge, Hit, Icon, T, Tile, box, row } from "./Design";
import { currency, day, hasDocumentMatch, purpose, transactionTint } from "./Records";

const PAGE_SIZE = 10;
const categoryTiles = {
  insurance: ["#f1eefc", "#655292", "shield"],
  debt: ["#eef2fc", "#4c5989", "bank"],
  salary: ["#eaf5f1", "#27705a", "wallet"],
  dividend: ["#eaf5f1", "#27705a", "inflow"],
  stocks: ["#eaf2fb", "#315f89", "bank"],
  tax: ["#edf3fa", "#486884", "file"],
  repair: ["#fbf1e7", "#855825", "settings"],
};
const columns = StyleSheet.create({
  name: { flex: 1.65, minWidth: 0 },
  purpose: { flex: 1.1, minWidth: 0 },
  date: { width: 91 },
  amount: { width: 108, alignItems: "flex-end" },
  open: { width: 13 },
});
const styles = StyleSheet.create({
  card: { ...box, minWidth: 0 },
  tools: { paddingHorizontal: 16, paddingVertical: 15, gap: 12 },
  controls: { ...row, gap: 8, minWidth: 0 },
  search: {
    ...row, minHeight: 40, alignItems: "center", gap: 7,
    borderWidth: 1, borderColor: C.line, borderRadius: 8, backgroundColor: C.white,
    paddingHorizontal: 10,
  },
  searchInput: { minWidth: 0, flex: 1, paddingVertical: 8, paddingHorizontal: 0, fontSize: 13, color: C.ink },
  filterButton: { ...row, gap: 6, minHeight: 40, borderWidth: 1, borderColor: C.line, borderRadius: 8, paddingHorizontal: 11 },
  section: { borderTopWidth: 1, borderTopColor: C.line, paddingHorizontal: 16, paddingVertical: 12 },
  band: { ...row, paddingHorizontal: 10, gap: 6 },
  cells: { ...row, minWidth: 0, flex: 1, gap: 10 },
  checkTarget: { width: 34, minHeight: 44, alignItems: "center", justifyContent: "center" },
  check: { width: 17, height: 17, borderWidth: 1, borderColor: "#8390a6", borderRadius: 4, alignItems: "center", justifyContent: "center" },
  money: { fontVariant: ["tabular-nums"], textAlign: "right" },
  cellContent: { ...row, gap: 8 },
  name: { ...row, gap: 4, minWidth: 0 },
  meta: { gap: 2, minWidth: 0, flex: 1 },
  footer: { ...row, flexWrap: "wrap", justifyContent: "space-between", columnGap: 10, rowGap: 6, paddingHorizontal: 16, paddingVertical: 10, minHeight: 52 },
  pageTarget: { width: 40, height: 40, alignItems: "center", justifyContent: "center", borderRadius: 8 },
});

function SortHeading({ label, active, order, onPress, end = false }) {
  return (
    <Hit label={`Sort by ${label.toLowerCase()}, ${active && order === "desc" ? "ascending" : "descending"}`}
      onPress={onPress} style={{ ...row, minHeight: 38, gap: 3, justifyContent: end ? "flex-end" : "flex-start" }}>
      <T size={12} weight="600" color={active ? C.ink : C.muted}>{label}</T>
      {active && <View style={{ transform: [{ rotate: order === "asc" ? "180deg" : "0deg" }] }}>
        <Icon name="down" size={12} color={C.accent} />
      </View>}
    </Hit>
  );
}

function LedgerEntry({ item, selected, selectionFull, onToggle, onOpen, compact }) {
  const matched = hasDocumentMatch(item);
  const [bg, color, icon] = categoryTiles[item.category] || transactionTint(item);
  const name = item.name || "Unnamed transaction";
  const date = day(item.date, true) || "Date unknown";
  const category = purpose(item);
  const isCredit = item.direction === "credit";
  const amount = currency(Math.abs(item.amountPaise));
  const label = `View ${name}, ${amount}, ${date}${matched ? ", matched to a supporting document" : ""}`;
  const nameBlock = (
    <View style={[styles.cellContent, compact ? { flex: 1, minWidth: 0 } : columns.name]}>
      <Tile icon={icon} size={compact ? 29 : 31} bg={bg} color={color} />
      <View style={styles.meta}>
        <View style={styles.name}>
          <T size={13} weight="600" numberOfLines={2} style={{ flexShrink: 1 }}>{name}</T>
          {matched && <DocumentMatchBadge size={14} />}
        </View>
        {(compact || !!item.reference) && <T size={11} color={C.muted} numberOfLines={compact ? 2 : 1}>
          {compact ? `${date} · ${category}` : item.reference}
        </T>}
      </View>
    </View>
  );
  return (
    <View style={[styles.band, { borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: C.line, backgroundColor: selected ? "#f6f4ff" : C.white },
      compact && { paddingHorizontal: 5, gap: 2 }]}>
      <Hit label={`${selected ? "Deselect" : "Select"} ${name} ${day(item.date)}`} onPress={() => onToggle(item.id)}
        selected={selected} aria-pressed={selected} disabled={selectionFull && !selected} style={styles.checkTarget}>
        <View style={[styles.check, selected && { borderColor: C.accent, backgroundColor: C.accent }]}>
          {selected && <Icon name="check" size={12} color={C.white} weight={2.6} />}
        </View>
      </Hit>
      <Hit label={label} accessibilityHint={`${isCredit ? "Money in" : "Money out"}. ${category}. Opens transaction evidence.`} onPress={() => onOpen(item)}
        style={[styles.cells, { minHeight: compact ? 65 : 60, paddingVertical: 9 }, compact && { gap: 6 }]}>
        {nameBlock}
        {!compact && <View style={columns.purpose}>
          <T size={12} numberOfLines={2} color={item.status === "conflict" ? "#895325" : C.text}>{category}</T>
        </View>}
        {!compact && <View style={columns.date}><T size={12} numberOfLines={2} color={C.muted}>{date}</T></View>}
        <View style={compact ? { maxWidth: "40%", minWidth: 0, alignItems: "flex-end" } : columns.amount}>
          <T size={13} weight="600" color={isCredit ? "#086c60" : C.ink} style={styles.money}>
            {isCredit ? "+" : "−"}{amount}
          </T>
        </View>
        <View style={columns.open}><Icon name="right" color={C.faint} size={13} /></View>
      </Hit>
    </View>
  );
}

export function TransactionLedger({
  rows, selected, selectionFull, sort, onSort, onToggle, onOpen, search, onSearch, filtersOpen, onToggleFilters,
  filterCount, filters, selectionActions, drilldown, resetKey, compact, clearFilters, hasFilters, hasCaseRows,
}) {
  const [width, setWidth] = useState(0);
  const [focus, setFocus] = useState(false);
  const [page, setPage] = useState(0);
  const mobile = compact || (width > 0 && width < 595);
  const narrowToolbar = mobile || (width > 0 && width < 630);
  useEffect(() => setPage(0), [resetKey, search]);
  const pageCount = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const current = Math.min(pageCount - 1, page);
  const start = current * PAGE_SIZE;
  function chooseSort(key) {
    onSort(key);
    setPage(0);
  }
  const tools = <View style={[styles.controls, narrowToolbar ? {} : { flex: 1, maxWidth: 352 }]}>
    <View style={{ flex: 1, minWidth: 0 }}>
      <TourControl screen="Transactions">
        <View style={[styles.search, focus && { borderColor: C.accent }]}>
          <Icon name="search" size={16} color={C.faint} />
          <TextInput accessibilityLabel="Search transactions" placeholder="Search transactions" placeholderTextColor={C.muted}
            value={search} onChangeText={onSearch} onFocus={() => setFocus(true)} onBlur={() => setFocus(false)}
            selectionColor={C.accent} autoCapitalize="none" autoCorrect={false} returnKeyType="search" style={styles.searchInput} />
        </View>
      </TourControl>
    </View>
    <Hit label="Filters" onPress={onToggleFilters} accessibilityState={{ expanded: filtersOpen }}
      style={[styles.filterButton, (filtersOpen || filterCount > 0) && { borderColor: "#c5bef8", backgroundColor: C.lavender }]}>
      <Icon name="filter" size={15} color={filtersOpen || filterCount > 0 ? C.accent : C.muted} />
      <T size={12} weight="600" color={filtersOpen || filterCount > 0 ? C.accent : C.text}>Filters{filterCount > 0 ? ` · ${filterCount}` : ""}</T>
    </Hit>
  </View>;
  return (
    <View style={styles.card} onLayout={event => setWidth(Math.round(event.nativeEvent.layout.width))}>
      <View style={[styles.tools, !narrowToolbar && { ...row, justifyContent: "space-between" }]}>
        <T accessibilityRole="header" size={19} weight="600" style={{ letterSpacing: -0.4 }}>Transaction activity</T>
        {tools}
      </View>
      {filtersOpen && <View style={styles.section}>{filters}</View>}
      {drilldown}
      {selectionActions}
      {rows.length > 0 && <View style={[styles.band, { backgroundColor: C.pale, minHeight: 38, borderTopWidth: 1, borderBottomWidth: 1, borderColor: C.line }]}>
        {!mobile && <View style={{ width: 34 }} />}
        <View style={styles.cells}>
          <T size={12} weight="600" color={C.muted} style={mobile ? { flex: 1 } : columns.name}>{mobile ? "Transaction" : "Counterparty"}</T>
          {!mobile && <T size={12} weight="600" color={C.muted} style={columns.purpose}>Purpose</T>}
          {mobile && <T size={11} color={C.muted}>Sort by</T>}
          <View style={mobile ? {} : columns.date}><SortHeading label="Date" active={sort.key === "date"} order={sort.order} onPress={() => chooseSort("date")} /></View>
          <View style={mobile ? {} : columns.amount}><SortHeading label="Amount" active={sort.key === "amount"} order={sort.order} onPress={() => chooseSort("amount")} end /></View>
          {!mobile && <View style={columns.open} />}
        </View>
      </View>}
      {rows.slice(start, start + PAGE_SIZE).map(item => <LedgerEntry key={item.id} item={item} selectionFull={selectionFull} selected={selected.includes(item.id)}
        onToggle={onToggle} onOpen={onOpen} compact={mobile} />)}
      {!rows.length && <View style={{ paddingHorizontal: 20, paddingVertical: 27, alignItems: "flex-start", gap: 7 }}>
        <T size={16} weight="600">{hasCaseRows ? "No matching transactions" : "No transactions yet"}</T>
        <T size={13} color={C.muted}>{hasCaseRows ? "Try a different search or clear your filters." : "Add a bank statement to see its transactions here."}</T>
        {hasFilters && <Button small label="Clear filters" onPress={clearFilters} />}
      </View>}
      {rows.length > 0 && <View style={styles.footer}>
        <T size={12} color={C.muted}>{`${start + 1}–${Math.min(start + PAGE_SIZE, rows.length)} of ${rows.length} ${rows.length === 1 ? "transaction" : "transactions"}`}</T>
        {pageCount > 1 && <View style={{ ...row, gap: 2 }}>
          <Hit label="Previous page" disabled={current === 0} onPress={() => setPage(current - 1)} style={styles.pageTarget}>
            <View style={{ transform: [{ rotate: "180deg" }] }}><Icon name="right" size={15} color={C.muted} /></View>
          </Hit>
          <T size={12} weight="600" color={C.accent} accessibilityLabel={`Page ${current + 1} of ${pageCount}`}>{current + 1} / {pageCount}</T>
          <Hit label="Next page" disabled={current === pageCount - 1} onPress={() => setPage(current + 1)} style={styles.pageTarget}>
            <Icon name="right" size={15} color={C.muted} />
          </Hit>
        </View>}
      </View>}
    </View>
  );
}

export default TransactionLedger;
