import React, { useState } from "react";
import { Linking, View } from "react-native";
import Svg, { Circle } from "react-native-svg";
import { Button, C, Hit, Icon, T, box, row, wrap } from "./Design";
import { chartColors, currency } from "./Records";

export function Donut({ parts, active, onPick }) {
  const total = parts.reduce((n, p) => n + p.value, 0);
  if (!total) return null;
  const radius = 44,
    perimeter = 2 * Math.PI * radius;
  let used = 0;
  return (
    <View style={{ ...row, flexWrap: "wrap", gap: 20, paddingVertical: 7 }}>
      <View
        style={{
          width: 112,
          height: 112,
          alignItems: "center",
          justifyContent: "center",
        }}
      >
        <Svg
          width={112}
          height={112}
          viewBox="0 0 112 112"
          accessibilityLabel="Category share chart"
        >
          {parts.map((p, i) => {
            const len = (perimeter * p.value) / total,
              offset = used;
            used += len;
            return (
              <Circle
                key={p.key}
                cx="56"
                cy="56"
                r={radius}
                fill="none"
                stroke={chartColors[i % chartColors.length]}
                strokeWidth={active === p.key ? 16 : 12}
                strokeDasharray={[
                  Math.max(0.01, len - (parts.length > 1 ? 1.8 : 0)),
                  perimeter,
                ]}
                strokeDashoffset={-offset}
                rotation="-90"
                origin="56,56"
                onPress={() => onPick(p.key)}
              />
            );
          })}
        </Svg>
        <View
          pointerEvents="none"
          style={{ position: "absolute", alignItems: "center" }}
        >
          <T size={10} color={C.muted}>
            Debits
          </T>
          <T size={14} weight="700">
            {currency(total)}
          </T>
        </View>
      </View>
      <View style={{ gap: 5, flex: 1, minWidth: 140 }}>
        {parts.map((p, i) => (
          <Hit
            key={p.key}
            label={p.label + ", " + currency(p.value) + ". Show source rows"}
            selected={active === p.key}
            onPress={() => onPick(p.key)}
            style={{ ...row, gap: 8, paddingVertical: 5 }}
          >
            <View
              style={{
                width: 9,
                height: 9,
                borderRadius: 3,
                backgroundColor: chartColors[i % chartColors.length],
              }}
            />
            <T
              size={12}
              weight={active === p.key ? "700" : "400"}
              style={{ flex: 1 }}
            >
              {p.label}
            </T>
            <T size={12} weight="600">
              {currency(p.value)}
            </T>
          </Hit>
        ))}
      </View>
    </View>
  );
}

const tabular = { fontVariant: ["tabular-nums"] };

function Tiles({ tiles }) {
  return (
    <View style={{ ...wrap, gap: 8 }}>
      {tiles.map((tile) => (
        <View key={tile.label} style={[box, { flexGrow: 1, flexBasis: 96, padding: 12, gap: 4 }]}>
          <T size={12} color={C.muted} weight="600">{tile.label}</T>
          <T size={18} weight="600" style={tabular}>{tile.value}</T>
        </View>
      ))}
    </View>
  );
}

// Every bar prints its value, so the chart reads without colour.
function Bars({ points }) {
  const largest = Math.max(...points.map((point) => point.value), 1);
  return (
    <View style={{ gap: 8 }}>
      {points.map((point) => (
        <View key={point.label} style={{ ...row, gap: 8 }}>
          <T size={12} color={C.muted} style={{ width: 70 }}>{point.label}</T>
          <View style={{ flex: 1, height: 16, backgroundColor: C.pale, borderRadius: 4 }}>
            <View style={{ width: `${(point.value / largest) * 100}%`, height: 16, backgroundColor: C.accent, borderRadius: 4 }} />
          </View>
          <T size={12} weight="600" style={[tabular, { minWidth: 62, textAlign: "right" }]}>{point.display}</T>
        </View>
      ))}
    </View>
  );
}

