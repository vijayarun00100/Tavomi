import React, { useEffect, useState } from "react";
import { Linking, TextInput, View } from "react-native";
import { Button, C, T, wrap } from "./Design";
import { currency, day, field, Panel, Tag } from "./Records";
import { recurringPayments } from "../transactionActivity";

const tabs = ["First steps", "Money map", "Still going out", "What's missing", "Official guidance", "Family access"];
const official = [
  ["RBI UDGAM · Bank deposits", "https://udgam.rbi.org.in/unclaimed-deposits/#/login"],
  ["SEBI MITRA · Mutual fund folios", "https://www.sebi.gov.in/legal/circulars/feb-2025/service-platform-for-investors-to-trace-inactive-and-unclaimed-mutual-fund-folios-mitra-mutual-fund-investment-tracing-and-retrieval-assistant-_91847.html"],
  ["Government guide to unclaimed assets", "https://www.pib.gov.in/PressNoteDetails.aspx?ModuleId=3&NoteId=156739&lang=1&reg=6"],
];

function recurringDate(rows) {
  const dates = [...new Set(rows.map(row => row.date))].sort();
  if (dates.length < 3) return "";
  const [a,b,c] = dates.slice(-3).map(date => new Date(date + "T00:00:00Z"));
  const first = Math.round((b-a)/86400000), second = Math.round((c-b)/86400000);
  if (first < 26 || second < 26 || first > 33 || second > 33) return "";
  return new Date(c.getTime() + Math.round((first + second)/2)*86400000).toISOString().slice(0,10);
}

