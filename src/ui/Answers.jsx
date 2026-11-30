import React, { useEffect, useState } from "react";
import { ActivityIndicator, Linking, Platform, Share, TextInput, View } from "react-native";
import { isUrgent, wantsSupport } from "../safety";
import { AnswerBlocks, Donut } from "./AnswerBlocks";
import { TourControl } from "./CaseTour";
import { useMotionAllowed } from "./Motion";
import {
  Button,
  C,
  Hit,
  Icon,
  Kicker,
  T,
  Tile,
  box,
  row,
  wrap,
} from "./Design";
import {
  Empty,
  Panel,
  Tag,
  TransactionRow,
  chartColors,
  currency,
  day,
  field,
  purpose,
  isSpending,
  monthLabel,
} from "./Records";

export function masked(text = "") {
  return String(text ?? "")
    .replace(/\b[A-Z]{5}\d{4}[A-Z]\b/gi, "[PAN masked]")
    .replace(/[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}/g, "[email masked]")
    .replace(/\b(?:\d[ -]?){10,18}\b/g, "[number masked]");
}
const listItems = (a) => (a.blocks || []).flatMap((block) => (block.type === "list" ? block.items : []));

// A checked answer has already said everything, so what it rests on is listed once: each payment and file a single time.
function answerSources(a) {
  const sections = a.sections || [];
  if (!a.blocks?.length) return sections;
  // A list block already opens the source of each of its items.
  const listed = new Set(listItems(a).map((item) => item.documentId + "|" + item.locator));
  const citations = sections.flatMap((s) => s.citations || []).filter((c) => !listed.has(c.documentId + "|" + c.locator));
  const merged = {
    title: "Sources",
    transactionIds: [...new Set(sections.flatMap((s) => s.transactionIds || []))],
    citations: [...new Map(citations.map((c) => [c.documentId + "|" + c.locator, c])).values()],
    offerSampleReceipt: sections.some((s) => s.offerSampleReceipt),
    // The next-steps block already links its own institution page.
    sourceUrl: a.blocks.some((block) => block.url) ? "" : sections.map((s) => s.sourceUrl || s.url).find(Boolean),
  };
  const empty = !merged.transactionIds.length && !merged.citations.length && !merged.offerSampleReceipt && !merged.sourceUrl;
  return empty ? [] : [merged];
}
export function answerText(a, state = {}) {
  const rows = new Map((state.transactions || []).map((t) => [t.id, t]));
  const files = new Map((state.documents || []).map((d) => [d.id, d.name]));
  const sections = answerSources(a).map((s) => {
    const citations = (s.transactionIds || []).flatMap((id) => {
      const t = rows.get(id);
      if (!t) return [];
      const labels = (t.badges || [])
        .map((b) => (typeof b === "string" ? b : b.label))
        .filter(Boolean);
      const sources = [
        { documentId: t.documentId, locator: t.locator },
        ...(t.evidence || []),
      ].filter((e) => e.documentId);
      const unique = new Set(
        sources.map((e) =>
          [files.get(e.documentId) || "Source record", e.locator]
            .filter(Boolean)
            .join(" · "),
        ),
      );
      return [
        [
          day(t.date, true),
          t.name,
          labels.join(", "),
          Array.from(unique).join(" / "),
        ]
          .filter(Boolean)
          .join(" · "),
      ];
    });
    const documents = (s.citations || []).map((source) =>
      [files.get(source.documentId) || source.label || "Source record", source.locator]
        .filter(Boolean).join(" · "),
    );
    return [...(a.blocks?.length ? [] : [s.title, s.text]), ...citations, ...documents].filter(Boolean).join("\n");
  });
  return masked(
    [a.question, sections.length && !a.blocks?.length ? "" : a.summary,
      listItems(a).map((item) => [item.group, item.title, item.detail, item.next].filter(Boolean).join(" · ")).join("\n"),
      ...sections, a.coverage?.notice]
      .filter(Boolean)
      .join("\n\n"),
  );
}
// A new answer types itself in. The whole text is laid out from the start, so nothing jumps.
function Typed({ text = "", live }) {
  const motion = useMotionAllowed();
  const [shown, setShown] = useState(0);
  useEffect(() => {
    if (!live || !motion) return;
    setShown(0);
    const step = Math.max(2, Math.ceil(text.length / 60));
    const timer = setInterval(() => {
      setShown((n) => {
        if (n + step >= text.length) clearInterval(timer);
        return n + step;
      });
    }, 25);
    return () => clearInterval(timer);
  }, [text, live, motion]);
  if (!live || !motion || shown >= text.length) return <T color={C.text}>{text}</T>;
  return (
    <T color={C.text}>
      {text.slice(0, shown)}
      <T color="transparent">{text.slice(shown)}</T>
    </T>
  );
}
function Step({ text, running }) {
  return (
    <View style={{ ...row, gap: 8 }}>
      <View style={{ width: 16, alignItems: "center" }}>
        {running ? <ActivityIndicator size="small" color={C.accent} /> : <Icon name="check" size={13} color={C.accent} />}
      </View>
      <T size={13} color={running ? C.ink : C.muted} style={{ flex: 1 }}>{text}</T>
    </View>
  );
}
// The question being answered, with what Tavomi is looking at as it goes.
export function chatScopeLabel(ids) {
  const count = ids?.length || 0;
  return count ? `${count} selected transaction${count === 1 ? "" : "s"}` : "All workspace records";
}

