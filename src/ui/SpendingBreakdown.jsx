import React, { useState } from "react";
import { View } from "react-native";
import { C, Hit, Icon, T, box, row } from "./Design";

const palette = [
  [C.accent, C.white, C.lavender],
  ["#a89bea", "#241b51", "#f1edff"],
  ["#4e8495", C.white, "#edf5f7"],
  ["#c6b6eb", "#322152", "#f2eefa"],
  ["#427097", C.white, "#ecf2f8"],
  ["#8c709d", C.white, "#f4eef6"],
];
const icons = {
  salary: "wallet", gold: "gold", repair: "settings", debt: "bank",
  insurance: "shield", stocks: "bank", dividend: "bank", tax: "file",
  transfer: "arrows", unknown: "help",
};
const numeric = { fontVariant: ["tabular-nums"] };
const visibleRows = 5;

function share(amount, total) {
  const percent = amount * 100 / total;
  if (percent > 0 && percent < 0.1) return "<0.1%";
  if (percent < 100 && percent > 99.9) return ">99.9%";
  return Number(percent.toFixed(1)) + "%";
}

// The next circle touches two neighbours. The positive side of their directed
// centre line gives the lower/right side of this four-circle arrangement.
function tangent(a, b, r) {
  const dx = b.x - a.x, dy = b.y - a.y;
  const distance = Math.hypot(dx, dy);
  const ar = a.r + r, br = b.r + r;
  const along = (ar * ar - br * br + distance * distance) / (2 * distance);
  const across = Math.sqrt(Math.max(0, ar * ar - along * along));
  return {
    x: a.x + (along * dx - across * dy) / distance,
    y: a.y + (along * dy + across * dx) / distance,
    r,
  };
}

function pack(entries, width, height) {
  if (!entries.length || !width) return [];
  // Area is proportional to paise. Normalisation keeps the geometry stable
  // across both very small payments and multi-year statements.
  const radii = entries.map(entry => Math.sqrt(entry.amount / entries[0].amount));
  const circles = [{ x: 0, y: 0, r: radii[0] }];
  if (radii.length > 1) {
    const distance = radii[0] + radii[1];
    circles.push({ x: Math.cos(-0.64) * distance, y: Math.sin(-0.64) * distance, r: radii[1] });
  }
  if (radii.length > 2) circles.push(tangent(circles[0], circles[1], radii[2]));
  if (radii.length > 3) circles.push(tangent(circles[2], circles[1], radii[3]));
  const left = Math.min(...circles.map(c => c.x - c.r));
  const top = Math.min(...circles.map(c => c.y - c.r));
  const contentWidth = Math.max(...circles.map(c => c.x + c.r)) - left;
  const contentHeight = Math.max(...circles.map(c => c.y + c.r)) - top;
  const scale = Math.min((width - 12) / contentWidth, (height - 12) / contentHeight);
  return circles.map(c => ({
    left: (width - contentWidth * scale) / 2 + (c.x - left - c.r) * scale,
    top: (height - contentHeight * scale) / 2 + (c.y - top - c.r) * scale,
    diameter: 2 * c.r * scale,
  }));
}

function BubbleChart({ entries, total, activeKey, onPick }) {
  const [width, setWidth] = useState(0);
  const height = 176;
  const bubbles = entries.slice(0, 4);
  const layout = pack(bubbles, width, height);
  return (
    <View style={{ height }} onLayout={event => setWidth(event.nativeEvent.layout.width)}>
      {layout.map(({ left, top, diameter }, index) => {
        const entry = bubbles[index];
        const [fill, color] = palette[index];
        const showShare = diameter >= 42;
        const showLabel = diameter >= 64 && entry.label.length * 6.2 < diameter * 0.8;
        const size = diameter >= 90 ? 25 : diameter >= 64 ? 18 : 12;
        return (
          <Hit key={entry.key} label={"Filter by " + entry.label}
            onPress={() => onPick(entry.key)} selected={activeKey === entry.key} aria-pressed={activeKey === entry.key}
            style={{
              position: "absolute", left, top, width: diameter, height: diameter,
              borderRadius: diameter / 2, justifyContent: "center", alignItems: "center",
              backgroundColor: fill, borderWidth: activeKey === entry.key ? 3 : (diameter >= 20 ? 1.5 : 0),
              borderColor: activeKey === entry.key ? C.ink : C.white,
            }}>
            {showShare && <T size={size} weight="700" color={color} allowFontScaling={false}
              style={[numeric, { lineHeight: size + 4, letterSpacing: -0.5 }]}>{share(entry.amount, total)}</T>}
            {showLabel && <T size={11} weight="600" color={color} allowFontScaling={false}>{entry.label}</T>}
          </Hit>
        );
      })}
    </View>
  );
}

