import React, {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import { receiptCommand } from "./receiptCommand";
import { readAloud } from "./readAloud";
import { asksToAddDocument } from "./voice";
import {
  BackHandler,
  Image,
  Keyboard,
  KeyboardAvoidingView,
  Modal,
  Platform,
  ScrollView,
  StatusBar,
  TextInput,
  View,
  useWindowDimensions,
} from "react-native";
import {
  TabRouter,
  createNavigatorFactory,
  useNavigationBuilder,
} from "@react-navigation/native";
import {
  SafeAreaProvider,
  SafeAreaView,
  useSafeAreaInsets,
} from "react-native-safe-area-context";
import { agentRunActive, useTavomi } from "./useTavomi";
import { useWorkspaceLocation } from "./workspaceLocation";
import { isUrgent, supportContacts, wantsSupport } from "./safety";
import {
  Button,
  C,
  Hit,
  Icon,
  Kicker,
  Mark,
  T,
  Tile,
  box,
  row,
  wrap,
} from "./ui/Design";
import { Composer, Overview, languages } from "./ui/Overview";
import { Transactions } from "./ui/TransactionDashboard";
import { RecordingDock } from "./ui/VoiceStage";
import {
  Empty,
  FileManager,
  Panel,
  Tag,
  TransactionDetail,
  TransactionRow,
  categories,
  day,
  purposes,
} from "./ui/Records";
import {
  Answer,
  ExportPreview,
  Chats,
  PendingTurn,
  AgentTurn,
  chatScopeLabel,
  chatOf,
  NoteEditor,
  Notes,
  answerText,
  masked,
} from "./ui/Answers";
import { GooglePhotoRefresh, Settings, Support } from "./ui/Support";
import { CaseTour, TourScreen, focusTourHeading, tourSteps } from "./ui/CaseTour";
import { Welcome, WorkspacePicker } from "./ui/Welcome";
import { PageMotion, OpeningApp } from "./ui/Motion";
import { DocumentPreview } from "./ui/DocumentPreview";
import { CaseGuide, UnlockForm } from "./ui/CaseGuide";

const primary = [
  ["Overview", "grid"],
  ["Documents", "folder"],
  ["Transactions", "arrows"],
  ["Chats", "chat"],
  ["Visit notes", "note"],
  ["Case guide", "help"],
];
const secondary = [
  ["Take a Moment", "leaf"],
  ["Case settings", "settings"],
];
const routes = [...primary, ...secondary, ["Ask Tavomi", "waves"]];
const meta = {
  Overview: [
    "Case overview",
    "Your documents, transactions and financial questions in one place.",
  ],
  Documents: [
    "Documents",
    "Add records and inspect the sources behind your findings.",
  ],
  Transactions: [
    "Transactions",
    "Explore payments, select entries and trace the amounts back to a source.",
  ],
  Chats: ["Chats", "Open a chat to keep asking, or start a new one."],
  "Case guide": ["Case guide", "First steps, financial leads and family access."],
  "Visit notes": [
    "Visit notes",
    "Prepare for a conversation with a bank, insurer or jeweller.",
  ],
  "Ask Tavomi": [
    "Ask Tavomi",
    "Keep asking in this chat. Every answer stays linked to its records.",
  ],
  "Case settings": [
    "Case settings",
    "Manage your case details, conversation language and optional record matching.",
  ],
  "Take a Moment": [
    "Take a Moment",
    "A private space to pause and reach support.",
  ],
};
const renderContext = createContext(null);
const turnId = () => Date.now().toString(36) + "-" + Math.random().toString(36).slice(2);
const chatDraftKey = id => "chat:" + (id || "new");
const sameSelection = (left, right) => left.length === right.length && left.every((id, i) => id === right[i]);
function WorkspaceRoute({ route }) {
  return useContext(renderContext)(route.name);
}
function WorkspaceNavigation({ children }) {
  const { state, navigation, descriptors, NavigationContent } =
    useNavigationBuilder(TabRouter, {
      children,
      initialRouteName: "Overview",
      backBehavior: "history",
    });
  const current = state.routes[state.index];
  return (
    <NavigationContent>
      <WorkspaceGate screen={current.name} navigation={navigation}>
        {(screen, origin) => state.routes.filter(route => route.name === screen || route.name === origin).map(route => {
          const hidden = route.name !== screen;
          return (
            <View key={route.key} style={hidden && { display: "none" }}
              aria-hidden={hidden} importantForAccessibility={hidden ? "no-hide-descendants" : "auto"}>
              {descriptors[route.key].render()}
            </View>
          );
        })}
      </WorkspaceGate>
    </NavigationContent>
  );
}
const Nav = createNavigatorFactory(WorkspaceNavigation)();
export default function App() {
  return (
    <Nav.Navigator>
      {routes.map(([name]) => (
        <Nav.Screen key={name} name={name} component={WorkspaceRoute} />
      ))}
    </Nav.Navigator>
  );
}

function Brand() {
  return (
    <View style={{ ...row, gap: 10 }}>
      <Mark size={35} />
      <T size={26} weight="600" style={{ letterSpacing: -1.35 }}>
        Tavomi
      </T>
    </View>
  );
}
function AccountAvatar({ name, picture, onPress }) {
  const [failed, setFailed] = useState(false);
  const initials = (name?.trim() || "Family").split(/\s+/u).slice(0, 2)
    .map(word => Array.from(word)[0]).join("").toUpperCase();
  return (
    <Hit label="Open case settings" onPress={onPress}
      style={{ width: 44, minHeight: 44, alignItems: "center", justifyContent: "center", borderRadius: 22 }}>
      <View style={{ alignItems: "center", justifyContent: "center", width: 33, height: 33,
        borderRadius: 17, overflow: "hidden", backgroundColor: C.ink }}>
        <T size={11} weight="700" color={C.white}>{initials}</T>
        {picture && !failed ? (
          <Image testID="account-photo" accessible={false} aria-hidden
            source={{ uri: picture }} resizeMode="cover" onError={() => setFailed(true)}
            style={{ position: "absolute", width: 33, height: 33, borderRadius: 17 }} />
        ) : null}
      </View>
    </Hit>
  );
}

function NavItem({ name, icon, selected, go }) {
  return (
    <Hit
      selected={selected}
      label={name}
      onPress={() => go(name)}
      style={{
        ...row,
        gap: 11,
        backgroundColor: selected ? C.lavender : "transparent",
        borderRadius: 8,
        minHeight: 40,
        paddingHorizontal: 12,
        paddingVertical: 9,
      }}
    >
      <Icon name={icon} size={18} color={selected ? C.accent : C.muted} />
      <T
        size={13}
        color={selected ? C.accent : C.text}
        weight={selected ? "700" : "500"}
      >
        {name}
      </T>
    </Hit>
  );
}
function WorkspaceExit({ isDemo, onPress, disabled }) {
  const label = isDemo ? "Leave demo" : "Log out";
  return (
    <Hit label={label} onPress={onPress} disabled={disabled}
      style={{ ...row, minHeight: 44, gap: 11, borderRadius: 8, paddingHorizontal: 12 }}>
      <Icon name="exit" size={18} color={C.muted} />
      <T size={13} weight="600" color={C.text}>{label}</T>
    </Hit>
  );
}
function Sidebar({ screen, go, tour, isDemo, more, onSkip }) {
  const [skipFocused, setSkipFocused] = useState(false); // the link appears only when a keyboard reaches it
  return (
    <View
      style={{
        width: 212,
        borderRightWidth: 1,
        borderRightColor: C.line,
        backgroundColor: C.white,
        padding: 15,
        paddingTop: 23,
      }}
    >
      <ScrollView
        style={{ flex: 1, marginHorizontal: -5 }}
        contentContainerStyle={{ paddingHorizontal: 5, paddingBottom: 5 }}
        keyboardShouldPersistTaps="handled"
      >
        {Platform.OS === "web" && <Hit label="Skip to content" onPress={onSkip} onFocus={() => setSkipFocused(true)} onBlur={() => setSkipFocused(false)}
          style={skipFocused ? { minHeight: 44, justifyContent: "center", paddingLeft: 11 } : { position: "absolute", width: 1, height: 1, opacity: 0, overflow: "hidden" }}>
          <T color={C.accent}>Skip to content</T>
        </Hit>}
        <View style={{ paddingLeft: 11, marginBottom: 30 }}>
          <Brand />
        </View>
        <View style={{ paddingHorizontal: 11, marginBottom: 11 }}>
          <Kicker>WORKSPACE</Kicker>
        </View>
        <View style={{ gap: 6 }}>
          {primary.map(([n, i]) => (
            <NavItem
              key={n}
              name={n}
              icon={i}
              selected={
                screen === n || (screen === "Ask Tavomi" && n === "Chats")
              }
              go={go}
            />
          ))}
        </View>
        <View
          style={{
            marginHorizontal: 10,
            height: 1,
            backgroundColor: C.line,
            marginVertical: 18,
          }}
        />
        <View style={{ paddingLeft: 11, marginBottom: 8 }}>
          <Kicker>SUPPORT</Kicker>
        </View>
        <NavItem
          name="Take a Moment"
          icon="leaf"
          selected={screen === "Take a Moment"}
          go={go}
        />
        <NavItem name="Case tour" icon="help" go={tour} />
      </ScrollView>
      <View
        style={{
          borderTopWidth: 1,
          borderTopColor: C.line,
          paddingTop: 12,
          marginTop: 16,
          gap: 6,
        }}
      >
        <NavItem
          name="Case settings"
          icon="settings"
          selected={screen === "Case settings"}
          go={go}
        />
        <NavItem name="More" icon="menu" go={more} />
      </View>
      <View style={{ ...row, gap: 8, paddingHorizontal: 9, paddingTop: 12 }}>
        <Icon name="shield" size={15} />
        <T size={11} color={C.muted}>
          {isDemo ? "Fictional case workspace" : "Private case workspace"}
        </T>
      </View>
    </View>
  );
}
function PhoneNavigation({ screen, go, more, bottom, onLayout }) {
  const items = [...primary.slice(0, 4), ["More", "menu"]];
  const current = screen === "Ask Tavomi" ? "Chats" : screen;
  return (
    <View onLayout={onLayout}
      style={{
        ...row,
        backgroundColor: C.white,
        borderTopColor: C.line,
        borderTopWidth: 1,
        paddingBottom: bottom,
        minHeight: 56,
        justifyContent: "space-around",
      }}
    >
      {items.map(([n, i]) => {
        const selected = current === n || n === "More" && !items.some(([name]) => name === current);
        return (
        <Hit
          key={n}
          label={n}
          selected={selected}
          onPress={n === "More" ? more : () => go(n)}
          style={{
            paddingHorizontal: 2,
            paddingVertical: 6,
            alignItems: "center",
            gap: 3,
            flex: 1,
          }}
        >
          <Icon name={i} size={18} color={selected ? C.accent : C.muted} />
          <T
            size={10}
            color={selected ? C.accent : C.muted}
            weight={selected ? "700" : "500"}
          >
            {n}
          </T>
        </Hit>
        );
      })}
    </View>
  );
}
function Overlay({ title, onClose, children, wide, reader = false, recordingDock, webHeaderHeight }) {
  const webRecord = Platform.OS === "web" && webHeaderHeight != null;
  const insetRecord = reader || webRecord;
  const ModalRoot = insetRecord ? SafeAreaProvider : View;
  const ContentArea = insetRecord ? SafeAreaView : View;
  const outerGutter = wide ? 26 : reader ? 10 : 15;
  const gutter = reader && !wide ? 16 : 20;
  const headingRef = useRef(null);
  const previousReader = useRef(reader);
  useEffect(() => {
    if (webRecord && previousReader.current !== reader) {
      headingRef.current?.focus({ preventScroll: true });
    }
    previousReader.current = reader;
  }, [reader, webRecord]);
  return (
    <Modal transparent animationType="none" onRequestClose={onClose} visible>
      <ModalRoot style={{ flex: 1, backgroundColor: "rgba(10, 27, 56, 0.4)" }}>
        <KeyboardAvoidingView
          behavior={Platform.OS === "ios" ? "padding" : undefined}
          style={{ flex: 1 }}
        >
          <ContentArea style={{
            flex: 1,
            justifyContent: "center",
            alignItems: "center",
            padding: outerGutter,
            paddingTop: outerGutter + (webRecord ? webHeaderHeight : 0),
          }}>
            <View
              testID={reader ? "document-preview-sheet" : undefined}
              accessibilityViewIsModal
              style={[
                box,
                {
                  width: "100%",
                  maxWidth: reader ? 980 : 550,
                  maxHeight: insetRecord ? "100%" : "90%",
                  overflow: "hidden",
                  borderRadius: 16,
                },
              ]}
            >
              <View
                testID={reader ? "document-preview-header" : undefined}
                style={{
                  ...row,
                  justifyContent: "space-between",
                  flexShrink: 0,
                  gap: 12,
                  paddingHorizontal: insetRecord ? gutter : 19,
                  paddingVertical: insetRecord ? 8 : 13,
                  borderBottomColor: C.line,
                  borderBottomWidth: 1,
                }}
              >
                <T
                  ref={webRecord ? headingRef : undefined}
                  tabIndex={webRecord ? -1 : undefined}
                  accessibilityRole="header"
                  numberOfLines={reader ? 2 : undefined}
                  size={19}
                  weight="600"
                  style={{ flex: 1 }}
                >
                  {title}
                </T>
                <Hit label="Close dialog" onPress={onClose} style={insetRecord
                  ? { minWidth: 44, minHeight: 44, alignItems: "center", justifyContent: "center",
                      ...(webRecord && { borderRadius: 22, backgroundColor: C.pale }) }
                  : { padding: 8 }}>
                  <Icon name="x" size={18} />
                </Hit>
              </View>
              <ScrollView
                testID={reader ? "document-preview-body" : undefined}
                contentInsetAdjustmentBehavior={reader ? "never" : undefined}
                keyboardShouldPersistTaps="handled"
                contentContainerStyle={{ padding: gutter }}
              >
                {children}
              </ScrollView>
            </View>
          </ContentArea>
          {recordingDock}
        </KeyboardAvoidingView>
      </ModalRoot>
    </Modal>
  );
}

function PickerWithMenu({ isDemo, busy, onSignOut, onJoin, ...pickerProps }) {
  const [moreOpen, setMoreOpen] = useState(false);
  const [joining, setJoining] = useState(false), [invite, setInvite] = useState("");
  return (
    <>
      <WorkspacePicker {...pickerProps} isDemo={isDemo} busy={busy} onMore={() => setMoreOpen(true)} />
      {moreOpen && (
        <Overlay title="More" onClose={() => setMoreOpen(false)}>
          {!isDemo && <View style={{ gap: 8 }}>
            {!joining ? <Button small label="Join a family workspace" onPress={() => setJoining(true)} /> : <>
              <TextInput accessibilityLabel="Invitation code" secureTextEntry value={invite} onChangeText={setInvite}
                style={{ ...box, padding: 10, color: C.ink }} />
              <Button small label="Join workspace" disabled={busy || !invite.trim()} onPress={() => onJoin(invite.trim())} />
            </>}
          </View>}
          <WorkspaceExit isDemo={isDemo} disabled={busy} onPress={onSignOut} />
        </Overlay>
      )}
    </>
  );
}
function WorkspaceGate({ screen, navigation, children }) {
  const api = useTavomi();
  const inset = useSafeAreaInsets();
  const { location, visit, closeRecord } = useWorkspaceLocation();
  const initialized = useRef(false);
  const currentLocation = useRef(location);
  const opening = useRef(false);
  const resettingSample = useRef(false);
  currentLocation.current = location;
  const stage = location?.stage ?? api.stage;
  const account = api.state?.userId;
  const caseId = api.state?.caseId;
  const { ready, busy, openCase, showPicker } = api;

  useEffect(() => {
    if (!location || !ready || resettingSample.current) return;
    const firstLoad = !initialized.current;
    initialized.current = true;
    if (stage === "invalid" || (firstLoad && stage === "welcome" && account)) {
      visit({ stage: account ? "picker" : "welcome" }, true);
    } else if (!account && stage !== "welcome" && !busy) {
      visit({ stage: "welcome" }, true);
    } else if (account && stage === "picker" && api.stage === "workspace" && !busy) {
      void showPicker().catch(() => {});
    } else if (account && stage === "workspace" && location.caseId !== caseId && !busy && !opening.current) {
      const target = location.caseId;
      opening.current = true;
      void openCase(target).catch(() => {
        if (currentLocation.current?.caseId === target) visit({ stage: "picker" }, true);
      }).finally(() => { opening.current = false; });
    }
  }, [location, stage, ready, busy, account, caseId, api.stage, openCase, showPicker, visit]);

  // The hook publishes failures to the active screen. Event handlers should settle on cancellation.
  const handle = task => (...args) => task(...args).catch(() => null);
  const enter = (task, replace = false) => async value => {
    const next = await task(value);
    if (!next?.caseId) return;
    if (!location) navigation.navigate("Overview");
    else if (currentLocation.current === location) {
      visit({ stage: "workspace", caseId: next.caseId, screen: "Overview" }, replace);
    }
  };
  const enterPicker = task => async (...args) => {
    const next = await task(...args);
    if (next && currentLocation.current === location) visit({ stage: "picker" });
    return next;
  };
  const signOut = async () => {
    await api.signOut();
    visit({ stage: "welcome" }, true);
  };
  const resetSample = async () => {
    // Reset signs out and starts a new guest session before returning the replacement case.
    resettingSample.current = true;
    try {
      await enter(api.resetSample, true)();
    } finally {
      resettingSample.current = false;
    }
  };

  if (!ready || stage === "invalid" || (location && stage !== "welcome" && !account)) return <OpeningApp />;
  if (stage === "workspace") {
    if (location && location.caseId !== caseId) return <OpeningApp />;
    if (caseId) return <Workspace key={account + ":" + caseId}
      api={api} screen={screen} navigation={navigation} location={location} visit={visit} closeRecord={closeRecord}
      selectCase={enter(openCase)} resetSample={resetSample} signIn={enterPicker(api.signIn)}
      showPicker={location ? async () => visit({ stage: "picker" }) : showPicker} signOut={signOut}>{children}</Workspace>;
  }
  return (
    <PageMotion scene={stage} style={{
      flex: 1, backgroundColor: C.white, paddingTop: inset.top, paddingBottom: inset.bottom,
      paddingLeft: inset.left, paddingRight: inset.right,
    }}>
      <StatusBar barStyle="dark-content" backgroundColor={C.white} />
      {stage === "picker" ? (
        <PickerWithMenu cases={api.cases} isDemo={Boolean(api.state?.isDemo)}
          sampleCaseId={api.cases.find(c => c.isSampleCase)?.id}
          busy={api.busy} loading={api.busy && !api.cases.length}
          error={api.error} onSelect={handle(enter(openCase))} onCreate={handle(enter(api.createCase))}
          onRetry={handle(showPicker)} onSignOut={handle(signOut)} onJoin={handle(enter(api.joinFamily))} />
      ) : (
        <Welcome googleEnabled={api.features.google} googleClientId={api.features.googleClientId}
          busy={api.busy} error={api.error}
          onGoogle={handle(enterPicker(api.signIn))} onDemo={handle(enterPicker(api.startDemo))} onRetry={handle(api.refresh)} />
      )}
    </PageMotion>
  );
}

function Workspace({ api, screen: nativeScreen, navigation, location, visit, closeRecord,
  selectCase, resetSample, signIn, showPicker, signOut, children }) {
  const {
    state,
    error,
    busy,
    act,
    upload,
    voice,
    copyText,
    speak,
    stopSpeech,
    exportText,
    language,
    setLanguage,
    saveDraft,
    drafts,
    features,
    playRecording,
    stopRecordingPlayback,
    fetchSpeech,
  } = api;
  const { width, fontScale } = useWindowDimensions(),
    inset = useSafeAreaInsets();
  const side = width >= 840,
    wide = width >= 750,
    medium = width < 1210;
  const tightHeader = width / Math.max(1, fontScale) < 375;
  const headerMinHeight = side ? 61 : 55;
  const [webHeaderHeight, setWebHeaderHeight] = useState(null);
  const [navigationHeight, setNavigationHeight] = useState(0);
  const [photoRevision, setPhotoRevision] = useState(0);
  const [localModal, setModal] = useState(null),
    [tourIndex, setTourIndex] = useState(null),
    [currentChatId, setChatId] = useState(null),
    [selected, setSelected] = useState([]),
    [failedTurns, setFailedTurns] = useState({}),
    [detailRun, setDetailRun] = useState(null),
    [notice, setNotice] = useState(""),
    [reading, setReading] = useState(null),
    [preparingVoice, setPreparingVoice] = useState(false),
    [urgent, setUrgent] = useState(false);
  const screen = location ? (tourIndex === null ? location.screen : tourSteps[tourIndex].screen) : nativeScreen;
  const chatId = location?.screen === "Ask Tavomi" ? location.chatId : currentChatId;
  const inChat = screen === "Ask Tavomi";
  const latestRun = inChat ? api.agentRuns.find(item => item.chatId === chatId) : null;
  const activeRun = ["succeeded", "support"].includes(latestRun?.status) ? null : latestRun;
  const runWorking = activeRun && agentRunActive(activeRun.status);
  const runReply = activeRun?.status === "waiting_for_user";
  const runDetail = runWorking && detailRun === activeRun.id && ["queued", "running", "retry_scheduled"].includes(activeRun.status);
  const runBlocksComposer = Boolean(runWorking && !runReply && !runDetail);
  const draftId = inChat ? chatDraftKey(chatId) : "workspace";
  const draft = drafts[draftId] || {};
  const turns = chatId ? (state.answers || []).filter(a => chatOf(a) === chatId) : [];
  const lastTurn = inChat ? turns[turns.length - 1] : undefined;
  const selectedIds = inChat ? draft.selectedIds ?? lastTurn?.selectedIds ?? [] : [];
  const sourceLocators = useRef(new Map());
  const record = location?.record;
  const modal = localModal || (record && { ...record, locator: sourceLocators.current.get(record.entry) });
  const scroll = useRef(null),
    tourOrigin = useRef(null),
    pageHeading = useRef(null),
    focusAfterTour = useRef(false),
    beforePause = useRef("Overview"),
    draftRef = useRef(draft.text || ""),
    voiceSession = useRef(0),
    readRun = useRef(0),
    focusRecordingControls = useRef(false),
    spokenDraft = useRef(null),
    recordFocus = useRef(null),
    threadTop = useRef(0),
    shownTurn = useRef(null),
    freshAnswer = useRef(null),
    visibleChat = useRef(null),
    finishedRuns = useRef(new Set()),
    withRequest = useRef(false);
  const busyRef = useRef(busy);
  busyRef.current = busy;
  draftRef.current = draft.text || "";
  const editDraft = text => saveDraft(draftId, { text });
  const clearSubmittedDraft = (key, question) => saveDraft(key, entry =>
    (entry.text || "").trim() === question ? { ...entry, text: "" } : entry);
  useEffect(() => {
    if (runReply) clearSubmittedDraft(draftId, activeRun.question);
  }, [activeRun?.id, runReply]);
  useEffect(() => {
    for (const item of api.agentRuns) {
      if (item.status === "support" && !finishedRuns.current.has(item.id)) {
        finishedRuns.current.add(item.id);
        saveDraft(chatDraftKey(item.chatId), { text: "" });
        if (inChat && chatId === item.chatId) pause(true);
      }
      if (item.status !== "succeeded" || finishedRuns.current.has(item.id)) continue;
      const saved = (state.answers || []).find(answer => answer.id === item.answerId);
      if (!saved) continue;
      finishedRuns.current.add(item.id);
      const id = chatDraftKey(item.chatId);
      clearSubmittedDraft(id, item.question);
      const spoken = spokenDraft.current;
      if (spoken?.id === id && spoken.text === item.question) {
        spokenDraft.current = null;
        if (inChat && chatId === item.chatId) void onRead(saved);
      }
    }
  }, [api.agentRuns, state.answers]);
  function close() {
    if (!localModal && location?.record) closeRecord();
    else setModal(null);
  }
  useEffect(() => {
    if (!location) return;
    setModal(null);
    if (tourOrigin.current) {
      tourOrigin.current = null;
      setTourIndex(null);
    }
    if (location.record) {
      const { type, id } = location.record;
      rememberRecord(type === "row" ? { transactionId: id } : { documentId: id });
    }
  }, [location]);
  useEffect(() => {
    // An answer types in only the first time it is seen.
    if (screen !== "Ask Tavomi") freshAnswer.current = null;
    shownTurn.current = null;
    scroll.current?.scrollTo({ y: 0, animated: false });
    if (tourIndex === null && focusAfterTour.current) {
      focusAfterTour.current = false;
      const frame = requestAnimationFrame(() => focusTourHeading(pageHeading.current));
      return () => cancelAnimationFrame(frame);
    }
  }, [screen, chatId, tourIndex]);
  useEffect(() => {
    if (!notice) return;
    const id = setTimeout(() => setNotice(""), 6500);
    return () => clearTimeout(id);
  }, [notice]);
  function silence() {
    readRun.current += 1;
    stopSpeech?.();
    stopRecordingPlayback?.();
    setReading(null);
    setPreparingVoice(false);
  }
  function stopAudio() {
    voiceSession.current++;
    voice?.stop?.({ discard: true });
    silence();
  }
  // Back and Forward can leave a screen without using move().
  useEffect(() => {
    visibleChat.current = location?.chatId;
    return () => {
      visibleChat.current = null;
      if (location) stopAudio();
      else readRun.current++;
    };
  }, [state.caseId, location?.screen, location?.chatId]);
  function move(n, tourNavigation = false, thread = chatId, replace = false) {
    setModal(null);
    if (n !== screen) setNotice("");
    const returningToOrigin = !tourNavigation && tourOrigin.current?.screen === n;
    if (!tourNavigation && tourOrigin.current) {
      if (!location) navigation.reset(tourOrigin.current.state);
      tourOrigin.current = null;
      setTourIndex(null);
    }
    if (n !== screen || (n === "Ask Tavomi" && thread !== chatId)) {
      stopAudio();
    }
    if (n === "Take a Moment" && screen !== n && !returningToOrigin) beforePause.current = screen;
    if (!location) navigation.navigate(n);
    else if (!tourNavigation) visit({ ...location, screen: n, chatId: thread, record: null }, replace);
  }
  function tourStep(index) {
    Keyboard.dismiss();
    setTourIndex(index);
    move(tourSteps[index].screen, true);
  }
  function startTour() {
    if (!tourOrigin.current) tourOrigin.current = { screen, state: navigation.getState() };
    if (screen === tourSteps[0].screen) {
      voiceSession.current++;
      void run(() => voice.stop({ discard: true }));
    }
    silence();
    tourStep(0);
  }
  function endTour(finished) {
    const origin = tourOrigin.current;
    if (!origin) return;
    const destination = finished ? "Overview" : origin.screen;
    focusAfterTour.current = true;
    Keyboard.dismiss();
    move(destination);
  }
  function tourBack() {
    if (tourIndex > 0) tourStep(tourIndex - 1);
    else endTour(false);
  }
  useEffect(() => {
    if (tourIndex === null || modal) return;
    if (Platform.OS === "web") {
      const dismiss = (event) => {
        if (event.key !== "Escape") return;
        event.preventDefault();
        endTour(false);
      };
      window.addEventListener("keydown", dismiss);
      return () => window.removeEventListener("keydown", dismiss);
    }
    if (Platform.OS === "android") {
      const handler = BackHandler.addEventListener("hardwareBackPress", () => {
        tourBack();
        return true;
      });
      return () => handler.remove();
    }
  }, [tourIndex, modal, screen]);
  function pause(emergency = false) {
    setUrgent(emergency);
    move("Take a Moment");
  }
  function go(n) {
    if (n === "Take a Moment") pause(false);
    else move(n);
  }
  const run = async (fn) => {
    try {
      return await fn();
    } catch (e) {
      setNotice(e?.message || "This action could not be completed.");
      return null;
    }
  };
  async function doAct(type, payload) {
    return run(() => act(type, payload));
  }
  function openRecord(record) {
    if (location && tourIndex === null) {
      setModal(null);
      const entry = visit({ ...location, record });
      // The exact citation can include a private sheet name. Keep it in this workspace's memory.
      if (entry && record.locator) sourceLocators.current.set(entry, record.locator);
    } else setModal(record);
  }
  function rememberRecord(focus) {
    recordFocus.current = { focus, screen, chatId: screen === "Ask Tavomi" ? chatId : null };
  }
  function rowDetail(t) {
    rememberRecord({ transactionId: t.id });
    openRecord({ type: "row", id: t.id });
  }
  function fileDetail(d, locator) {
    if (d) {
      rememberRecord({ documentId: d.id });
      openRecord({ type: "file", id: d.id, locator });
    }
  }
  function findFile(id, locator) {
    const doc = state.documents?.find((d) => d.id === id);
    fileDetail(doc, locator);
  }
  function addDocument(folderId = null, replaces = null) {
    if (state.isDemo) setModal({ type: "demoUpload", folderId, replaces });
    else {
      if (state.hostedVision && state.aiReading !== false)
        setNotice("An AI service may read photos and scans you add, never identity documents. The owner can turn this off in Case guide.");
      return run(() => upload(false, folderId, replaces));
    }
  }
  async function addSampleReceipt(which) {
    if (await doAct("demoReceipt", { which }))
      setNotice(
        which === "mismatch"
          ? "Receipt added. Its reference differs, so it stays unconfirmed."
          : "July repair receipt added. Matching findings have been updated.",
      );
  }
  const confirmReset = () => setModal({ type: "resetSample" });
  async function applyProposal(proposal) {
    if (
      proposal?.type !== "categorize" ||
      !categories.includes(proposal.category) ||
      !Array.isArray(proposal.ids) ||
      !proposal.ids.length
    )
      return false;
    const result = await doAct("categorize", {
      ids: proposal.ids,
      category: proposal.category,
    });
    if (result) setNotice("Family category saved.");
    return Boolean(result);
  }
  async function onAsk(raw) {
    const question = String(raw || "").trim();
    if (!question || busyRef.current || withRequest.current) return;
    if (isUrgent(question)) {
      if (runWorking) void run(() => api.controlRun(activeRun.id, "stop"));
      clearSubmittedDraft(draftId, question);
      pause(true);
      return;
    }
    if (wantsSupport(question)) {
      if (runWorking) void run(() => api.controlRun(activeRun.id, "stop"));
      clearSubmittedDraft(draftId, question);
      setModal({type:"supportChoice"});
      return;
    }
    if (runReply || runDetail) {
      const data = runReply ? { interactionId: activeRun.interaction.id, text: question } : { text: question };
      const result = await run(() => api.controlRun(activeRun.id, runReply ? "reply" : "detail", data));
      if (result) {
        setDetailRun(null);
        clearSubmittedDraft(draftId, question);
      }
      return;
    }
    if (runWorking) return;
    if (
      /take a moment|pause (the )?case|need a break|ஒரு இடைவேளை|சிறிது இடைவெளி|சற்று ஓய்வு|थोड़ा रुक|विराम|ब्रेक चाहिए/i.test(
        question,
      )
    ) {
      clearSubmittedDraft(draftId, question);
      pause(false);
      return;
    }
    if (asksToAddDocument(question)) {
      clearSubmittedDraft(draftId, question);
      spokenDraft.current = null;
      Keyboard.dismiss();
      await addDocument();
      return;
    }
    const receipts = selectedIds.length ? null : receiptCommand(question, state);
    if (receipts && (receipts.length || !features.aiProvider || state.isSampleCase)) {
      clearSubmittedDraft(draftId, question);
      if (receipts.length === 1) fileDetail(receipts[0].doc,receipts[0].locator);
      else setModal({type:"receiptChoices",receipts});
      return;
    }
    const confirmsCategory =
      /^(?:please )?(?:(?:apply|confirm) (?:the |this |that )?(?:family )?category(?: please)?|(?:இந்த |அந்த )?வகையை(?:ப்|க்)?\s*(?:பயன்படுத்து(?:ங்கள்)?|உறுதி(?:ப்படுத்து(?:ங்கள்)?|\s*செய்(?:யுங்கள்)?))|(?:इस |यह )?(?:श्रेणी|कैटेगरी)(?: को| की)? (?:लागू कर(?:ें|ो)?|पुष्टि कर(?:ें|ो)?|तय कर(?:ें|ो)?))[.!। ]*$/iu.test(
        question,
      );
    if (
      confirmsCategory &&
      lastTurn?.proposedAction?.type === "categorize"
    ) {
      if (await applyProposal(lastTurn.proposedAction)) clearSubmittedDraft(draftId, question);
      return;
    }
    const failed = inChat && failedTurns[chatId]?.payload;
    if (failed && failed.question === question && failed.language === language
      && sameSelection(failed.selectedIds, selectedIds)) {
      return submitQuestion(failed);
    }
    const source = recordFocus.current;
    const pointed = source?.screen === screen && source.chatId === (inChat ? chatId : null)
      && /\b(this|that|it)\b|இந்த|இது|அந்த|यह|इस|वह/iu.test(question);
    const focus = pointed ? source.focus : lastTurn ? { answerId: lastTurn.id } : {};
    const unique = turnId();
    return submitQuestion({
      question, language, selectedIds, focus,
      chatId: inChat && chatId ? chatId : "chat-" + unique,
      requestId: "q-" + unique,
    });
  }
  async function submitQuestion(payload) {
    if (busyRef.current || withRequest.current) return;
    withRequest.current = true;
    const { question, chatId: thread } = payload;
    const threadDraft = chatDraftKey(thread);
    if (threadDraft !== draftId && draftRef.current.trim() === question) {
      saveDraft(threadDraft, { text: draftRef.current });
      clearSubmittedDraft(draftId, question);
      if (spokenDraft.current?.id === draftId) spokenDraft.current.id = threadDraft;
    }
    setChatId(thread);
    move("Ask Tavomi", false, thread, location?.screen === "Ask Tavomi" && !location.chatId);
    try {
      const next = await act("ask", payload);
      if (next.runId) clearSubmittedDraft(threadDraft, question);
      setFailedTurns(current => {
        if (!current[thread]) return current;
        const { [thread]: finished, ...remaining } = current;
        return remaining;
      });
      if (next.support) {
        clearSubmittedDraft(threadDraft, question);
        pause(true);
        return;
      }
      const saved = next.answers?.find(a => a.id === next.answerId);
      if (saved) {
        freshAnswer.current = saved.id;
        recordFocus.current = null;
        saveDraft(threadDraft, entry => ({
          text: (entry.text || "").trim() === question ? "" : entry.text,
          selectedIds: entry.selectedIds && !sameSelection(entry.selectedIds, payload.selectedIds)
            ? entry.selectedIds : undefined,
        }));
        if (spokenDraft.current?.id === threadDraft && question === spokenDraft.current.text) {
          spokenDraft.current = null;
          if (!location || visibleChat.current === chatOf(saved)) void onRead(saved);
        }
      }
    } catch (e) {
      if (!e?.expiredSession) setFailedTurns(current => ({
        ...current, [thread]: { payload, message: e?.message || "Tavomi couldn’t finish this answer." },
      }));
    } finally {
      withRequest.current = false;
    }
  }
  function recordingDock(aboveNav) {
    if (!voice.active) return null;
    const bottom = aboveNav ? (navigationHeight || 56 + inset.bottom) + 8 : Math.max(16, inset.bottom + 8);
    return (
      <RecordingDock microphoneLevel={voice.microphoneLevel} bottom={bottom} focusControls={focusRecordingControls.current}
        onCancel={() => { voiceSession.current++; void run(() => voice.stop({ discard: true })); }}
        onFinish={() => { void run(() => voice.stop()); }} />
    );
  }
  async function onVoice(fromKeyboard) {
    if (voice.active) {
      await run(() => voice.stop());
      return;
    }
    if (voice.starting || voice.transcribing || busyRef.current) return;
    focusRecordingControls.current = fromKeyboard;
    silence();
    const session = voiceSession.current;
    await run(() =>
      voice.start((text) => {
        if (session === voiceSession.current && text?.trim()) {
          const next = [draftRef.current.trim(), text.trim()].filter(Boolean).join(" ");
          spokenDraft.current = { id: draftId, text: next };
          draftRef.current = next;
          editDraft(next);
        }
      }),
    );
  }
  const playClip = (audio, rate) =>
    new Promise((resolve, reject) => {
      playRecording(`data:audio/mpeg;base64,${audio}`, (error) =>
        error ? reject(error) : resolve(), rate,
      ).catch(reject);
    });
  async function onRead(a, rate = 1) {
    if (!a) return;
    silence();
    setReading(a.id);
    const run = readRun.current;
    const current = () => run === readRun.current;
    // An updated answer leads with what the new evidence changed.
    const summary = a.generalGuidance ? [a.summary, ...a.sections.map(section => section.text)].join(" ") : a.summary;
    const words = masked([a.changeNote, summary || answerText(a), summary && a.coverage?.notice].filter(Boolean).join(" "));
    const finished = (error) => {
      if (!current()) return;
      setReading(null);
      setPreparingVoice(false);
      if (error) setNotice(error.message || "Speech stopped.");
    };
    const speakOnDevice = async (rest) => {
      let text = rest;
      if (!text) {
        try {
          const { parts } = await fetchSpeech(a.id, 0, true);
          text = parts.join(" ");
        } catch {
          text = words;
        }
      }
      if (!current()) return;
      try {
        await speak(masked(text || words), a.language || language, finished, rate);
      } catch (error) {
        finished(error);
      }
    };
    if (!features.speechProvider || Platform.OS !== "web") return speakOnDevice();
    setPreparingVoice(true);
    await readAloud({
      fetchPart: (part) => fetchSpeech(a.id, part),
      play: audio => playClip(audio, rate),
      isCurrent: current,
      started: () => setPreparingVoice(false),
      fallback: (rest) => {
        setPreparingVoice(false);
        setNotice("Using this device’s voice.");
        return speakOnDevice(rest);
      },
      done: finished,
    });
  }
  function composer(compact) {
    return (
      <Composer
          key={draftId}
          hasRecords={Boolean(state.documents?.length || state.transactions?.length)}
          recordCategories={(state.transactions || []).map(transaction => transaction.category)}
          isSample={state.isSampleCase}
          voiceProvider={api.voiceProvider}
          question={draft.text || ""}
          setQuestion={editDraft}
          onAsk={onAsk}
          onVoice={onVoice}
          onPrepareExternalVoice={silence}
          voice={voice || {}}
          busy={busy || runBlocksComposer}
          waitingForAnswer={runBlocksComposer}
          language={language}
          chooseLanguage={() => setModal({ type: "language" })}
          setLanguage={setLanguage}
          wide={wide}
          medium={medium}
          compact={compact}
      />
    );
  }
  function openChat(id) {
    setChatId(id);
    recordFocus.current = null;
    move("Ask Tavomi", false, id);
  }
  function askSelected(ids = selected) {
    if (!ids.length || busyRef.current) return;
    const id = "chat-" + turnId();
    saveDraft(chatDraftKey(id), { selectedIds: ids });
    openChat(id);
  }
  function answerPage() {
    const pending = api.questionProgress?.chatId === chatId ? api.questionProgress : null;
    const failed = failedTurns[chatId];
    return (
      <View
        onLayout={(e) => { threadTop.current = e.nativeEvent.layout.y; }}
        style={{ gap: 15 }}
      >
        <View style={wrap}>
          <Button small icon="chat" label="All chats" onPress={() => go("Chats")} />
          <Button small icon="plus" label="New chat" onPress={() => openChat(null)} />
        </View>
        {!turns.length && !pending && !failed && !activeRun && (
          <Empty
            icon="chat"
            title={selectedIds.length ? "Ask about these payments" : "New chat"}
            body={selectedIds.length ? "Ask what they were for or which records support them."
              : "Ask about a payment or a document. Follow-up questions stay in this chat."}
          />
        )}
        {turns.map((a, i) => (
          <View
            key={a.id}
            onLayout={turns.length > 1 && i === turns.length - 1
              ? (e) => {
                  // Bring the newest turn into view once.
                  if (shownTurn.current === a.id) return;
                  shownTurn.current = a.id;
                  scroll.current?.scrollTo({ y: threadTop.current + e.nativeEvent.layout.y, animated: false });
                }
              : undefined}
          >
            <Answer
              answer={a}
              state={state}
              onRow={rowDetail}
              act={doAct}
              applyProposal={applyProposal}
              busy={busy}
              onFile={findFile}
              onRefresh={onAsk}
              notify={(value) =>
                run(async () => {
                  await copyText(value);
                  setNotice("Answer copied.");
                })
              }
              onDelete={(x) => setModal({ type: "deleteAnswer", id: x.id })}
              addSampleReceipt={addSampleReceipt}
              live={freshAnswer.current === a.id}
              onRead={onRead}
              stopSpeech={silence}
              reading={reading === a.id}
              preparingVoice={reading === a.id && preparingVoice}
              onNote={(x) =>
                setModal({
                  type: "editNote",
                  note: {
                    title: ("Visit note · " + x.question).slice(0, 160),
                    text: answerText(x, state),
                    status: "open",
                  },
                })
              }
            />
          </View>
        ))}
        {activeRun && <AgentTurn run={activeRun} busy={busy}
          onControl={(command, body) => run(() => api.controlRun(activeRun.id, command, body))}
          onDetail={() => { clearSubmittedDraft(draftId, activeRun.question); setDetailRun(activeRun.id); }} />}
        {!activeRun && (pending || failed) && (
          <View
            onLayout={(e) => {
              scroll.current?.scrollTo({ y: threadTop.current + e.nativeEvent.layout.y, animated: false });
            }}
          >
            <PendingTurn progress={pending} failure={failed} busy={busy}
              onRetry={() => submitQuestion(failed.payload)} />
          </View>
        )}
      </View>
    );
  }
  function screenBody(n) {
    if (n === "Case guide") return <CaseGuide state={state} language={language} busy={busy} act={doAct}
      onOpen={findFile} onAsk={onAsk} onUpload={addDocument} onUnlock={doc => setModal({ type: "unlock", doc })}
      family={{ members: api.familyMembers, invite: () => run(api.inviteFamily), remove: id => run(() => api.removeFamily(id)) }}
      copyText={value => run(() => copyText(value))} onError={setNotice} />;
    if (n === "Documents") {
      const archive = api.cases.find(item => item.isFamilyArchive);
      return (
        <FileManager
          state={state}
          routeFolder={location && tourIndex === null ? location.folderId : undefined}
          onFolderChange={location && tourIndex === null ? folderId => visit({ ...location, folderId }) : undefined}
          openArchive={archive && archive.id !== state.caseId ? () => run(() => selectCase(archive.id)) : null}
          onOpen={fileDetail}
          upload={addDocument}
          createFolder={name => doAct("createFolder", {name})}
          moveDocuments={(ids, folderId) => doAct("moveDocuments", {ids, folderId})}
          demoReceipt={addSampleReceipt}
          resetSample={confirmReset}
          busy={busy}
        />
      );
    }
    if (n === "Transactions")
      return (
        <Transactions
          headingRef={pageHeading}
          onAddDocument={() => addDocument()}
          exportText={(...args) => run(() => exportText(...args))}
          state={state}
          onOpen={rowDetail}
          selected={selected}
          setSelected={setSelected}
          busy={busy}
          askSelected={() => askSelected()}
          recategorize={() => setModal({ type: "category" })}
        />
      );
    if (n === "Chats")
      return (
        <Chats
          state={state}
          drafts={drafts}
          openChat={openChat}
        />
      );
    if (n === "Ask Tavomi") return answerPage();
    if (n === "Visit notes")
      return (
        <Notes
          state={state}
          edit={(note) => setModal({ type: "editNote", note })}
          preview={(note) => setModal({ type: "export", note })}
          remove={(n) => setModal({ type: "deleteNote", id: n.id })}
        />
      );
    if (n === "Take a Moment")
      return (
        <Support
          urgent={urgent}
          features={{
            ...features,
            support: { contacts: supportContacts, ...features?.support },
          }}
          language={language}
          setLanguage={setLanguage}
          back={() => go(beforePause.current)}
          playRecording={playRecording}
          stopRecordingPlayback={stopRecordingPlayback}
          onError={setNotice}
        />
      );
    if (n === "Case settings")
      return (
        <Settings
          state={state}
          act={doAct}
          signIn={() => run(signIn)}
          refreshPhoto={() => setModal({ type: "googlePhoto" })}
          features={features}
          language={language}
          chooseLanguage={() => setModal({ type: "language" })}
          tour={startTour}
          resetSample={confirmReset}
          busy={busy}
          notice={setNotice}
        />
      );
    return (
      <Overview
        state={state}
        onUpload={() => addDocument()}
        onFirstSteps={() => go("Case guide")}
        go={go}
        onFile={fileDetail}
        onRow={rowDetail}
        wide={wide}
        medium={medium}
        composer={composer(false)}
      />
    );
  }
  function modalBody() {
    if (!modal) return null;
    const t = state.transactions?.find((x) => x.id === modal.id),
      d = state.documents?.find((x) => x.id === modal.id);
    let title, body;
    if (modal.type === "googlePhoto" && !state.isDemo) {
      title = "Refresh Google photo";
      body = <GooglePhotoRefresh clientId={features.googleClientId} busy={busy} refreshPhoto={api.refreshGooglePhoto}
        onDone={picture => {
          if (picture) setPhotoRevision(revision => revision + 1);
          close();
          setNotice(picture ? "Google profile photo updated." : "Google didn’t provide a profile photo for this account.");
        }} />;
    }
    if (modal.type === "unlock") {
      title = "Unlock PDF";
      body = <UnlockForm busy={busy} onUnlock={async password => {
        const data = await run(() => api.unlockPdf(modal.doc.id, password, modal.doc.folderId));
        if (data) { close(); setNotice("Unlocked copy queued for local processing."); }
        return data;
      }} />;
    }
    if (modal.type === "row" && t) {
      title = t.name;
      body = <View style={{ gap: 12 }}>
        <TransactionDetail t={t} state={state} onFile={findFile} />
        <Button label="Ask about this payment" small icon="chat" onPress={() => askSelected([t.id])} />
      </View>;
    }
    if (modal.type === "file" && d) {
      const matchesSource = source => source.documentId === d.id &&
        (!location || !modal.locator || source.locator === modal.locator);
      const records = (state.transactions || []).filter(
        (x) => matchesSource(x) || x.evidence?.some(matchesSource),
      );
      title = d.name;
      body = (
        <View style={{ gap: 13 }}>
          {d.locked && <UnlockForm busy={busy} onUnlock={async password => {
            const data = await run(() => api.unlockPdf(d.id, password, d.folderId));
            if (data) { close(); setNotice("Unlocked copy queued for local processing."); }
            return data;
          }} />}
          <DocumentPreview key={state.caseId + ":" + d.id} document={d} locator={modal.locator}
            loadPreview={api.loadPreview} />
          <View style={wrap}>
            <Tag label={String(d.status || "Added")} tone={d.status === "review" ? "warning" : "accent"} />
            {d.panMatch && (
              <Tag
                label={
                  "PAN matches this record" +
                  (d.panOwner ? " · " + d.panOwner : "")
                }
              />
            )}
          </View>
          {d.detail && <T color={C.muted}>{d.detail}</T>}
          {modal.locator && (
            <T weight="600">Source location · {modal.locator}</T>
          )}
          {!!records.length && (
            <>
              <T weight="600">Referenced transactions</T>
              {records.map((tx) => (
                <TransactionRow key={tx.id} item={tx} onOpen={rowDetail} />
              ))}
            </>
          )}
        </View>
      );
    }
    if (modal.type === "language") {
      title = "Conversation language";
      body = (
        <View style={{ gap: 9 }}>
          <T color={C.muted}>
            Choose the language for your questions and spoken answers.
          </T>
          {Object.entries(languages).map(([k, l]) => (
            <Button
              key={k}
              label={l + " · " + { en: "English", ta: "Tamil", hi: "Hindi" }[k]}
              selected={language === k}
              onPress={() => {
                setLanguage(k);
                close();
              }}
            />
          ))}
        </View>
      );
    }
    if (modal.type === "receiptChoices") {
      const matches = modal.receipts;
      title = matches.length ? "Which receipt?" : "No matching receipt";
      body = <View style={{gap:10}}>
        <T>{matches.length ? "Choose the source to open." : "The records in this case have no linked receipt for that request."}</T>
        {matches.map(({doc,locator}) => <Button key={doc.id} label={doc.name} onPress={() => fileDetail(doc,locator)} />)}
        {!matches.length && <Button label="View documents" onPress={() => go("Documents")} />}
      </View>;
    }
    if (modal.type === "supportChoice") {
      title = "Go at your pace";
      body = <View style={{gap: 16}}>
        <T>These records can be a lot to go through. You can take a private pause, or come back to just one payment.</T>
        <View style={wrap}><Button label="Continue my case" onPress={close}/><Button kind="primary" icon="leaf" label="Take a Moment" onPress={() => pause(false)}/></View>
      </View>;
    }
    if (modal.type === "demoUpload") {
      title = "Add a fictional record";
      body = <View style={{gap: 16}}>
        <T>This demo workspace is for sample documents. Use your signed-in family case for personal statements and receipts.</T>
        <View style={wrap}>
          <Button label="Cancel" onPress={close} />
          <Button kind="primary" icon="upload" label="Choose a fictional file" onPress={() => {const {folderId,replaces}=modal; close(); run(() => upload(true, folderId, replaces));}} />
        </View>
      </View>;
    }
    if (modal.type === "more") {
      title = "More";
      body = (
        <View>
          <NavItem name="Switch workspace" icon="folder" go={() => run(showPicker)} />
          {!side && [...primary, ...secondary].map(([n, i]) => (
            <NavItem
              key={n}
              name={n}
              icon={i}
              selected={screen === n}
              go={go}
            />
          ))}
          {!side && <NavItem name="Case tour" icon="help" go={startTour} />}
          <View style={{ borderTopColor: C.line, borderTopWidth: 1, marginTop: 8, paddingTop: 8 }}>
            <WorkspaceExit isDemo={state.isDemo} onPress={() => run(signOut)} disabled={busy} />
          </View>
        </View>
      );
    }
    if (modal.type === "category") {
      title = "Change selected category";
      body = (
        <View style={{ gap: 12 }}>
          <T color={C.muted}>
            Apply a family category to {selected.length} selected entries. The
            original evidence remains available.
          </T>
          <View style={wrap}>
            {categories.map((k) => (
              <Button
                key={k}
                label={purposes[k]}
                disabled={busy}
                onPress={async () => {
                  if (
                    await doAct("categorize", { ids: selected, category: k })
                  ) {
                    close();
                    setSelected([]);
                    setNotice("Family category saved.");
                  }
                }}
              />
            ))}
          </View>
        </View>
      );
    }
    if (modal.type === "editNote") {
      title = modal.note?.id ? "Edit visit note" : "Prepare a visit note";
      body = (
        <NoteEditor
          note={modal.note}
          onSave={async (note) => {
            if (await doAct("saveNote", note)) {
              close();
              go("Visit notes");
              setNotice("Visit note saved.");
            }
          }}
        />
      );
    }
    if (modal.type === "export") {
      title = "Preview and export";
      body = (
        <ExportPreview
          note={modal.note}
          state={state}
          exportText={(...args) =>
            run(async () => {
              await exportText(...args);
              return true;
            })
          }
          onDone={() => {
            close();
            setNotice("Visit note prepared for download.");
          }}
        />
      );
    }
    if (modal.type === "resetSample") {
      title = "Start the sample again?";
      body = (
        <View style={{ gap: 14 }}>
          <T color={C.muted}>
            This opens a fresh copy of the fictional case. Answers, notes and
            files from this demo visit are left behind.
          </T>
          <View style={wrap}>
            <Button label="Cancel" onPress={close} />
            <Button
              kind="primary"
              label="Start again"
              disabled={busy}
              onPress={() => {
                close();
                void run(resetSample);
              }}
            />
          </View>
        </View>
      );
    }
    if (modal.type === "deleteAnswer" || modal.type === "deleteNote") {
      const isAnswer = modal.type === "deleteAnswer";
      title = "Delete this " + (isAnswer ? "answer" : "note") + "?";
      body = (
        <View style={{ gap: 14 }}>
          <T color={C.muted}>
            {isAnswer
              ? "This removes the question and its answer from this chat."
              : "This removes the saved visit note from this workspace."}
          </T>
          <View style={wrap}>
            <Button label="Keep it" onPress={close} />
            <Button
              kind="primary"
              label={"Delete " + (isAnswer ? "answer" : "note")}
              onPress={async () => {
                const next = await doAct(
                  modal.type,
                  isAnswer ? { answerId: modal.id } : { id: modal.id },
                );
                if (next) {
                  close();
                  if (!isAnswer) go("Visit notes");
                  else if (!next.answers.some((a) => chatOf(a) === chatId)) go("Chats");
                }
              }}
            />
          </View>
        </View>
      );
    }
    return title ? (
      <Overlay title={title} onClose={close} wide={wide} reader={modal.type === "file"} recordingDock={recordingDock(false)}
        webHeaderHeight={Platform.OS === "web" && (modal.type === "file" || modal.type === "row")
          ? webHeaderHeight ?? headerMinHeight : undefined}>
        {body}
      </Overlay>
    ) : null;
  }
  const [heading, description] = meta[screen] || meta.Overview;
  const picture = state.isDemo ? null : state.userPicture;
  const pageGutter = side ? (medium ? 23 : 37) : 15;
  const showChatComposer = (screen === "Chats" || inChat) && tourIndex === null;
  const pageWidth = showChatComposer ? 840 : 1240;
  return (
    <KeyboardAvoidingView
      style={{
        flex: 1,
        backgroundColor: C.white,
        paddingTop: inset.top,
        paddingLeft: inset.left,
        paddingRight: inset.right,
      }}
      behavior={Platform.OS === "ios" ? "padding" : undefined}
    >
      <StatusBar barStyle="dark-content" backgroundColor={C.white} />
      <View style={{ flex: 1, flexDirection: "row" }}>
        {side && (
          <Sidebar
            screen={screen}
            go={go}
            tour={startTour}
            onSkip={() => focusTourHeading(pageHeading.current)}
            isDemo={state.isDemo}
            more={() => setModal({ type: "more" })}
          />
        )}
        <View style={{ flex: 1, minWidth: 0 }}>
          <View
            onLayout={Platform.OS === "web" ? e => setWebHeaderHeight(e.nativeEvent.layout.height) : undefined}
            style={{
              ...row,
              paddingHorizontal: side ? 30 : tightHeader ? 10 : 16,
              minHeight: headerMinHeight,
              justifyContent: "space-between",
              gap: tightHeader ? 4 : 10,
              borderBottomWidth: 1,
              borderBottomColor: C.line,
            }}
          >
            {side ? (
              <View style={{ ...row, gap: 8, flex: 1, minWidth: 0 }}>
                <Hit label="Switch workspace" onPress={() => run(showPicker)} disabled={busy}
                  style={{ ...row, gap: 7, minHeight: 42, flexShrink: 1 }}>
                  <Icon name="folder" size={16} color={C.accent} />
                  <T size={13} weight="600" color={C.ink} numberOfLines={1} style={{ flexShrink: 1 }}>
                    {state.caseName || "Family workspace"}
                  </T>
                  <Icon name="down" size={12} color={C.muted} />
                </Hit>
                <Icon name="right" size={11} color={C.faint} />
                <T size={12} weight="600">
                  {screen}
                </T>
              </View>
            ) : (
              <Hit label="Switch workspace" onPress={() => run(showPicker)} disabled={busy}
                style={{ ...row, minHeight: 44, gap: 3, flexShrink: 1 }}>
                {tightHeader ? <Mark size={32} /> : <Brand />}
                <Icon name="down" size={12} color={C.muted} />
              </Hit>
            )}
            <View style={{ ...row, gap: width < 440 ? 4 : 13 }}>
              {screen === "Overview" && tourIndex === null && (
                <Hit label="Start case tour" onPress={startTour}
                  style={{ ...row, gap: 6, minHeight: 44, minWidth: 40, justifyContent: "center", paddingHorizontal: 3 }}>
                  <Icon name="help" size={16} color={C.accent} />
                  {!tightHeader && <T size={12} weight="600" color={C.accent}>{width < 600 ? "Tour" : "Take a tour"}</T>}
                </Hit>
              )}
              {state.isDemo && (
                <View
                  style={{
                    ...row,
                    gap: 6,
                    borderWidth: 1,
                    borderColor: C.line,
                    backgroundColor: C.lavender,
                    paddingHorizontal: 9,
                    paddingVertical: 4,
                    borderRadius: 20,
                  }}
                >
                  <View
                    style={{
                      width: 6,
                      height: 6,
                      borderRadius: 3,
                      backgroundColor: C.accent,
                    }}
                  />
                  <T size={10} weight="600" color={C.accent}>
                    {tightHeader ? "Demo" : "Fictional demo"}
                  </T>
                </View>
              )}
              <AccountAvatar key={state.userId + ":" + (picture || "") + ":" + photoRevision}
                name={state.userName} picture={picture} onPress={() => go("Case settings")} />
            </View>
          </View>
          <ScrollView
            ref={scroll}
            testID={screen === "Chats" ? "chat-list-scroll" : inChat ? "chat-thread-scroll" : undefined}
            style={{ flex: 1 }}
            keyboardShouldPersistTaps="handled"
            contentContainerStyle={{
              alignItems: "center",
              paddingHorizontal: pageGutter,
              paddingTop: side ? 25 : 19,
              paddingBottom: (side ? 32 : 18) + (voice.active && !showChatComposer ? 64 : 0),
            }}
          >
            <View
              style={{ width: "100%", maxWidth: pageWidth, gap: wide ? 19 : 15 }}
            >
              {screen !== "Transactions" && <View
                style={{
                  ...row,
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 12,
                }}
              >
                <View style={{ flex: 1, gap: 3 }}>
                  <T
                    ref={pageHeading}
                    {...(Platform.OS === "web" ? { tabIndex: -1 } : {})}
                    accessibilityRole="header"
                    size={screen === "Overview" ? (wide ? 23 : 19) : (wide ? 31 : 27)}
                    weight="600"
                    style={{ letterSpacing: screen === "Overview" ? -0.5 : -1.2 }}
                  >
                    {heading}
                  </T>
                  <T size={wide ? 13 : 12} color={C.muted}>
                    {screen === "Overview" && !side && state.caseName ? state.caseName : description}
                  </T>
                </View>
                {(screen === "Overview" && Boolean(state.documents?.length || state.transactions?.length)) && (
                  <Button
                    label={side ? "Add document" : "Add file"}
                    icon="plus"
                    kind="light"
                    small={!side}
                    onPress={() => addDocument()}
                  />
                )}
              </View>}
              {!!(error || notice) && (
                <View
                  accessibilityLiveRegion="polite"
                  style={{
                    ...row,
                    gap: 8,
                    borderRadius: 8,
                    padding: 10,
                    backgroundColor: error ? "#fff3dc" : C.pale,
                  }}
                >
                  <Icon name="info" size={15} color={error ? "#865213" : C.accent} />
                  <T style={{ flex: 1 }} size={12}>
                    {String(notice || error?.message || error)}
                  </T>
                </View>
              )}
              {tourIndex !== null && tourSteps[tourIndex].screen === screen && (
                <CaseTour
                  index={tourIndex}
                  wide={side}
                  back={tourBack}
                  skip={() => endTour(false)}
                  next={() => tourIndex < tourSteps.length - 1 ? tourStep(tourIndex + 1) : endTour(true)}
                />
              )}
              <TourScreen.Provider
                key={state.userId + ":" + state.caseId}
                value={tourIndex !== null ? tourSteps[tourIndex].screen : null}
              >
                <PageMotion scene={screen}>
                  <renderContext.Provider value={screenBody}>
                    {children(screen, tourOrigin.current?.screen)}
                  </renderContext.Provider>
                </PageMotion>
              </TourScreen.Provider>
            </View>
          </ScrollView>
          {showChatComposer && (
            <View style={{
              alignItems: "center",
              paddingHorizontal: pageGutter,
              paddingTop: 8,
              paddingBottom: (side ? Math.max(12, inset.bottom) : 8) + (voice.active && !modal ? 56 : 0),
            }}>
              <View style={{ width: "100%", maxWidth: pageWidth, gap: 5 }}>
                <View testID="chat-scope" style={{ ...wrap, justifyContent: "space-between" }}>
                  <Tag label={chatScopeLabel(selectedIds)} />
                  {!!selectedIds.length && (
                    <Button small kind="quiet" label="Search all records" disabled={busy || voice.active || voice.transcribing}
                      onPress={() => saveDraft(draftId, { selectedIds: [] })} />
                  )}
                </View>
                {composer(true)}
              </View>
            </View>
          )}
          {!side && (
            <PhoneNavigation
              screen={screen}
              go={go}
              more={() => setModal({ type: "more" })}
              bottom={inset.bottom}
              onLayout={e => setNavigationHeight(e.nativeEvent.layout.height)}
            />
          )}
        </View>
      </View>
      {!modal && recordingDock(!side)}
      {modalBody()}
    </KeyboardAvoidingView>
  );
}
