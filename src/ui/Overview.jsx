import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  Keyboard,
  Platform,
  TextInput,
  View,
  useWindowDimensions,
} from "react-native";
import {
  Button,
  C,
  Hit,
  Icon,
  LedgerArt,
  LedgerBackdrop,
  T,
  box,
  row,
  wrap,
} from "./Design";
import {
  currency,
  day,
  DocumentRow,
  Empty,
  Panel,
  TransactionRow,
} from "./Records";
import { TourRing } from "./CaseTour";
import { VoiceStage } from "./VoiceStage";
import { overviewPhrases, transcriberName } from "../voice";

export const languages = { en: "English", ta: "தமிழ்", hi: "हिन्दी" };
function suggestedLanguage(question) {
  if ((question.match(/[\u0b80-\u0bff]/g) || []).length >= 3 || /\b(?:enna seiya|maasam maasam|ovvoru maasam)\b/i.test(question)) return "ta";
  if ((question.match(/[\u0900-\u097f]/g) || []).length >= 3 || /\b(?:har mahine|kya karu|paise bhejte)\b/i.test(question)) return "hi";
  return null;
}
function flowKeyboardHint() {
  const browser = Platform.OS === "web" ? globalThis.navigator : null;
  if (Platform.OS === "ios" || /iPhone|iPad|iPod/.test(browser?.userAgent || "") ||
      (browser?.platform === "MacIntel" && browser.maxTouchPoints > 1)) {
    return "Switch to the Wispr Flow keyboard and tap its microphone. Review your words here, then send.";
  }
  if (Platform.OS === "android" || /Android/i.test(browser?.userAgent || "")) {
    return "Tap the floating Wispr Flow bubble to dictate. Review your words here, then send.";
  }
  return "Use your Wispr Flow desktop shortcut to dictate into this field. Review your words here, then send.";
}
const examples = [
  ["gold", "Gold scheme", "Show me gold scheme payments"],
  ["arrows", "Recurring payments", "Show me recurring payments"],
  ["wallet", "Debt", "Show me debt repayments"],
];
// The fictional sample's story: find the unexplained payment, then whom to ask.
const sampleExamples = [
  ["file", "Needs a receipt", "Which payment needs a receipt?"],
  ["gold", "Jeweller payments", "Show the jeweller payments breakdown"],
  ["chat", "Whom to contact", "Whom should I contact about the gold scheme?"],
];
function QuestionShortcuts({ items, onAsk, disabled, onComposer = false }) {
  return (
    <View style={{ ...wrap, columnGap: 8, rowGap: 0, marginTop: onComposer ? 8 : 0 }}>
      {items.map(([icon, label, prompt]) => (
        <Hit key={label} label={"Ask about " + label} onPress={() => onAsk(prompt)} disabled={disabled}
          style={{ minHeight: 48, maxWidth: "100%", justifyContent: "center", borderRadius: 16 }}>
          <View style={{ ...row, gap: 7, paddingHorizontal: 12, paddingVertical: 6,
            backgroundColor: C.white, borderWidth: 1, borderColor: "#dcd9ef", borderRadius: 16 }}>
            <Icon name={icon} size={15} color={C.accent} />
            <T size={13} weight="600" color={C.text} style={{ flexShrink: 1 }}>{label}</T>
          </View>
        </Hit>
      ))}
    </View>
  );
}
function RecordingTime() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const start = Date.now();
    const id = setInterval(
      () => setSeconds(Math.floor((Date.now() - start) / 1000)),
      1000,
    );
    return () => clearInterval(id);
  }, []);
  return (
    <View
      aria-hidden
      importantForAccessibility="no-hide-descendants"
      style={{ ...row, gap: 5, paddingTop: 2 }}
    >
      <View
        style={{
          width: 6,
          height: 6,
          borderRadius: 3,
          backgroundColor: C.accent,
        }}
      />
      <T
        size={12}
        weight="600"
        color={C.accent}
        style={{ fontVariant: ["tabular-nums"] }}
      >
        {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")}
      </T>
    </View>
  );
}
function QuestionEditor({
  input,
  question,
  setQuestion,
  send,
  disabled,
  canSend,
  wide,
  toolbar,
  placeholder = "Type your question…",
}) {
  const [height, setHeight] = useState(44);
  const [focused, setFocused] = useState(false);
  useLayoutEffect(() => {
    if (disabled) input.current?.blur();
  }, [disabled, input]);
  useLayoutEffect(() => {
    const node = input.current;
    if (Platform.OS !== "web" || !node?.style) return;
    node.style.height = "auto";
    const measured = Math.min(138, Math.max(44, node.scrollHeight));
    node.style.height = measured + "px";
    setHeight(measured);
  }, [input, question, wide]);
  const field = (
      <TextInput
        ref={input}
        accessibilityLabel="Your question or editable voice transcript"
        accessibilityState={{ disabled }}
        multiline
        editable={!disabled}
        {...(Platform.OS === "web" && disabled ? { "aria-disabled": true, tabIndex: -1 } : {})}
        numberOfLines={1}
        value={question}
        onChangeText={setQuestion}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        placeholder={placeholder}
        placeholderTextColor="#66718a"
        selectionColor={C.accent}
        underlineColorAndroid="transparent"
        onContentSizeChange={
          Platform.OS === "web"
            ? undefined
            : (e) =>
                setHeight(
                  Math.min(138, Math.max(44, e.nativeEvent.contentSize.height)),
                )
        }
        onKeyPress={(e) => {
          if (
            Platform.OS === "web" &&
            e.nativeEvent.key === "Enter" &&
            !e.nativeEvent.shiftKey &&
            !e.nativeEvent.isComposing &&
            e.nativeEvent.keyCode !== 229
          ) {
            e.preventDefault?.();
            if (canSend) send();
          }
        }}
        style={{
          ...(toolbar ? { width: "100%" } : { flex: 1 }),
          minWidth: 0,
          height,
          paddingHorizontal: toolbar ? 4 : 8,
          paddingVertical: 10,
          fontSize: 16,
          lineHeight: 24,
          textAlignVertical: "top",
          color: disabled ? C.muted : C.ink,
          ...(Platform.OS === "web" ? {
            outlineStyle: "none",
            ...(disabled ? { caretColor: "transparent", pointerEvents: "none" } : {}),
          } : {}),
        }}
      />
  );
  const sendButton = (
      <Hit
        label="Send question"
        onPress={send}
        disabled={!canSend}
        style={{
          width: 44,
          height: 44,
          borderRadius: toolbar ? 22 : 12,
          backgroundColor: canSend ? C.accent : "#dedfeb",
          alignItems: "center",
          justifyContent: "center",
        }}
      >
        <Icon
          name="up"
          color={canSend ? C.white : C.muted}
          size={19}
          weight={2}
        />
      </Hit>
  );
  return (
    <View style={[
      {
        borderWidth: 1,
        borderColor: disabled ? C.line : focused ? C.accent : (toolbar ? "#cbcfe7" : "#cbc8de"),
        borderRadius: 15,
        backgroundColor: disabled ? "#eef1f6" : C.white,
      },
      toolbar
        ? { paddingHorizontal: wide ? 15 : 10, paddingTop: 8, paddingBottom: 10, gap: 4,
            boxShadow: "0 3px 9px rgba(36, 42, 87, 0.06)" }
        : { ...row, alignItems: "flex-end", gap: 8, padding: 6, borderRadius: 14 },
    ]}>
      {field}
      {toolbar ? <View style={{ ...row, gap: 4 }}>
        <View style={{ ...wrap, flex: 1, minWidth: 0, gap: 4 }}>{toolbar}</View>
        {sendButton}
      </View> : sendButton}
    </View>
  );
}

