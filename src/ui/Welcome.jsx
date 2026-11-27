import React, { useRef, useState } from "react";
import {
  ActivityIndicator,
  Image,
  Platform,
  ScrollView,
  TextInput,
  View,
  useWindowDimensions,
} from "react-native";
import Svg, { Path } from "react-native-svg";
import { GoogleEntry } from "../GoogleEntry";
import familyPhoto from "../assets/family-records.jpg";
import { C, Hit, Icon, Mark, T, Tile, row } from "./Design";

const photoSource =
  typeof familyPhoto === "string" ? { uri: familyPhoto } : familyPhoto;
const surface = { flex: 1, backgroundColor: C.white };

function Wordmark({ small = false }) {
  return (
    <View style={{ ...row, gap: small ? 8 : 10, alignSelf: "flex-start" }}>
      <Mark size={small ? 31 : 38} />
      <T size={small ? 25 : 30} weight="600" style={{ letterSpacing: -1.65 }}>
        Tavomi
      </T>
    </View>
  );
}

function GoogleMark() {
  return (
    <Svg
      width={19}
      height={19}
      viewBox="0 0 48 48"
      accessible={false}
      aria-hidden
    >
      <Path
        fill="#4285F4"
        d="M43.6 24.5c0-1.4-.1-2.7-.4-4H24v7.6h11a9.4 9.4 0 0 1-4.1 6.1v5.1h6.7c3.9-3.5 6-8.6 6-14.8z"
      />
      <Path
        fill="#34A853"
        d="M24 44c5.5 0 10.1-1.8 13.6-4.7l-6.7-5.1c-1.8 1.2-4.1 1.9-6.9 1.9-5.3 0-9.8-3.5-11.4-8.2H5.7v5.3C9.1 39.6 16 44 24 44z"
      />
      <Path
        fill="#FBBC05"
        d="M12.6 27.9c-.4-1.2-.6-2.5-.6-3.9s.2-2.7.6-3.9v-5.3H5.7A19.7 19.7 0 0 0 3.6 24c0 3.3.8 6.4 2.1 9.2l6.9-5.3z"
      />
      <Path
        fill="#EA4335"
        d="M24 11.9c3 0 5.6 1 7.7 3l5.8-5.8A19.6 19.6 0 0 0 24 4C16 4 9.1 8.4 5.7 14.8l6.9 5.3C14.2 15.4 18.7 11.9 24 11.9z"
      />
    </Svg>
  );
}

function FormAction({
  label,
  onPress,
  primary = false,
  icon,
  google = false,
  disabled = false,
  loading = false,
}) {
  const color = primary ? C.white : C.ink;
  return (
    <Hit
      label={label}
      onPress={onPress}
      disabled={disabled || loading}
      style={{
        ...row,
        width: "100%",
        minHeight: 51,
        gap: 11,
        paddingVertical: 12,
        paddingHorizontal: 16,
        justifyContent: "center",
        borderRadius: 12,
        borderWidth: 1,
        borderColor: primary ? C.accent : "#cfd3e1",
        backgroundColor: primary ? C.accent : C.white,
      }}
    >
      {loading ? (
        <ActivityIndicator size="small" color={color} />
      ) : google ? (
        <GoogleMark />
      ) : icon ? (
        <Icon name={icon} size={18} color={color} weight={1.9} />
      ) : null}
      <T size={15} color={color} weight="600">
        {label}
      </T>
    </Hit>
  );
}

function ErrorNote({ message }) {
  const text = typeof message === "string" ? message : message?.message;
  if (!text) return null;
  return (
    <View
      style={{
        ...row,
        alignItems: "flex-start",
        gap: 8,
        borderRadius: 10,
        padding: 11,
        backgroundColor: "#fff1ee",
      }}
    >
      <Icon name="info" color="#8a392b" size={17} />
      <T
        accessibilityRole="alert"
        size={13}
        color="#7c3329"
        style={{ flex: 1 }}
      >
        {text}
      </T>
    </View>
  );
}