export function CaseGuide({ state, language, busy, act, onOpen, onAsk, onUpload, onUnlock, family, copyText, onError }) {
  const [tab, setTab] = useState(tabs[0]);
  const [members, setMembers] = useState([]), [invite, setInvite] = useState(""), [remove, setRemove] = useState(null);
  const documents = state.documents || [], rows = state.transactions || [];
  const map = state.caseMap || { assets: [], connections: [] };
  useEffect(() => {
    if (tab !== "Family access" || state.isDemo) return;
    let current = true;
    void family.members().then(items => { if (current) setMembers(items); })
      .catch(error => { if (current) onError(error.message); });
    return () => { current = false; };
  }, [tab, state.caseId, state.isDemo, family.members]);
  const gaps = documents.filter(doc => doc.status === "review" || ["partial", "pending", "review"].includes(doc.searchCoverage));
  const highlights = rows.filter(row => row.status === "conflict" || row.direction === "debit" && row.status === "possible").slice(0,8);
  const payments = recurringPayments(rows);
  const available = state.firstSteps?.[language] || state.firstSteps?.en || [];

  return <View style={{ gap: 14 }}>
    <View style={wrap}>{tabs.map(name => <Button key={name} small label={name} selected={name === tab} onPress={() => setTab(name)} />)}</View>
    {tab === "First steps" && <Panel title="First steps">
      {available.map(item => {
        const done = state.completedFirstSteps?.includes(item.id);
        return <View key={item.id} style={{ gap: 5 }}>
          <T weight="600">{item.title}</T><T color={C.muted}>{item.text}</T>
          <View style={wrap}><Button small label={done ? "Mark as open" : "Mark complete"} selected={done} disabled={busy}
            onPress={() => act("firstStep", { id:item.id, completed:!done })} /></View>
        </View>;
      })}
      <View style={wrap}><Button small label="Ask Tavomi for first steps" onPress={() => onAsk("Show first steps")} /></View>
    </Panel>}
    {tab === "Money map" && <Panel title="Family money map">
      {!map.assets.length && <T color={C.muted}>Add a financial record to find the first leads.</T>}
      {map.assets.map(item => <View key={`${item.documentId}:${item.transactionId || item.kind+item.locator}`} style={{ gap: 4 }}>
        <T weight="600">{item.label}</T><Tag label={item.status} />
        <T size={13} color={C.muted}>{[item.source, item.date && day(item.date,true), item.locator].filter(Boolean).join(" · ")}</T>
        <View style={wrap}><Button small label="Open source" onPress={() => onOpen(item.documentId,item.locator)} /></View>
      </View>)}
      {map.connections.map((item,index) => <View key={index} style={{ gap: 5 }}>
        <T weight="600">{item.label} · Same identifier to check</T>
        <View style={wrap}>{item.sources.map(source => <Button key={`${source.documentId}:${source.locator}`} small
          label={source.source} onPress={() => onOpen(source.documentId,source.locator)} />)}</View>
      </View>)}
    </Panel>}
    {tab === "Still going out" && <Panel title="Recurring payments">
      {!payments.length && <T color={C.muted}>There are no matching amounts across multiple months in these records.</T>}
      {payments.map(group => {
        const entries = rows.filter(row => group.ids.has(row.id));
        const estimate = recurringDate(entries);
        const recent = [...entries].sort((a,b) => b.date.localeCompare(a.date))[0];
        return <View key={group.key} style={{ gap: 4 }}>
          <T weight="600">{group.name} · {currency(group.amount)}</T>
          <T color={C.muted}>{group.months.size} months on record · Last seen {day(recent.date,true)}</T>
          {!!estimate && <T color={C.muted}>Estimated next date · {day(estimate,true)}</T>}
          <View style={wrap}><Button small label="Open latest source" onPress={() => onOpen(recent.documentId,recent.locator)} /></View>
        </View>;
      })}
    </Panel>}
    {tab === "What's missing" && <Panel title="Records to check">
      {!gaps.length && !highlights.length && <T color={C.muted}>No open coverage or payment items have been flagged.</T>}
      {gaps.map(doc => <View key={doc.id} style={{ gap: 4 }}>
        <T weight="600">{doc.name}</T><T color={C.muted}>{doc.unreadableLocations?.join(", ") || doc.detail || "Review this file"}</T>
        <View style={wrap}>
          <Button small label="Open source" onPress={() => onOpen(doc.id,doc.unreadableLocations?.[0])} />
          {doc.locked ? <Button small label="Unlock PDF" onPress={() => onUnlock(doc)} /> :
            <Button small label="Add a clearer copy" disabled={busy} onPress={() => onUpload(doc.folderId,doc.id)} />}
        </View>
      </View>)}
      {highlights.map(item => <View key={item.id} style={{ gap: 4 }}>
        <T weight="600">{item.name} · {currency(item.amountPaise)}</T>
        <T color={C.muted}>Check for the receipt or record bearing this payment reference.</T>
        <View style={wrap}><Button small label="Open payment source" onPress={() => onOpen(item.documentId,item.locator)} /></View>
      </View>)}
    </Panel>}
    {tab === "Official guidance" && <Panel title="Official places to check">
      <T color={C.muted}>These official resources explain how to look for unclaimed records. The institution confirms the account and the applicable process.</T>
      <View style={wrap}>{official.map(([label,url]) => <Button key={url} small label={label}
        onPress={() => { void Linking.openURL(url).catch(error => onError(error.message)); }} />)}</View>
      <T size={12} color={C.muted}>Links reviewed 30 Nov 2026</T>
    </Panel>}
    {tab === "Family access" && <Panel title="Family access">
      {state.isDemo ? <T color={C.muted}>Sign in to manage access to a private family case.</T> : <>
        {members.map(member => <View key={member.id} style={{ gap: 4 }}>
          <T weight="600">{member.name}</T><T color={C.muted}>{member.role} · {member.uploads} uploads</T>
          {state.role === "owner" && member.role !== "owner" && <View style={wrap}>
            <Button small label={remove === member.id ? "Confirm remove access" : "Remove access"} disabled={busy} onPress={async () => {
              if (remove !== member.id) return setRemove(member.id);
              if (await family.remove(member.id)) { setRemove(null); setMembers(items => items.filter(item => item.id !== member.id)); }
            }} />
            {remove === member.id && <Button small label="Keep access" onPress={() => setRemove(null)} />}
          </View>}
        </View>)}
        {state.role === "owner" && !state.isFamilyArchive && <View style={wrap}><Button small label="Create invitation" disabled={busy} onPress={async () => {
          const result = await family.invite();
          if (result) setInvite(result.inviteToken);
        }} /></View>}
        {!!invite && <View style={{ gap: 6 }}><T selectable>{invite}</T><T size={13} color={C.muted}>Invitation expires in 24 hours.</T>
          <View style={wrap}><Button small label="Copy invitation" onPress={() => copyText(invite)} /></View></View>}
        {state.role === "owner" && <View style={{ gap: 6 }}>
          {state.hostedVision && <>
            <T weight="600">Reading photos and scans</T>
            <T color={C.muted}>An AI service reads photos and scans to get amounts and dates right. Identity documents are never sent. Local text recognition still checks every reading.</T>
            <View style={wrap}>
              <Button small label={state.aiReading === false ? "Turn on AI reading" : "Turn off AI reading"}
                disabled={busy} onPress={() => act("aiReading", { enabled: state.aiReading === false })} />
            </View>
          </>}
          <T weight="600">Document analysis</T>
          <T color={C.muted}>Allow the answer service to classify selected redacted excerpts during import. Private images and identity documents stay local.</T>
          <View style={wrap}>
            <Button small label={state.hostedAnalysis ? "Turn off hosted analysis" : "Allow hosted analysis"}
              disabled={busy} onPress={() => act("hostedAnalysis", { enabled:!state.hostedAnalysis })} />
            <Button small label="Reindex document sources" disabled={busy} onPress={() => act("reindexRecords")} />
          </View>
        </View>}
      </>}
    </Panel>}
  </View>;
}

export function UnlockForm({ busy, onUnlock }) {
  const [password, setPassword] = useState("");
  return <View style={{ gap: 9 }}>
    <T>Enter the password to add an unlocked copy for local processing.</T>
    <TextInput accessibilityLabel="PDF password" secureTextEntry value={password} onChangeText={setPassword} style={field} />
    <View style={wrap}><Button label="Unlock PDF" disabled={busy || !password} onPress={async () => {
      if (await onUnlock(password)) setPassword("");
    }} /></View>
  </View>;
}