function ChartBlock({ block }) {
  const [asTable, setAsTable] = useState(false);
  const parts = block.points.map((point) => ({ key: point.label, label: point.label, value: point.value }));
  return (
    <View style={{ gap: 8 }}>
      <T weight="600">{block.title}</T>
      {asTable
        ? block.points.map((point) => (
            <View key={point.label} style={{ ...row, justifyContent: "space-between" }}>
              <T size={13}>{point.label}</T>
              <T size={13} weight="600" style={tabular}>{point.display}</T>
            </View>
          ))
        : block.kind === "donut" ? <Donut parts={parts} onPick={() => {}} /> : <Bars points={block.points} />}
      <Button small kind="quiet" style={{ alignSelf: "flex-start" }} label={asTable ? "View as chart" : "View as table"}
        onPress={() => setAsTable(!asTable)} />
    </View>
  );
}

function Steps({ block }) {
  return (
    <View style={{ gap: 8 }}>
      <T weight="600">What to do next</T>
      {block.items.map((item, index) => (
        <View key={index} style={{ ...row, alignItems: "flex-start", gap: 8 }}>
          <T size={13} weight="700" color={C.accent}>{index + 1}.</T>
          <T style={{ flex: 1 }}>{item}</T>
        </View>
      ))}
      {/^https:\/\//.test(block.url || "") && (
        <Button small kind="quiet" style={{ alignSelf: "flex-start" }} label="Open institution instructions"
          onPress={() => Linking.openURL(block.url)} />
      )}
    </View>
  );
}

// Where the money is: one row per kind, opened to see each record, what to do and its source.
function ItemList({ block, onFile }) {
  const groups = [...new Set(block.items.map((item) => item.group))];
  const [open, setOpen] = useState(() => (groups.length <= 2 ? groups : []));
  const toggle = (group) => setOpen((shown) => (shown.includes(group) ? shown.filter((name) => name !== group) : [...shown, group]));
  return (
    <View style={{ gap: 4 }}>
      <T weight="600">{block.title}</T>
      {groups.map((group) => {
        const items = block.items.filter((item) => item.group === group);
        const shown = open.includes(group);
        return (
          <View key={group} style={{ borderTopWidth: 1, borderTopColor: C.line }}>
            <Hit label={(shown ? "Hide " : "Show ") + group} accessibilityState={{ expanded: shown }} onPress={() => toggle(group)}
              style={{ ...row, justifyContent: "space-between", minHeight: 44, gap: 8 }}>
              <T size={14} weight="600" style={{ flex: 1 }}>{group}</T>
              <T size={12} color={C.muted}>{items.length}</T>
              <Icon name={shown ? "down" : "right"} size={12} color={C.accent} />
            </Hit>
            {shown && <T size={13} style={{ paddingBottom: 10 }}>{items[0].next}</T>}
            {shown && items.map((item, index) => (
              <View key={index} style={{ gap: 4, paddingBottom: 12 }}>
                <T size={13} weight="600">{item.title}</T>
                {!!item.detail && <T size={12} color={C.muted}>{item.detail}</T>}
                {!!item.documentId && (
                  <Button small kind="quiet" style={{ alignSelf: "flex-start" }} label="Open source"
                    onPress={() => onFile(item.documentId, item.locator)} />
                )}
              </View>
            ))}
          </View>
        );
      })}
    </View>
  );
}

// The checked answer: one short line first, then at most one visual, the next steps and follow-up questions.
export function AnswerBlocks({ blocks, followUps = [], onAsk, onFile, busy }) {
  return (
    <View style={{ gap: 14 }}>
      {blocks.map((block, index) => {
        if (block.type === "stats") return <Tiles key={index} tiles={block.tiles} />;
        if (block.type === "chart") return <ChartBlock key={index} block={block} />;
        if (block.type === "steps") return <Steps key={index} block={block} />;
        if (block.type === "list") return <ItemList key={index} block={block} onFile={onFile} />;
        return <T key={index} size={index ? 15 : block.text.length > 90 ? 17 : 21} weight={index ? "400" : "600"} color={C.ink}>{block.text}</T>;
      })}
      {followUps.length > 0 && (
        <View style={wrap}>
          {followUps.map((text) => (
            <Button key={text} small kind="quiet" label={text} disabled={busy} onPress={() => onAsk(text)} />
          ))}
        </View>
      )}
    </View>
  );
}