function PhotoPanel({ desktop, height, narrow }) {
  return (
    <View
      style={{
        flex: desktop ? 1.05 : undefined,
        width: desktop ? undefined : "100%",
        height: desktop
          ? Math.min(735, Math.max(530, height - 94))
          : narrow
            ? 267
            : 330,
        minWidth: 0,
        borderRadius: desktop ? 30 : 19,
        overflow: "hidden",
        backgroundColor: "#e6d6c0",
      }}
    >
      <Image
        source={photoSource}
        accessibilityLabel="Two women reviewing a family bank statement and receipts together at home."
        accessible
        resizeMode="cover"
        style={{ width: "100%", height: "100%" }}
      />
      <View
        style={{
          position: "absolute",
          left: desktop ? 22 : 12,
          right: desktop ? 22 : 12,
          bottom: desktop ? 22 : 12,
        }}
      >
        <View
          style={{
            ...row,
            alignSelf: "flex-start",
            maxWidth: "100%",
            gap: 10,
            backgroundColor: "#fffdf8",
            paddingHorizontal: desktop ? 15 : 12,
            paddingVertical: desktop ? 12 : 9,
            borderRadius: 13,
          }}
        >
          <Tile icon="waves" size={desktop ? 36 : 30} />
          <View style={{ flexShrink: 1 }}>
            <T
              size={10}
              weight="700"
              color={C.muted}
              style={{ letterSpacing: 0.65 }}
            >
              EXAMPLE VOICE QUESTION
            </T>
            <T size={desktop ? 14 : 12} weight="600">
              “Who received these monthly payments?”
            </T>
          </View>
        </View>
      </View>
    </View>
  );
}

export function Welcome({
  googleEnabled = null,
  googleClientId,
  busy = false,
  error,
  onGoogle,
  onDemo,
  onRetry,
  platformHint,
}) {
  const { width, height, fontScale } = useWindowDimensions();
  const [action, setAction] = useState(null);
  const actionLock = useRef(false);
  async function run(kind, task, credential) {
    if (actionLock.current || busy) return;
    actionLock.current = true;
    setAction(kind);
    try {
      await task(credential);
    } finally {
      actionLock.current = false;
      setAction(null);
    }
  }
  const pending = !!busy || !!action;
  const desktop = width >= 850 && fontScale < 1.7;
  const narrow = width < 430;
  const heading = desktop ? (width > 1150 ? 66 : 51) : narrow ? 43 : 54;
  return (
    <ScrollView
      testID="welcome-screen"
      style={surface}
      keyboardShouldPersistTaps="handled"
      contentContainerStyle={{
        flexGrow: 1,
        justifyContent: desktop ? "center" : "flex-start",
      }}
    >
      <View
        style={{
          width: "100%",
          maxWidth: 1420,
          alignSelf: "center",
          flexDirection: desktop ? "row" : "column",
          alignItems: desktop ? "center" : "stretch",
          gap: desktop ? (width > 1150 ? 76 : 43) : 28,
          paddingHorizontal: desktop
            ? width > 1150
              ? 64
              : 34
            : narrow
              ? 22
              : 40,
          paddingVertical: desktop ? 34 : 22,
        }}
      >
        <View
          style={{
            flex: desktop ? 0.92 : undefined,
            minWidth: 0,
            gap: desktop ? 0 : 28,
            paddingLeft: desktop && width > 1250 ? 22 : 0,
          }}
        >
          <Wordmark />
          <View
            style={{
              marginTop: desktop ? (height > 750 ? 75 : 44) : 0,
              maxWidth: 540,
            }}
          >
            <T
              accessibilityRole="header"
              display
              size={heading}
              style={{
                lineHeight: Math.round(heading * 1.07),
                letterSpacing: desktop ? -2.8 : -1.7,
              }}
            >
              Trace your family’s financial records.
            </T>
            <T
              color={C.muted}
              size={desktop ? 18 : 16}
              style={{
                marginTop: desktop ? 22 : 15,
                lineHeight: desktop ? 27 : 24,
                maxWidth: 455,
              }}
            >
              Ask about a payment in Tamil, Hindi or English. Tavomi shows where
              it appears on a statement and helps you work out whom to contact.
            </T>
          </View>
          <View
            style={{
              width: "100%",
              maxWidth: 370,
              gap: 10,
              marginTop: desktop ? 30 : 0,
            }}
          >
            {googleEnabled ? (
              <GoogleEntry
                clientId={googleClientId}
                onCredential={(credential) =>
                  run("google", onGoogle, credential)
                }
                busy={pending}
              >
                <FormAction
                  label="Continue with Google"
                  google
                  disabled={pending}
                  loading={action === "google"}
                  onPress={() => run("google", onGoogle)}
                />
              </GoogleEntry>
            ) : (
              <FormAction label="Continue with Google" google disabled />
            )}
            <FormAction
              label="Explore demo"
              primary
              icon="arrow"
              disabled={pending}
              loading={action === "demo"}
              onPress={() => run("demo", onDemo)}
            />
            {(googleEnabled === false || !!platformHint) && (
              <T
                size={12}
                color={C.muted}
                style={{ lineHeight: 18, marginTop: 2 }}
              >
                {platformHint ||
                  "Google sign-in is unavailable in this build. You can try the demo without an account."}
              </T>
            )}
            <ErrorNote message={error} />
            {!!error && !!onRetry && (
              <FormAction
                label="Retry connection"
                icon="history"
                disabled={pending}
                loading={action === "retry"}
                onPress={() => run("retry", onRetry)}
              />
            )}
          </View>
        </View>
        <PhotoPanel desktop={desktop} height={height} narrow={narrow} />
      </View>
    </ScrollView>
  );
}