export function PendingTurn({ progress, failure, onRetry, busy }) {
  const steps = progress?.steps?.length ? progress.steps : [progress?.message];
  return (
    <View testID={progress ? "question-progress" : "question-failure"} accessibilityLiveRegion="polite" style={[box, { padding: 19, gap: 11 }]}>
      <View style={{ ...row, gap: 9 }}>
        <Tile icon="chat" size={32} />
        <Kicker>{progress ? "WORKING" : "ANSWER UNAVAILABLE"}</Kicker>
      </View>
      <T size={20} weight="600" style={{ letterSpacing: -0.4 }}>{progress?.question ?? failure.payload.question}</T>
      {(progress?.selectedIds ?? failure?.payload.selectedIds)?.length > 0 && <Tag label={chatScopeLabel(progress?.selectedIds ?? failure?.payload.selectedIds)} />}
      {progress ? steps.map((step, i) => (
        <Step key={i} text={step} running={i === steps.length - 1} />
      )) : (
        <>
          <T color={C.muted}>{failure.message}</T>
          <View style={wrap}><Button small label="Retry" disabled={busy} onPress={onRetry} /></View>
        </>
      )}
    </View>
  );
}
export function AgentTurn({ run, busy, onControl, onDetail }) {
  const pending = ['queued', 'running', 'retry_scheduled', 'waiting_for_user', 'waiting_for_approval'].includes(run.status);
  const interaction = run.interaction;
  const approval = run.status === 'waiting_for_approval' && interaction;
  const clarify = run.status === 'waiting_for_user' && interaction;
  const activity = [...new Map(run.events.map(item => [item.activity, item])).values()]
    .sort((a, b) => a.sequence - b.sequence).slice(-5);
  const message = run.offline ? 'Connection interrupted. Your question is saved.' : run.detail;
  return (
    <View testID="agent-run" accessibilityLiveRegion="polite" style={[box, { padding: 19, gap: 10 }]}>
      <Kicker>{approval ? 'APPROVAL NEEDED' : clarify ? 'NEEDS YOUR ANSWER' : pending ? 'WORKING' : run.status.toUpperCase()}</Kicker>
      <T size={20} weight="600">{run.question}</T>
      {run.selectedIds?.length > 0 && <Tag label={chatScopeLabel(run.selectedIds)} />}
      {!!message && <T color={C.muted}>{message}</T>}
      {pending && !approval && !clarify && (activity.length ? activity.map((item, index) => (
        <Step key={item.sequence} text={item.activity} running={index === activity.length - 1} />
      )) : <Step text="Waiting to check your records" running />)}
      {clarify && <T>{interaction.text} Reply in the question box below.</T>}
      {approval && <View style={{ gap: 8 }}>
        <T weight="600">{interaction.type === 'note' ? 'Save this visit note' : 'Change the family category to ' + interaction.category}</T>
        {interaction.type === 'note' ? <><T weight="600">{interaction.title}</T><T>{interaction.text}</T></>
          : interaction.payments.map(payment => <T key={payment.id}>{payment.name} · {payment.date} · {currency(payment.amountPaise)}</T>)}
        <View style={wrap}>
          <Button small kind="primary" label="Allow" disabled={busy} onPress={() => onControl('reply', { interactionId: interaction.id, approved: true })} />
          <Button small label="Not now" disabled={busy} onPress={() => onControl('reply', { interactionId: interaction.id, approved: false })} />
        </View>
      </View>}
      <View style={wrap}>
        {pending && <Button small label="Stop" disabled={busy} onPress={() => onControl('stop')} />}
        {['queued','running','retry_scheduled'].includes(run.status) && <Button small label="Add a detail" disabled={busy} onPress={onDetail} />}
        {!pending && <Button small label="Retry" disabled={busy} onPress={() => onControl('retry')} />}
      </View>
    </View>
  );
}
function AnswerCoverage({ coverage, documents, onFile }) {
  const files = new Map(documents.map(doc => [doc.id, doc]));
  const checked = coverage.checkedDocumentIds.map(id => files.get(id)?.name).filter(Boolean);
  return (
    <View testID="answer-coverage" style={[box, { padding: 12, gap: 7, backgroundColor: C.pale }]}>
      <T weight="600">Record coverage</T>
      <T size={13} color={C.muted}>{coverage.notice}</T>
      <T size={13}>{checked.length ? "Records checked · " + checked.join(", ") : "No readable source files to list for this answer."}</T>
      {coverage.incomplete.map(({ documentId, status, locations }) => {
        const file = files.get(documentId);
        const name = file?.name || "Source record";
        const detail = locations.length ? "Needs a clearer copy · " + locations.join(", ")
          : status === "pending" ? "Still processing"
          : status === "partial" ? "Only partly indexed" : "Needs review";
        return (
          <View key={documentId} style={{ gap: 2 }}>
            <T size={13}>{name} · {detail}</T>
            {file && status !== "pending" && (
              <Button small kind="quiet" label={"Open " + name} style={{ alignSelf: "flex-start" }}
                onPress={() => onFile(documentId, locations[0])} />
            )}
          </View>
        );
      })}
    </View>
  );
}
function Trail({ steps }) {
  const [open, setOpen] = useState(false);
  return (
    <View style={{ gap: 7 }}>
      <Hit
        label={(open ? "Hide" : "Show") + " how Tavomi found this"}
        onPress={() => setOpen(!open)}
        style={{ ...row, alignSelf: "flex-start", gap: 5, paddingVertical: 4 }}
      >
        <Icon name="search" size={14} />
        <T color={C.accent} size={12} weight="600">How Tavomi found this · {steps.length} steps</T>
        <Icon name={open ? "down" : "right"} size={12} />
      </Hit>
      {open && steps.map((step, i) => <Step key={i} text={step} />)}
    </View>
  );
}