export function SpendingBreakdown({ entries, groupBy, onGroupChange, activeKey, onPick, hasInternal, formatAmount }) {
  const [expanded, setExpanded] = useState(false);
  const months = groupBy === "month";
  const positive = entries.filter(entry => entry.amount > 0);
  const total = positive.reduce((sum, entry) => sum + entry.amount, 0);
  const largest = positive.reduce((max, entry) => Math.max(max, entry.amount), 0);
  const shown = expanded || positive.length <= visibleRows ? positive
    : months ? positive.slice(-visibleRows) : positive.slice(0, visibleRows);
  const changeGroup = next => { setExpanded(false); onGroupChange(next); };
  return (
    <View style={[box, { padding: 17, gap: 12 }]}>
      <T accessibilityRole="header" size={19} weight="600" style={{ letterSpacing: -0.45 }}>Expense breakdown</T>
      <View style={{ ...row, padding: 3, backgroundColor: C.pale, borderRadius: 9 }}>
        {[["purpose", "By purpose"], ["month", "By month"]].map(([key, label]) => (
          <Hit key={key} label={label} selected={key === groupBy} aria-pressed={key === groupBy} onPress={() => changeGroup(key)}
            style={{
              flex: 1, minHeight: 32, paddingHorizontal: 4, alignItems: "center", justifyContent: "center",
              backgroundColor: key === groupBy ? C.white : "transparent", borderRadius: 7,
              borderWidth: 1, borderColor: key === groupBy ? C.line : "transparent",
            }}>
            <T size={12} weight={key === groupBy ? "700" : "500"} color={key === groupBy ? C.accent : C.muted}>{label}</T>
          </Hit>
        ))}
      </View>
      {!positive.length && <T size={13} color={C.muted} style={{ paddingVertical: 12 }}>No outgoing payments in this view.</T>}
      {!months && total > 0 && <BubbleChart entries={positive} total={total} activeKey={activeKey} onPick={onPick} />}
      {total > 0 && !months && <View style={{ ...row, justifyContent: "space-between", paddingTop: 3 }}>
        <T size={12} color={C.muted} weight="600">Category</T>
        <T size={12} color={C.muted} weight="600">Share</T>
      </View>}
      <View>
        {shown.map((entry, index) => {
          const selected = entry.key === activeKey;
          const [pigment, , tint] = palette[index % palette.length];
          return (
            <Hit key={entry.key} label={entry.label + ", " + formatAmount(entry.amount) + ". View payments"}
              accessibilityHint={entry.needsConfirmation ? "Some payments have a suggested purpose. Opens the supporting transactions." : undefined}
              selected={selected} aria-pressed={selected} onPress={() => onPick(entry.key)}
              style={{ minHeight: 45, paddingVertical: 7, paddingHorizontal: 4, gap: 6, justifyContent: "center",
                borderRadius: 6, backgroundColor: selected ? C.lavender : C.white }}>
              <View style={{ ...row, gap: 9 }}>
                {!months && <View style={{ width: 30, height: 30, borderRadius: 9, alignItems: "center",
                  justifyContent: "center", backgroundColor: tint }}>
                  <Icon name={icons[entry.key] || "file"} color={index === 1 || index === 3 ? C.accent : pigment} size={16} />
                  <View style={{ position: "absolute", bottom: 1, right: 1, width: 9, height: 9, borderRadius: 5, backgroundColor: pigment, borderColor: C.white, borderWidth: 1 }} />
                </View>}
                <View style={{ flex: 1, minWidth: 0 }}>
                  <T size={13} weight="600">{entry.label}</T>
                  {!months && <T size={11} color={C.muted} style={numeric}>{formatAmount(entry.amount)}{entry.needsConfirmation ? " · Includes suggestions" : ""}</T>}
                </View>
                <T size={13} weight="600" color={selected ? C.accent : C.ink} style={numeric}>
                  {months ? formatAmount(entry.amount) : share(entry.amount, total)}
                </T>
              </View>
              {months && <View style={{ height: 5, borderRadius: 3, overflow: "hidden", backgroundColor: C.pale }}>
                <View style={{ height: 5, width: (entry.amount / largest * 100) + "%", borderRadius: 3,
                  backgroundColor: selected ? C.ink : C.accent }} />
              </View>}
            </Hit>
          );
        })}
      </View>
      {positive.length > visibleRows && <Hit
        label={expanded ? "Show fewer" : "Show all " + positive.length + (months ? " months" : " categories")}
        aria-expanded={expanded} onPress={() => setExpanded(current => !current)}
        style={{ ...row, justifyContent: "center", minHeight: 38, gap: 6, borderWidth: 1, borderColor: C.line, borderRadius: 8 }}>
        <T size={12} weight="600" color={C.accent}>
          {expanded ? "Show fewer" : "Show all " + positive.length + (months ? " months" : " categories")}
        </T>
        <Icon name={expanded ? "up" : "down"} size={13} />
      </Hit>}
      {hasInternal && <T size={11} color={C.muted}>Own-account transfers are excluded.</T>}
    </View>
  );
}