export default Welcome;

function WorkspaceRow({ item, sample, disabled, onSelect }) {
  return (
    <Hit
      label={`Open ${item.name}`}
      onPress={() => onSelect(item.id)}
      disabled={disabled}
      style={{
        ...row,
        gap: 13,
        minHeight: 83,
        borderBottomWidth: 1,
        borderColor: C.line,
        paddingVertical: 15,
        paddingHorizontal: 3,
      }}
    >
      <Tile
        icon={sample ? "file" : "folder"}
        bg={sample ? "#fff2df" : C.lavender}
        color={sample ? "#81501a" : C.accent}
        size={45}
      />
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <T size={16} weight="600">
          {item.name}
        </T>
        <T size={12} color={C.muted}>
          {item.isFamilyArchive
            ? "Private sample · Four years of statements and payslips"
            : sample
            ? "Fictional sample records"
            : (item.role || "Family workspace").replace(/^./, (c) =>
                c.toUpperCase(),
              )}
        </T>
      </View>
      <Icon name="right" size={17} color={C.muted} />
    </Hit>
  );
}

export function WorkspacePicker({
  cases = [],
  isDemo = false,
  sampleCaseId,
  loading = false,
  busy = false,
  error,
  onSelect,
  onCreate,
  onMore,
  onRetry,
}) {
  const { width, fontScale } = useWindowDimensions();
  const wide = width >= 820 && fontScale < 1.55;
  const [name, setName] = useState("");
  const [invalid, setInvalid] = useState("");
  const [focused, setFocused] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const submitLock = useRef(false);
  const input = useRef(null);
  const pending = loading || !!busy || submitting;
  async function create() {
    if (pending || submitLock.current) return;
    const trimmed = name.trim();
    if (!trimmed || /[\u0000-\u001F]/.test(trimmed)) {
      setInvalid("Enter a workspace name on one line.");
      input.current?.focus();
      return;
    }
    submitLock.current = true;
    setSubmitting(true);
    try {
      await onCreate(trimmed);
    } catch (failure) {
      setInvalid(
        failure?.message || "We couldn’t create that workspace. Try again.",
      );
    } finally {
      submitLock.current = false;
      setSubmitting(false);
    }
  }
  return (
    <ScrollView
      testID="workspace-picker"
      style={surface}
      keyboardShouldPersistTaps="handled"
      contentContainerStyle={{ flexGrow: 1 }}
    >
      <View
        style={{
          width: "100%",
          maxWidth: 1190,
          alignSelf: "center",
          paddingHorizontal: wide ? 52 : 22,
          paddingTop: wide ? 27 : 17,
          paddingBottom: 40,
        }}
      >
        <View
          style={{
            ...row,
            justifyContent: "space-between",
            gap: 12,
            paddingBottom: wide ? 24 : 15,
            borderBottomWidth: 1,
            borderColor: C.line,
          }}
        >
          <Wordmark small />
          <Hit
            label="More"
            disabled={pending}
            onPress={onMore}
            style={{ ...row, minHeight: 44, paddingHorizontal: 7, gap: 7 }}
          >
            <T weight="600" color={C.muted}>
              More
            </T>
            <Icon name="menu" color={C.muted} size={16} />
          </Hit>
        </View>
        <View
          style={{
            paddingTop: wide ? 63 : 34,
            paddingBottom: wide ? 34 : 24,
            gap: 10,
          }}
        >
          <T
            accessibilityRole="header"
            display
            size={wide ? 49 : 36}
            style={{ letterSpacing: -1.5, lineHeight: wide ? 57 : 42 }}
          >
            Choose a workspace
          </T>
          <T color={C.muted} size={wide ? 17 : 15} style={{ maxWidth: 610 }}>
            {isDemo
              ? "Explore sample records or create a guest workspace. Only use fictional files in this demo."
              : "Open your family’s records or start a separate workspace for another set of documents."}
          </T>
        </View>
        <ErrorNote message={error} />
        {!!error && !!onRetry && (
          <Hit
            label="Retry"
            disabled={pending}
            onPress={onRetry}
            style={{
              ...row,
              alignSelf: "flex-start",
              minHeight: 44,
              paddingHorizontal: 6,
            }}
          >
            <T color={C.accent} weight="600">
              Retry
            </T>
          </Hit>
        )}
        <View
          style={{
            flexDirection: wide ? "row" : "column",
            alignItems: "flex-start",
            gap: wide ? 48 : 27,
            marginTop: error ? 15 : 0,
          }}
        >
          <View
            style={{
              flex: wide ? 1.18 : undefined,
              width: wide ? undefined : "100%",
              minWidth: 0,
              paddingTop: 5,
            }}
          >
            <T
              accessibilityRole="header"
              size={19}
              weight="600"
              style={{
                paddingBottom: 12,
                borderBottomWidth: 1,
                borderColor: C.line,
              }}
            >
              Your workspaces
            </T>
            {loading ? (
              <View style={{ ...row, gap: 9, paddingVertical: 20 }}>
                <ActivityIndicator size="small" color={C.accent} />
                <T color={C.muted} accessibilityLiveRegion="polite">
                  Loading workspaces…
                </T>
              </View>
            ) : cases.length ? (
              cases.map((item) => (
                <WorkspaceRow
                  key={item.id}
                  item={item}
                  sample={!!item.isSampleCase || item.id === sampleCaseId}
                  disabled={pending}
                  onSelect={onSelect}
                />
              ))
            ) : (
              !error && (
                <T color={C.muted} style={{ marginVertical: 18 }}>
                  Your first workspace will appear here after you create it.
                </T>
              )
            )}
          </View>
          <View
            style={{
              flex: wide ? 0.85 : undefined,
              width: wide ? undefined : "100%",
              minWidth: 0,
              backgroundColor: "#f5f3ff",
              borderWidth: 1,
              borderColor: "#dedaf2",
              borderRadius: 19,
              padding: wide ? 25 : 19,
              gap: 12,
            }}
          >
            <Tile icon="folder" size={42} bg="#e8e3ff" />
            <T
              accessibilityRole="header"
              size={22}
              weight="600"
              style={{ letterSpacing: -0.45 }}
            >
              Create a workspace
            </T>
            <T size={13} color={C.muted}>
              Start with an empty folder for statements, receipts and questions.
            </T>
            <T size={13} weight="600" style={{ marginTop: 6 }}>
              Workspace name
            </T>
            <TextInput
              ref={input}
              accessibilityLabel="Workspace name"
              placeholder="e.g. Family records"
              placeholderTextColor="#69758c"
              maxLength={120}
              onFocus={() => setFocused(true)}
              onBlur={() => setFocused(false)}
              value={name}
              onChangeText={(value) => {
                setName(value);
                if (invalid) setInvalid("");
              }}
              onSubmitEditing={create}
              editable={!pending}
              returnKeyType="done"
              underlineColorAndroid="transparent"
              style={{
                minHeight: 48,
                paddingHorizontal: 13,
                paddingVertical: 11,
                backgroundColor: C.white,
                borderWidth: 1.5,
                borderRadius: 10,
                borderColor: invalid
                  ? "#9c4232"
                  : focused
                    ? C.accent
                    : "#babbd3",
                fontSize: 16,
                color: C.ink,
                ...(Platform.OS === "web" ? { outlineStyle: "none" } : {}),
              }}
            />
            <ErrorNote message={invalid} />
            <FormAction
              label="Create workspace"
              icon="plus"
              primary
              onPress={create}
              disabled={pending}
              loading={submitting}
            />
          </View>
        </View>
      </View>
    </ScrollView>
  );
}