export function Answer({
  answer: a,
  state,
  onRow,
  act,
  applyProposal,
  busy,
  notify,
  onDelete,
  onRead,
  stopSpeech,
  reading,
  preparingVoice,
  onNote,
  onFile,
  onRefresh,
  addSampleReceipt,
  live,
}) {
  const [expanded, setExpanded] = useState({}),
    [split, setSplit] = useState(null);
  const [more, setMore] = useState(false);
  const rows = state.transactions || [],
    sections = a.sections || [],
    index = new Map(rows.map((t) => [t.id, t]));
  const matches = Array.from(
    new Set(sections.flatMap((s) => s.transactionIds || [])),
  )
    .map((id) => index.get(id))
    .filter(Boolean);
  const byMonth = /month[- ]by[- ]month|by month|monthly breakdown|மாத வாரியாக|மாதவாரி|महीनेवार|महीने के हिसाब/iu.test(a.question);
  const chartKey = (t) => byMonth ? monthLabel(t.date?.slice(0,7)) : purpose(t);
  const parts = Object.entries(
    matches
      .filter(isSpending)
      .reduce((group, t) => {
        const k = chartKey(t);
        group[k] = (group[k] || 0) + Math.abs(t.amountPaise);
        return group;
      }, {}),
  )
    .map(([key, value]) => ({ key, label: key, value }))
    .filter((p) => p.value > 0);
  const selectedChart = matches.filter(
    (t) => isSpending(t) && chartKey(t) === split,
  );
  const dates = matches
    .map((t) => t.date)
    .filter(Boolean)
    .sort();
  const splitRequested =
    /split|breakdown|chart|பிரிவு|பிரித்து|பிரிப்ப|बँटवारा|विभाजन|हिसाब|चार्ट/i.test(
      a.question,
    ) || !!a.chart || byMonth;
  const guides = Array.isArray(a.guides) ? a.guides : a.guide ? [a.guide] : [];
  const checked = !!a.blocks?.length; // a verified answer: the sections below become its sources
  const trail = !!a.steps?.length && <Trail steps={a.steps} />;
  return (
    <View style={[box, { padding: 19, gap: 15 }]}>
      <View style={{ ...row, gap: 9 }}>
        <Tile icon="chat" size={32} />
        <Kicker>ANSWER</Kicker>
        <View style={{ flex: 1 }} />
        <T size={11} color={C.muted}>
          {day(a.createdAt, true)}
        </T>
      </View>
      <T size={checked ? 14 : 20} weight={checked ? "400" : "600"} color={checked ? C.muted : undefined} style={{ letterSpacing: -0.4 }}>
        {a.question}
      </T>
      {a.selectedIds?.length > 0 && <Tag label={chatScopeLabel(a.selectedIds)} />}
      {checked && <AnswerBlocks blocks={a.blocks} followUps={a.followUps} onAsk={onRefresh} onFile={onFile} busy={busy} />}
      {a.generalGuidance && <><Tag label="General guidance" /><T>{a.summary}</T></>}
      {a.updated && <Tag label="Updated with new evidence" />}
      {a.needsReview && <Tag label="Review with new evidence" />}
      {a.needsReview && <Button kind="quiet" small label="Check again" disabled={busy} onPress={() => onRefresh(a.question)} />}
      {a.coverage && <AnswerCoverage coverage={a.coverage} documents={state.documents || []} onFile={onFile} />}
      {!!a.changeNote && <T color={C.text}>{a.changeNote}</T>}
      {index.has(a.changeIds?.[0]) && (
        <Button
          small
          kind="quiet"
          label="View payment"
          style={{ alignSelf: "flex-start" }}
          onPress={() => onRow(index.get(a.changeIds[0]))}
        />
      )}
      {!checked && trail}
      {!sections.length && a.summary && <Typed text={a.summary} live={live} />}
      {answerSources(a).map((s, i) => {
        const items = (s.transactionIds || [])
          .map((id) => index.get(id))
          .filter(Boolean);
        return (
          <View
            key={i}
            style={{
              gap: 8,
              borderTopWidth: 1,
              borderTopColor: C.line,
              paddingTop: 13,
            }}
          >
            <T size={checked ? 13 : 16} weight="600" color={checked ? C.muted : undefined}>
              {s.title}
            </T>
            {!checked && <Typed text={s.text} live={live} />}
            {a.generalGuidance && s.id && <Button small kind="quiet" disabled={busy}
              label={state.completedFirstSteps?.includes(s.id) ? 'Mark as open' : 'Mark complete'}
              selected={state.completedFirstSteps?.includes(s.id)}
              onPress={() => act('firstStep', { id: s.id, completed: !state.completedFirstSteps?.includes(s.id) })} />}
            {(s.citations || []).map((source, index) => (
              <Button key={index} kind="quiet" small style={{ alignSelf: "flex-start" }} label={["Open " + source.label, source.locator].filter(Boolean).join(" · ")}
                onPress={() => onFile(source.documentId, source.locator)} />
            ))}
            {s.offerSampleReceipt && state.isDemo && state.isSampleCase && (
              <Button
                small
                icon="plus"
                label="Add July demo receipt"
                disabled={busy}
                onPress={() => addSampleReceipt("july")}
                style={{ alignSelf: "flex-start" }}
              />
            )}
            {!!items.length && (
              <>
                <Hit
                  label={
                    (expanded[i] ? "Hide" : "Show") +
                    (checked ? " the payments behind this answer" : " " + s.title + " transactions")
                  }
                  onPress={() => setExpanded((p) => ({ ...p, [i]: !p[i] }))}
                  style={{
                    ...row,
                    alignSelf: "flex-start",
                    gap: 5,
                    paddingVertical: 4,
                  }}
                >
                  <Icon name="rows" size={15} />
                  <T color={C.accent} size={12} weight="600">
                    {expanded[i] ? "Hide" : "View"} {items.length} {checked ? "" : "matching "}
                    {checked ? (items.length === 1 ? "payment" : "payments") : items.length === 1 ? "transaction" : "transactions"}
                  </T>
                  <Icon name={expanded[i] ? "down" : "right"} size={12} />
                </Hit>
                {expanded[i] &&
                  items.map((t) => (
                    <TransactionRow key={t.id} item={t} onOpen={onRow} />
                  ))}
              </>
            )}
            {(s.sourceUrl || s.url) &&
              /^https:\/\//.test(s.sourceUrl || s.url) && (
                <Button
                  kind="quiet"
                  small
                  label="Open institution instructions"
                  onPress={() => Linking.openURL(s.sourceUrl || s.url)}
                />
              )}
          </View>
        );
      })}
      {checked && trail}
      {!checked && splitRequested && parts.length > 0 && (
        <View
          style={{
            borderTopWidth: 1,
            borderTopColor: C.line,
            paddingTop: 12,
            gap: 6,
          }}
        >
          <T weight="600">{byMonth ? "Matching debits by month" : "Matching debits by purpose"}</T>
          <T size={12} color={C.muted}>
            {day(dates[0], true)} – {day(dates[dates.length - 1], true)}
          </T>
          <Donut
            parts={parts}
            active={split}
            onPick={(v) => setSplit(split === v ? null : v)}
          />
          {split && (
            <T size={12} weight="600">
              Payments counted for {split}
            </T>
          )}
          {selectedChart.map((t) => (
            <TransactionRow key={t.id} item={t} onOpen={onRow} />
          ))}
        </View>
      )}
      {a.proposedAction?.type === "categorize" &&
        !!a.proposedAction.ids?.length && (
          <View style={wrap}>
            <Button
              small
              icon="check"
              label="Apply family category"
              disabled={busy}
              onPress={() => applyProposal(a.proposedAction)}
            />
          </View>
        )}
      {guides.map((g, i) => (
        <View key={i} style={{ gap: 5 }}>
          <T weight="600">{g.title || g.contact || g.institution}</T>
          <T>{g.text || g.instructions}</T>
          {g.url && /^https:\/\//.test(g.url) && (
            <Button
              small
              label="Open official guidance"
              onPress={() => Linking.openURL(g.url)}
            />
          )}
        </View>
      ))}
      <View
        style={{
          ...wrap,
          borderTopWidth: 1,
          borderTopColor: C.line,
          paddingTop: 12,
        }}
      >
        <Button
          small
          icon={reading ? "stop" : "volume"}
          label={preparingVoice ? "Preparing voice…" : reading ? "Stop reading" : "Read aloud"}
          onPress={reading ? stopSpeech : () => onRead(a)}
        />
        <Hit label="More answer actions" accessibilityState={{ expanded: more }}
          onPress={() => setMore(!more)} style={{ ...row, gap: 5, paddingHorizontal: 8, minHeight: 32 }}>
          <T size={13} weight="600" color={C.accent}>More</T>
          <Icon name={more ? "down" : "right"} size={13} color={C.accent} />
        </Hit>
      </View>
      {more && (
        <View style={wrap}>
          {[[1, "like", "Helpful"], [-1, "unlike", "Unhelpful"]].map(([v, icon, label]) => (
            <Button key={label} icon={icon} small selected={a.rating === v} label={label}
              onPress={() => act("rate", { answerId: a.id, rating: a.rating === v ? 0 : v })} />
          ))}
          <Button icon="copy" label="Copy" small onPress={() => notify(answerText(a, state))} />
          <Button icon="volume" label="Listen slower" small onPress={() => onRead(a, 0.78)} />
          <Button icon="note" label="Make visit note" small onPress={() => onNote(a)} />
          <Button icon="trash" label="Delete" kind="quiet" small onPress={() => onDelete(a)} />
        </View>
      )}
    </View>
  );
}
// Answers saved before chats existed each form their own.
export const chatOf = (answer) => answer.chatId || answer.id;

