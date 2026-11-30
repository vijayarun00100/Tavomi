import React, { useEffect, useState } from "react";
import { ActivityIndicator, Image, Platform, ScrollView, View } from "react-native";
import { Button, C, T, wrap } from "./Design";

const columnsPerView = 6;
const paper = { backgroundColor: C.white, borderColor: C.line, borderWidth: 1, borderRadius: 8, overflow: "hidden" };

function columnName(index) {
  let name = "";
  for (let n = index + 1; n; n = Math.floor((n - 1) / 26)) {
    name = String.fromCharCode(65 + ((n - 1) % 26)) + name;
  }
  return name;
}

function TablePage({ data, column, setColumn }) {
  const [viewportWidth, setViewportWidth] = useState(0);
  const total = Math.max(1, ...data.rows.map(row => row.cells.length));
  const start = column * columnsPerView;
  const end = Math.min(total, start + columnsPerView);
  const numbers = Array.from({ length: Math.max(0, end - start) }, (_, i) => start + i);
  const widths = numbers.map(i => Math.min(260, Math.max(96, ...data.rows.map(r => Math.min(36, (r.cells[i] || "").length) * 7 + 20))));
  const scrollHint = viewportWidth > 0 && 42 + widths.reduce((sum, width) => sum + width, 0) > viewportWidth;
  function cell(value, width, header, key) {
    return <View key={key} style={{ width, paddingHorizontal: 9, paddingVertical: 8, borderRightWidth: 1, borderColor: C.line }}>
      <T selectable size={12} weight={header ? "700" : "400"} color={header ? C.ink : C.text}>{value}</T>
    </View>;
  }
  return <View style={{ gap: 8 }}>
    {scrollHint && <T size={12} color={C.muted}>Scroll sideways to see more columns.</T>}
    <View style={paper}>
      <ScrollView horizontal nestedScrollEnabled contentContainerStyle={{ flexGrow: 1 }}
        onLayout={Platform.OS === "web" ? event => setViewportWidth(event.nativeEvent.layout.width) : undefined}>
        <View>
          <View style={{ flexDirection: "row", backgroundColor: C.pale }}>
            {cell("#", 42, true, "number")}{numbers.map((i, n) => cell(columnName(i), widths[n], true, i))}
          </View>
          {data.rows.map(({ number, cells }) =>
            <View key={number} style={{ flexDirection: "row", borderTopWidth: 1, borderColor: C.line, backgroundColor: data.focus === number ? C.lavender : C.white }}>
              {cell(String(number), 42, true, "number")}{numbers.map((i, n) => cell(cells[i] || "", widths[n], false, i))}
            </View>)}
        </View>
      </ScrollView>
    </View>
    {total > columnsPerView && <View style={wrap}>
      <Button small label="Previous columns" disabled={column === 0} onPress={() => setColumn(column - 1)} />
      <T size={12} color={C.muted}>{columnName(start)}–{columnName(end - 1)}</T>
      <Button small label="Next columns" disabled={end === total} onPress={() => setColumn(column + 1)} />
    </View>}
  </View>;
}

function PageImage({ data }) {
  const [zoom, setZoom] = useState(false);
  const [width, setWidth] = useState(0);
  const scaledWidth = Math.max(1, width) * (zoom ? 2 : 1);
  return <View style={{ gap: 10 }}>
    <View onLayout={e => setWidth(e.nativeEvent.layout.width)} style={paper}>
      {width > 0 && <ScrollView horizontal nestedScrollEnabled>
        <Image
          accessible accessibilityLabel={data.unit + " " + data.page + " of the original document"}
          source={{ uri: "data:image/jpeg;base64," + data.image }}
          style={{ width: scaledWidth, height: scaledWidth * data.height / data.width }}
          resizeMode="contain"
        />
      </ScrollView>}
    </View>
    <View style={wrap}><Button small label={zoom ? "Fit to width" : "Enlarge original"} onPress={() => setZoom(!zoom)} /></View>
    {data.text ? <View style={{ gap: 4 }}>
      <T size={13} weight="700">{data.ocr ? "Text read from the scan" : "Page text"}</T>
      <T selectable size={14}>{data.text}</T>
    </View> : <T size={12} color={C.muted}>No readable text was found on this {data.unit.toLowerCase()}.</T>}
  </View>;
}