export function Composer({
  question,
  setQuestion,
  onAsk,
  voice,
  voiceProvider,
  onVoice,
  onPrepareExternalVoice,
  language,
  chooseLanguage,
  setLanguage,
  busy,
  wide,
  medium,
  compact = false,
  hasRecords = true,
  recordCategories,
  isSample = false,
  waitingForAnswer = false,
}) {
  const shortcuts = isSample ? sampleExamples : examples.filter(([icon]) =>
    icon === "arrows" || !recordCategories || recordCategories.includes(icon === "wallet" ? "debt" : "gold"));
  const input = useRef(null);
  const focusOnMount = useRef(false);
  const [typing, setTyping] = useState(false);
  const [showFlowHint, setShowFlowHint] = useState(false);
  const { fontScale, height } = useWindowDimensions();
  const phrase = (overviewPhrases[language] || overviewPhrases.en)[
    hasRecords ? "records" : "first"
  ];
  const across = wide && !medium && fontScale < 1.45;
  const occupied = voice.active || voice.transcribing || voice.starting;
  const disabled = busy || occupied;
  const suggested = suggestedLanguage(question);
  const languageHint = !disabled && suggested && suggested !== language && setLanguage && <Button small kind="quiet"
    label={"Answer in " + languages[suggested]} onPress={() => setLanguage(suggested)} />;
  const short = height < 680;
  const transcriber = transcriberName(voiceProvider);
  const useInstalledFlow = !transcriber;
  const showEditor = compact || (!occupied && (typing || Boolean(question)));
  useEffect(() => {
    if (showEditor && focusOnMount.current) {
      focusOnMount.current = false;
      input.current?.focus();
    }
  }, [showEditor]);
  function typeQuestion() {
    if (input.current) input.current.focus();
    else {
      focusOnMount.current = true;
      setTyping(true);
    }
  }
  function toggleMic(event) {
    if (useInstalledFlow) {
      onPrepareExternalVoice();
      setShowFlowHint(true);
      typeQuestion();
      return;
    }
    input.current?.blur();
    Keyboard.dismiss();
    const activation = event?.nativeEvent || event;
    onVoice(Platform.OS === "web" && Boolean(activation?.key || activation?.detail === 0));
  }
  const canSend = Boolean(question.trim()) && !disabled;
  const editor = showEditor && (
    <QuestionEditor
      input={input}
      question={waitingForAnswer ? "" : question}
      setQuestion={setQuestion}
      disabled={disabled}
      placeholder={waitingForAnswer ? "Question in progress…" : undefined}
      canSend={canSend}
      send={() => {
        if (canSend) onAsk(question);
      }}
      wide={wide}
    />
  );
  const languageButton = (
    <Hit
      label="Choose conversation language"
      onPress={chooseLanguage}
      disabled={disabled}
      style={{
        ...row,
        minHeight: 44,
        gap: 6,
        paddingHorizontal: 6,
        borderRadius: 8,
      }}
    >
      <Icon name="globe" size={16} color={C.muted} />
      <T weight="600" size={13} color={C.text}>
        {languages[language] || "English"}
      </T>
      <Icon name="down" size={12} color={C.muted} />
    </Hit>
  );
  const listening = voice.active && (
    <View
      style={{
        ...row,
        flexWrap: "wrap",
        justifyContent: "center",
        gap: 6,
        maxWidth: "100%",
        paddingHorizontal: 8,
        marginBottom: 6,
      }}
    >
      <T accessibilityLiveRegion="polite" size={12} color={C.accent} style={{ flexShrink: 1, textAlign: "center" }}>
        {voice.status?.replace(/\.$/u, "") || "Listening"}
      </T>
      <RecordingTime />
      {voiceProvider === "browser" && (
        <T size={11} color={C.muted} style={{ width: "100%", textAlign: "center" }}>
          Your browser’s speech service processes this audio (Google in Chrome).
        </T>
      )}
    </View>
  );
  const unavailable = Platform.OS === "web"
    ? "Voice input isn’t set up in this version yet. Type your question, or dictate with the Wispr Flow app if it’s installed. "
    : "";
  const message = showFlowHint && useInstalledFlow
    ? unavailable + flowKeyboardHint()
    : voice.status === "Transcript ready." && question
      ? "Review your question, then send it." : voice.status;
  const feedback = !occupied && Boolean(message) && !message.startsWith("Listening") && (
      <T accessibilityLiveRegion="polite" color={C.muted} size={13}>
        {message}
      </T>
    );

  if (Platform.OS === "web" && !compact) {
    const sideArt = wide && fontScale < 1.45;
    const art = <LedgerArt width={sideArt ? (medium ? 222 : 354) : 88} />;
    const toolbar = <>
      <View style={{ flexShrink: 1, maxWidth: "100%" }}>
        {voice.active ? listening : <VoiceStage compact inline transcriber={transcriber} starting={voice.starting}
          transcribing={voice.transcribing} disabled={busy} onPress={toggleMic} />}
        <TourRing screen="Overview" radius={22} />
      </View>
      {languageButton}
    </>;
    return (
      <View testID="question-composer" style={{ backgroundColor: "#f6f5fc", borderRadius: 19, overflow: "hidden" }}>
        <LedgerBackdrop wide={sideArt} />
        {sideArt && <View pointerEvents="none" aria-hidden style={{
          position: "absolute", right: 10, top: 0, bottom: 0, width: "37%",
          alignItems: "center", justifyContent: "center",
        }}>{art}</View>}
        <View style={{ width: sideArt ? "66%" : "100%", paddingHorizontal: sideArt ? (medium ? 24 : 34) : 17,
          paddingTop: sideArt ? 29 : 16, paddingBottom: sideArt ? 24 : 17 }}>
          <View style={{ ...row, gap: 8 }}>
            <T display accessibilityRole="header" size={sideArt ? (medium ? 36 : 46) : 30}
              style={{ flex: 1, minWidth: 0, lineHeight: sideArt ? (medium ? 43 : 56) : 35, letterSpacing: -1.65 }}>
              What would you like to trace?
            </T>
            {!sideArt && <View pointerEvents="none" aria-hidden>{art}</View>}
          </View>
          <T size={14} color={C.text} style={{ marginTop: 10, marginBottom: sideArt ? 23 : 13 }}>
            Ask a question about your family’s financial records.{transcriber ? ` ${transcriber} transcribes your audio.` : ""}
          </T>
          <QuestionEditor input={input} question={question} setQuestion={setQuestion} disabled={disabled}
            canSend={canSend} send={() => { if (canSend) onAsk(question); }} wide={wide} toolbar={toolbar} />
          {feedback && <View style={{ marginTop: 8 }}>{feedback}</View>}
          {languageHint}
          {hasRecords && <QuestionShortcuts items={shortcuts} onAsk={onAsk} disabled={disabled} onComposer />}
        </View>
      </View>
    );
  }

  if (compact) {
    return (
      <View
        testID="question-composer"
        style={[box, { padding: short ? 7 : 14, gap: short ? 3 : 8, backgroundColor: C.pale }]}
      >
        {editor}
        <View
          style={{ ...row, justifyContent: "space-between", flexWrap: "wrap" }}
        >
          {voice.active ? (
            listening
          ) : (
            <VoiceStage
              compact
              transcriber={transcriber}
              starting={voice.starting}
              transcribing={voice.transcribing}
              disabled={busy}
              onPress={toggleMic}
            />
          )}
          {languageButton}
        </View>
        {!!transcriber && !occupied && !short && <T size={12} color={C.muted}>{transcriber} transcribes your audio.</T>}
        {languageHint}
        {feedback}
      </View>
    );
  }

  return (
    <View testID="question-composer" style={{ gap: hasRecords ? 10 : 0 }}>
      <View
        style={{
          borderRadius: 22,
          borderWidth: 1,
          borderColor: "#e0dcef",
          backgroundColor: "#f6f4fd",
        }}
      >
        <View
          style={{
            flexDirection: across ? "row" : "column",
            alignItems: "center",
            paddingTop: across ? 30 : 24,
            paddingBottom: across ? 16 : 4,
          }}
        >
          <View
            style={{
              flex: across ? 1 : undefined,
              alignItems: across ? "flex-start" : "center",
              paddingHorizontal: across ? 32 : 18,
              gap: 7,
            }}
          >
            <T
              display
              accessibilityRole="header"
              size={across ? 47 : 34}
              style={{
                color: "#231d44",
                letterSpacing: across ? -1.6 : -1.1,
                lineHeight: across ? 51 : 39,
                textAlign: across ? "left" : "center",
                maxWidth: across ? 360 : 340,
              }}
            >
              {"Ask in your\n"}
              <T
                display
                size={across ? 47 : 34}
                color="#544097"
                style={{
                  fontStyle: "italic",
                  letterSpacing: across ? -1.6 : -1.1,
                  lineHeight: across ? 51 : 39,
                }}
              >
                own words.
              </T>
            </T>
            <T
              size={wide ? 15 : 14}
              color="#55516e"
              style={{
                maxWidth: across ? 330 : 285,
                textAlign: across ? "left" : "center",
              }}
            >
              Speak in Tamil, Hindi or English.
              {transcriber ? ` ${transcriber} transcribes your audio.` : ""}
            </T>
          </View>
          <View
            style={{
              flex: across ? 1.15 : undefined,
              width: across ? undefined : "100%",
              minWidth: 0,
              marginTop: across ? 0 : 8,
              position: "relative",
            }}
          >
            <View
              style={{
                minHeight: 78,
                paddingHorizontal: 12,
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              {voice.active ? (
                listening
              ) : (
                <VoiceStage
                  transcriber={transcriber}
                  starting={voice.starting}
                  transcribing={voice.transcribing}
                  disabled={busy}
                  onPress={toggleMic}
                />
              )}
              <TourRing screen="Overview" radius={18} />
            </View>
            {!occupied && !showEditor && !feedback && (
              <T
                size={wide ? 14 : 13}
                color="#504764"
                style={{
                  textAlign: "center",
                  marginTop: 0,
                  paddingHorizontal: across ? 32 : 14,
                  paddingBottom: across ? 0 : 10,
                }}
              >
                {hasRecords ? "Try asking" : "Start by saying"}{" "}
                <T size={wide ? 14 : 13} weight="600" color="#40325f">
                  “{phrase}”
                </T>
              </T>
            )}
          </View>
        </View>
        {(feedback || editor) && (
          <View
            style={{
              gap: 7,
              paddingHorizontal: wide ? 24 : 14,
              paddingBottom: 12,
            }}
          >
            {feedback}
            {editor}
          </View>
        )}
        <View
          style={{
            ...row,
            flexWrap: "wrap",
            justifyContent: "space-between",
            alignItems: "center",
            paddingHorizontal: wide ? 22 : 12,
            paddingVertical: 2,
            borderTopWidth: 1,
            borderTopColor: "#e2dff0",
            borderBottomLeftRadius: 22,
            borderBottomRightRadius: 22,
            backgroundColor: "#fbfaff",
          }}
        >
          <Hit
            label="Type a question"
            onPress={typeQuestion}
            disabled={disabled}
            style={{
              ...row,
              minHeight: 44,
              paddingHorizontal: 5,
              gap: 8,
              borderRadius: 8,
            }}
          >
            <Icon name="keyboard" color={C.muted} size={17} />
            <T color={C.text} weight="600" size={13}>
              Type a question
            </T>
          </Hit>
          {languageButton}
        </View>
      </View>
      {hasRecords && (
        <QuestionShortcuts items={shortcuts.slice(0, wide ? 3 : 2)} onAsk={onAsk} disabled={disabled} />
      )}
    </View>
  );
}

function FirstDocument({ onUpload, hasAnswers, onAnswers, wide, isDemo }) {
  return (
    <View style={{ gap: 8 }}>
      <Hit
        label="Add your first document"
        onPress={onUpload}
        style={[box, { ...row, padding: wide ? 20 : 14, gap: wide ? 16 : 10 }]}
      >
        <View
          aria-hidden
          importantForAccessibility="no-hide-descendants"
          style={{
            alignItems: "center",
            justifyContent: "center",
            width: wide ? 90 : 63,
            height: wide ? 78 : 63,
            borderRadius: 12,
            backgroundColor: "#f5f3fc",
            overflow: "hidden",
          }}
        >
          <LedgerArt width={wide ? 93 : 69} />
        </View>
        <View style={{ flex: 1, gap: 4 }}>
          <T
            size={wide ? 19 : 16}
            weight="600"
            style={{ letterSpacing: -0.35 }}
          >
            Add your first document
          </T>
          <T color={C.muted} size={13}>
            {isDemo
              ? "Choose a fictional statement or receipt."
              : "Choose a statement or receipt you’re authorised to use."}
          </T>
        </View>
        <Icon name="right" size={17} color={C.muted} />
      </Hit>
      {hasAnswers && (
        <Button
          label="Open chats"
          icon="chat"
          onPress={onAnswers}
          style={{ alignSelf: "flex-start" }}
        />
      )}
    </View>
  );
}

function ReviewPayment({ item, onOpen, wide }) {
  if (!item) return null;
  const conflict = item.status === "conflict";
  const date = day(item.date, true);
  const direction = item.direction === "debit" ? "Debit" : item.direction === "credit" ? "Credit" : "";
  const inset = wide ? 20 : 16;
  return (
    <View style={[box, { borderColor: "#d9d5ed", borderRadius: 16 }]}>
      <View style={{ padding: inset, gap: 12 }}>
        <View style={{ ...wrap, justifyContent: "space-between", columnGap: 12, rowGap: 6 }}>
          <View style={{ ...row, gap: 6, maxWidth: "100%", paddingHorizontal: 9, paddingVertical: 4,
            borderRadius: 7, backgroundColor: conflict ? "#fbe8df" : "#fff2d5" }}>
            <Icon name={conflict ? "info" : "clock"} size={14} color="#805019" />
            <T size={12} weight="600" color="#714511" style={{ flexShrink: 1 }}>
              {conflict ? "Conflicting evidence" : "Payment to check"}
            </T>
          </View>
          {!!date && <T size={12} color={C.muted}>{date}</T>}
        </View>
        <View style={{ ...wrap, alignItems: "flex-start", gap: 12 }}>
          <T accessibilityRole="header" size={wide ? 22 : 20} weight="600"
            style={{ flexGrow: 1, flexShrink: 1, flexBasis: 142, letterSpacing: -0.5 }}>
            {item.name || "Unnamed payment"}
          </T>
          <View style={{ maxWidth: "100%", alignItems: "flex-end" }}>
            <T size={wide ? 23 : 21} weight="600" style={{ fontVariant: ["tabular-nums"], letterSpacing: -0.5 }}>
              {currency(Math.abs(item.amountPaise))}
            </T>
            {!!direction && <T size={12} color={C.muted}>{direction}</T>}
          </View>
        </View>
        <T size={14} color={C.text} style={{ maxWidth: 520 }}>
          {conflict
            ? "The records give different explanations for this payment."
            : "The statement shows a payment. Its purpose still needs confirmation."}
        </T>
      </View>
      <Hit label="Review payment evidence" onPress={() => onOpen(item)}
        style={{ ...row, minHeight: 50, paddingHorizontal: inset, paddingVertical: 8, gap: 12,
          borderTopWidth: 1, borderTopColor: "#e7e4f4", backgroundColor: "#f6f5fd",
          borderBottomLeftRadius: 15, borderBottomRightRadius: 15 }}>
        <T size={14} color="#4437af" weight="600" style={{ flex: 1 }}>Review payment evidence</T>
        <View aria-hidden style={{ backgroundColor: "#e6e2fa", alignItems: "center",
          justifyContent: "center", width: 28, height: 28, borderRadius: 14 }}>
          <Icon name="arrow" size={16} color="#4437af" />
        </View>
      </Hit>
    </View>
  );
}

export function Overview({
  state,
  go,
  onFile,
  onRow,
  onUpload,
  onFirstSteps,
  wide,
  medium,
  composer,
}) {
  const docs = state.documents || [],
    txs = state.transactions || [],
    ans = state.answers || [];
  const { width, fontScale } = useWindowDimensions();
  const stats = [
    { icon: "folder", title: "Case documents", value: docs.length, go: "Documents" },
    { icon: "arrows", title: "Transactions", value: txs.length, go: "Transactions" },
    { icon: "chat", title: "Chats", value: new Set(ans.map((a) => a.chatId || a.id)).size, go: "Chats" },
  ];
  const effectiveWidth = width / Math.max(1, fontScale);
  const stackedStats = effectiveWidth < 335 || (effectiveWidth < 480 && stats.some(m => m.value >= 10000));
  const sorted = [...txs].sort((a, b) =>
    String(b.date).localeCompare(String(a.date)),
  );
  // The server picks the same payment its "needs a receipt" answer cites.
  const paymentToCheck =
    txs.find((t) => t.id === state.paymentToCheckId) ||
    sorted.find((t) => t.status === "conflict") ||
    sorted.find((t) => t.status === "possible");
  const sideBySide = wide && !medium;
  if (!docs.length && !txs.length) {
    return (
      <View style={{ gap: wide ? 19 : 15 }}>
        {composer}
        <View style={wrap}><Button small label="First steps" onPress={onFirstSteps} /></View>
        <FirstDocument
          wide={wide}
          isDemo={state.isDemo}
          onUpload={onUpload || (() => go("Documents"))}
          hasAnswers={ans.length > 0}
          onAnswers={() => go("Chats")}
        />
      </View>
    );
  }
  return (
    <View style={{ gap: wide ? 19 : 15 }}>
      {composer}
      <View style={wrap}><Button small label="Case guide" onPress={() => go("Case guide")} /></View>
      <View style={{ flexDirection: stackedStats ? "column" : "row", gap: wide ? 12 : 8 }}>
        {stats.map(m => (
          <Hit key={m.go} label={m.title + ", " + m.value} onPress={() => go(m.go)}
            style={[box, { flex: stackedStats ? undefined : 1, minWidth: 0, borderRadius: 12,
              backgroundColor: "#fafaff", borderColor: "#e1e0ee",
              paddingHorizontal: wide ? 18 : 11, paddingVertical: stackedStats ? 9 : 13,
              flexDirection: stackedStats ? "row" : "column", alignItems: stackedStats ? "center" : "stretch",
              minHeight: 48, gap: stackedStats ? 10 : 6 }]}>
            <View style={{ ...row, justifyContent: "space-between", gap: 4 }}>
              <T size={stackedStats ? 20 : wide ? 30 : 25} weight="600"
                style={{ letterSpacing: -0.7, lineHeight: stackedStats ? 26 : wide ? 35 : 31,
                  fontVariant: ["tabular-nums"], flexShrink: 1 }}>
                {m.value.toLocaleString("en-IN")}
              </T>
              {!stackedStats && <Icon name={m.icon} size={wide ? 20 : 16} color="#6b63aa" />}
            </View>
            <T size={wide || stackedStats ? 14 : 12} color={C.text} weight="500"
              style={stackedStats ? { flex: 1 } : null}>
              {m.go}
            </T>
            {stackedStats && <Icon name="right" size={15} color={C.faint} />}
          </Hit>
        ))}
      </View>
      {!sideBySide && (
        <ReviewPayment item={paymentToCheck} onOpen={onRow} wide={wide} />
      )}
      <View
        style={{
          flexDirection: sideBySide ? "row" : "column",
          alignItems: "flex-start",
          gap: 16,
        }}
      >
        <Panel
          title="Recent transactions"
          action={
            <Hit
              label="View all transactions"
              onPress={() => go("Transactions")}
              hitSlop={7}
              style={{ ...row, gap: 4, minHeight: 30, borderRadius: 4 }}
            >
              <T size={12} weight="600" color={C.accent}>
                View all
              </T>
              <Icon name="arrow" size={14} />
            </Hit>
          }
          style={{
            flex: sideBySide ? 1.42 : undefined,
            width: sideBySide ? undefined : "100%",
          }}
        >
          {sorted.length ? (
            <View>
              {sorted.slice(0, 4).map((t, i) => (
                <TransactionRow
                  key={t.id}
                  item={t}
                  onOpen={onRow}
                  last={i === Math.min(3, sorted.length - 1)}
                />
              ))}
            </View>
          ) : (
            <Empty
              icon="arrows"
              title="No transactions yet"
              body="Add a statement to trace its entries."
            />
          )}
        </Panel>
        <View
          style={{
            flex: sideBySide ? 1 : undefined,
            width: sideBySide ? undefined : "100%",
            minWidth: 0,
            gap: 16,
          }}
        >
          {sideBySide && (
            <ReviewPayment item={paymentToCheck} onOpen={onRow} wide={wide} />
          )}
          <Panel
            title="Case documents"
            action={
              <Hit
                label="View all documents"
                onPress={() => go("Documents")}
                hitSlop={7}
                style={{
                  ...row,
                  minHeight: 30,
                  paddingHorizontal: 4,
                  borderRadius: 4,
                }}
              >
                <Icon name="arrow" size={17} />
              </Hit>
            }
          >
            {docs.length ? (
              <View>
                {docs.slice(0, 3).map((d, i) => (
                  <DocumentRow
                    doc={d}
                    key={d.id}
                    onPress={() => onFile(d)}
                    last={i === Math.min(2, docs.length - 1)}
                  />
                ))}
              </View>
            ) : (
              <Empty
                title="Add your first document"
                body="Start with a statement or a receipt."
              >
                <Button
                  label="Go to documents"
                  icon="folder"
                  onPress={() => go("Documents")}
                />
              </Empty>
            )}
            {!!docs.length && (
              <Hit
                onPress={() => go("Documents")}
                label="Manage documents"
                style={{
                  ...row,
                  alignSelf: "flex-start",
                  gap: 5,
                  paddingVertical: 4,
                }}
              >
                <T size={12} weight="600" color={C.accent}>
                  Manage documents
                </T>
                <Icon name="right" size={13} />
              </Hit>
            )}
          </Panel>
        </View>
      </View>
    </View>
  );
}