export function Chats({ state, drafts, openChat }) {
  const [q, setQ] = useState("");
  const chats = new Map();
  for (const a of state.answers || []) {
    const id = chatOf(a);
    chats.set(id, [...(chats.get(id) || []), a]);
  }
  for (const [key, entry] of Object.entries(drafts)) {
    if (!key.startsWith("chat:") || !entry.text?.trim() || isUrgent(entry.text) || wantsSupport(entry.text)) continue;
    const id = key.slice(5);
    if (!chats.has(id)) chats.set(id, [{ question: masked(entry.text) }]);
  }
  const latest = turns => turns[turns.length - 1].createdAt || "";
  const list = [...chats]
    .filter(([, turns]) => turns.some((a) => a.question?.toLowerCase().includes(q.toLowerCase())))
    .sort(([, a], [, b]) => latest(b).localeCompare(latest(a)));
  return (
    <Panel title="Your chats">
      <TourControl screen="Chats">
        <TextInput
          accessibilityLabel="Find a chat"
          placeholder="Search your questions"
          placeholderTextColor={C.muted}
          value={q}
          onChangeText={setQ}
          style={field}
        />
      </TourControl>
      {list.length ? (
        list.map(([id, turns]) => (
          <Hit
            label={"Open chat " + turns[0].question}
            onPress={() => openChat(id === "new" ? null : id)}
            key={id}
            style={{
              ...row,
              gap: 10,
              paddingVertical: 13,
              borderBottomColor: C.line,
              borderBottomWidth: 1,
            }}
          >
            <Tile icon="chat" size={34} />
            <View style={{ flex: 1, gap: 4 }}>
              <T weight="600">{turns[0].question}</T>
              <T size={12} color={C.muted}>
                {latest(turns) ? `${day(latest(turns), true)} · ${turns.length} ${turns.length === 1 ? "question" : "questions"}` : "Draft"}
                {latest(turns) && drafts["chat:" + id]?.text?.trim() ? " · Draft" : ""}
                {turns.some((a) => a.updated) ? " · Updated with new evidence" : ""}
              </T>
            </View>
            <Icon name="right" size={15} />
          </Hit>
        ))
      ) : (
        <Empty
          title={q ? "No matching chats" : "Your chats will appear here"}
          body={
            q
              ? "Try another phrase."
              : "Ask Tavomi a financial question. The chat and its source links are saved."
          }
          icon="chat"
        />
      )}
    </Panel>
  );
}
export function Notes({ state, edit, remove, preview }) {
  return (
    <Panel
      title="Your visit notes"
      action={
        <TourControl screen="Visit notes">
          <Button label="New note" small icon="plus" onPress={() => edit(null)} />
        </TourControl>
      }
    >
      {state.notes?.length ? (
        state.notes.map((n) => (
          <View
            key={n.id}
            style={{
              gap: 8,
              borderTopColor: C.line,
              borderTopWidth: 1,
              paddingVertical: 13,
            }}
          >
            <T size={17} weight="600">
              {n.title}
            </T>
            <Tag label={(n.status || "open").replace(/^./, letter => letter.toUpperCase())} tone="neutral" />
            <T color={C.muted} numberOfLines={3}>
              {n.text}
            </T>
            <View style={wrap}>
              <Button small icon="edit" label="Edit" onPress={() => edit(n)} />
              <Button
                small
                icon="file"
                label="Preview export"
                onPress={() => preview(n)}
              />
              <Button
                small
                kind="quiet"
                icon="trash"
                label="Delete"
                onPress={() => remove(n)}
              />
            </View>
          </View>
        ))
      ) : (
        <Empty
          title="Prepare a visit note"
          body="Collect the questions and records you want to take to the bank, insurer or jeweller."
          icon="note"
        />
      )}
    </Panel>
  );
}
export function NoteEditor({ note, onSave }) {
  const [title, setTitle] = useState(note?.title || ""),
    [body, setBody] = useState(note?.text || ""),
    [status, setStatus] = useState(note?.status || "open");
  return (
    <View style={{ gap: 11 }}>
      <T size={12} weight="600">
        Note title
      </T>
      <TextInput
        accessibilityLabel="Note title"
        value={title}
        onChangeText={setTitle}
        placeholder="Visit to the jeweller"
        placeholderTextColor={C.muted}
        style={field}
      />
      <T size={12} weight="600">
        Questions and records to take
      </T>
      <TextInput
        accessibilityLabel="Visit note text"
        multiline
        value={body}
        onChangeText={setBody}
        style={[field, { minHeight: 130, textAlignVertical: "top" }]}
      />
      <T size={12} weight="600">
        Progress
      </T>
      <View style={wrap}>
        {["open", "contacted", "submitted"].map((s) => (
          <Button
            key={s}
            label={s[0].toUpperCase() + s.slice(1)}
            small
            selected={status === s}
            onPress={() => setStatus(s)}
          />
        ))}
      </View>
      <Button
        kind="primary"
        icon="save"
        label="Save note"
        disabled={!title.trim() || !body.trim()}
        onPress={() =>
          onSave({
            ...note,
            title: masked(title.trim()),
            text: masked(body.trim()),
            status,
          })
        }
      />
    </View>
  );
}
export function ExportPreview({ note, state, exportText, onDone }) {
  const [recipient, setRecipient] = useState(""),
    [selected, setSelected] = useState([]),
    [include, setInclude] = useState(true);
  const docs = (state.documents || []).filter((d) => selected.includes(d.id));
  const [letter, setLetter] = useState(null);
  const greetings = { en: "Dear team,\nPlease help us check these family records and confirm the next steps.",
    ta: "வணக்கம்,\nஇந்தக் குடும்ப ஆவணங்களைச் சரிபார்த்து, அடுத்த படிகளைத் தெரிவிக்கவும்.",
    hi: "नमस्कार,\nकृपया इन पारिवारिक दस्तावेज़ों की जाँच करके अगले कदम बताएं।" };
  const text = masked(
    [
      note.title,
      letter && greetings[letter],
      recipient.trim() ? "Prepared for " + recipient.trim() : "",
      include ? note.text : "",
      docs.length
        ? "Document references\n" +
          docs
            .map((d) => "• " + d.name + (d.detail ? " — " + d.detail : ""))
            .join("\n")
        : "",
    ]
      .filter(Boolean)
      .join("\n\n"),
  );
  return (
    <View style={{ gap: 12 }}>
      <T color={C.muted}>
        Review the masked visit pack before printing or sharing it.
      </T>
      <View style={wrap}>{[["en", "English letter"], ["ta", "Tamil letter"], ["hi", "Hindi letter"]].map(([code,label]) =>
        <Button small key={code} label={label} selected={letter === code} onPress={() => setLetter(letter === code ? null : code)} />)}</View>
      <TextInput
        accessibilityLabel="Intended recipient"
        placeholder="Recipient or institution (optional)"
        placeholderTextColor={C.muted}
        value={recipient}
        onChangeText={setRecipient}
        style={field}
      />
      <View style={wrap}>
      {Platform.OS === "web" && <Button small label="Print or save as PDF" onPress={() => {
        const page = window.open("", "_blank");
        if (!page) return;
        page.opener = null;
        page.document.title = "Tavomi visit pack";
        const content = page.document.createElement("pre");
        content.style.cssText = "white-space:pre-wrap;font:15px system-ui;padding:20px";
        content.textContent = text;
        page.document.body.appendChild(content);
        page.print();
      }} />}
      {Platform.OS !== "web" && <Button small label="Share visit pack" onPress={() => { void Share.share({ title:"Tavomi visit pack", message:text }).catch(() => {}); }} />}
      <Button
        label="Include note text"
        small
        icon={include ? "check" : "note"}
        selected={include}
        onPress={() => setInclude(!include)}
      />
      </View>
      <T size={13} weight="600">
        Include document references
      </T>
      <View style={wrap}>
        {(state.documents || []).map((d) => (
          <Button
            small
            key={d.id}
            label={d.name}
            selected={selected.includes(d.id)}
            onPress={() =>
              setSelected(
                selected.includes(d.id)
                  ? selected.filter((x) => x !== d.id)
                  : [...selected, d.id],
              )
            }
          />
        ))}
      </View>
      <View
        style={{
          backgroundColor: C.pale,
          padding: 14,
          borderRadius: 10,
          gap: 8,
        }}
      >
        <Kicker>EXPORT PREVIEW</Kicker>
        <T selectable>{text}</T>
      </View>
      <Button
        kind="primary"
        icon="file"
        label="Download masked note"
        disabled={!include && !selected.length}
        onPress={async () => {
          if (await exportText(text, "Tavomi-visit-note.txt")) onDone();
        }}
      />
    </View>
  );
}