export function DocumentPreview({ document, locator = "", loadPreview }) {
  // A new document or citation starts on its own original page, including when the enclosing modal is reused.
  return <PreviewPages key={JSON.stringify([document.id, locator])} id={document.id} locator={locator || ""} loadPreview={loadPreview} />;
}

function PreviewPages({ id, locator, loadPreview }) {
  const [request, setRequest] = useState({ page: 1, sheet: 1, locator });
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [column, setColumn] = useState(0);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let current = true;
    setError("");
    setResult(null);
    setColumn(0);
    Promise.resolve().then(() => loadPreview(id, request)).then(
      data => { if (current) setResult(data); },
      e => { if (current) setError(e?.message || "The document could not be opened."); },
    );
    return () => { current = false; };
  }, [id, request, attempt, loadPreview]);
  function turn(page, sheet = result.sheet || 1) {
    setRequest({ page, sheet, locator: "" });
  }
  const rows = result?.rows;
  const sheet = result?.sheet || 1;
  const sheets = result?.sheets || [];
  const range = rows?.length ? result.unit + (rows.length > 1 ? "s " : " ") + rows[0].number + (rows.length > 1 ? "–" + rows[rows.length - 1].number : "") : "";
  return <View testID="document-preview" style={{ gap: 12, minWidth: 0 }}>
    <T accessibilityRole="header" weight="700" size={18}>Document preview</T>
    {error ? <View style={{ gap: 8 }}>
      <T accessibilityRole="alert" size={14}>{error}</T>
      <View style={wrap}><Button small label="Try preview again" onPress={() => setAttempt(attempt + 1)} /></View>
    </View> : !result ? <View style={wrap}>
      <ActivityIndicator size="small" color={C.accent} />
      <T accessibilityLiveRegion="polite" size={13} color={C.muted}>Opening document…</T>
    </View> : <>
      {sheets.length > 1 && <View style={wrap}>
        <Button small label="Previous section" disabled={sheet <= 1} onPress={() => turn(1, sheet - 1)} />
        <T size={13} weight="600">{sheets[sheet - 1]} ({sheet}/{sheets.length})</T>
        <Button small label="Next section" disabled={sheet >= sheets.length} onPress={() => turn(1, sheet + 1)} />
      </View>}
      {result.kind === "image" ? <>
        <T size={13} weight="600">{result.unit} {result.page} of {result.pageCount}</T>
        <PageImage key={result.page} data={result} />
      </> : rows && <>
        {range ? <T size={13} color={C.muted}>{sheets.length === 1 ? sheets[0] + " · " : ""}{range}{result.focus ? " · Cited " + result.unit.toLowerCase() + " " + result.focus : ""}</T>
          : <T size={13} color={C.muted}>This section is empty.</T>}
        {rows.length > 0 && (result.kind === "table" ? <TablePage data={result} column={column} setColumn={setColumn} /> :
          <View style={[paper, { padding: 10, gap: 2 }]}>
            {rows.map(r => <View key={r.number} style={{ flexDirection: "row", gap: 10, paddingVertical: 3, backgroundColor: result.focus === r.number ? C.lavender : C.white }}>
              <T size={12} color={C.faint} style={{ minWidth: 22 }}>{r.number}</T>
              <T selectable size={14} style={{ flex: 1 }}>{r.cells[0]}</T>
            </View>)}
          </View>)}
      </>}
      {(result.page > 1 || result.hasNext) && <View style={wrap}>
        <Button small label="Previous page" disabled={result.page === 1} onPress={() => turn(result.page - 1)} />
        <Button small label="Next page" disabled={!result.hasNext} onPress={() => turn(result.page + 1)} />
      </View>}
      {!!result.notice && <T size={13} color={C.muted}>{result.notice}</T>}
    </>}
  </View>;
}
