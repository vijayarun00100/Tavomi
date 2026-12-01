import React, { useEffect, useState } from "react";
import { Linking, TextInput, View } from "react-native";
import {
  Button,
  C,
  Hit,
  Icon,
  T,
  Tile,
  box,
  row,
  wrap,
} from "./Design";
import { Panel, field } from "./Records";
import { languages } from "./Overview";
import { GoogleEntry } from "../GoogleEntry";

export function Support({
  urgent,
  features,
  language,
  setLanguage,
  back,
  playRecording,
  stopRecordingPlayback,
  onError,
}) {
  const [contacts, setContacts] = useState(urgent),
    [transcript, setTranscript] = useState(null),
    [playing, setPlaying] = useState(null);
  const support = features?.support || {};
  const recordings = (support.recordings || []).filter(
    (r) =>
      String(r.language).toLowerCase().split("-")[0] === language ||
      String(r.language).toLowerCase() ===
        { en: "english", ta: "tamil", hi: "hindi" }[language],
  );
  useEffect(
    () => () => {
      stopRecordingPlayback?.();
    },
    [stopRecordingPlayback],
  );
  async function playback(r) {
    if (playing === r.url) {
      stopRecordingPlayback?.();
      setPlaying(null);
      return;
    }
    try {
      setPlaying(r.url);
      await playRecording(r.url, (err) => {
        setPlaying(null);
        if (err) onError(err.message || "Recording stopped.");
      });
    } catch (e) {
      setPlaying(null);
      onError(e.message || "Unable to play this recording.");
    }
  }
  const directory = (
    <View style={{ gap: 8 }}>
      <T size={15} weight="600">
        Human support in India
      </T>
      {(support.contacts || []).map((c) => (
        <View
          key={c.name}
          style={{
            gap: 7,
            borderTopWidth: 1,
            borderTopColor: C.line,
            paddingVertical: 9,
          }}
        >
          <T weight="600">{c.name}</T>
          <View style={wrap}>
            {c.phone && (
              <Button
                label={"Call " + c.phone}
                onPress={() =>
                  Linking.openURL("tel:" + String(c.phone).replace(/[^+\d]/g, "")).catch((e) =>
                    onError(e.message),
                  )
                }
              />
            )}{" "}
            {c.url && (
              <Button
                small
                kind="quiet"
                label="Official information"
                onPress={() =>
                  Linking.openURL(c.url).catch((e) => onError(e.message))
                }
              />
            )}
          </View>
        </View>
      ))}
      {!support.contacts?.length && (
        <T color={C.muted}>
          If there is immediate danger, reach your local emergency services or
          someone nearby who can stay with you.
        </T>
      )}
    </View>
  );
  return (
    <View style={{ gap: 16 }}>
      <View style={[box, { padding: 23, gap: 10, backgroundColor: C.white }]}>
        <Tile icon="leaf" size={42} />
        <T display size={29}>
          {urgent ? "Reach a person now" : "Take your time."}
        </T>
        <T color={C.text}>
          {urgent
            ? "If you might act on these feelings soon, call emergency services or ask someone nearby to stay with you while you get help."
            : "You can pause here. Your place in the case is saved, and this pause stays outside the financial history."}
        </T>
        {urgent && directory}
        <View style={wrap}>
          <Button label="Back to my question" icon="arrow" onPress={back} />
          {!urgent && (
            <Button
              label="Talk to someone"
              kind="quiet"
              onPress={() => setContacts(!contacts)}
            />
          )}
        </View>
      </View>
      {!urgent && contacts && (
        <Panel title="Talk to someone">{directory}</Panel>
      )}
      {!!(support.recordings || []).length && <Panel title="Listen in your language">
        <View style={wrap}>
          {Object.entries(languages).map(([k, l]) => (
            <Button
              key={k}
              small
              label={l}
              selected={language === k}
              onPress={() => {
                stopRecordingPlayback?.();
                setPlaying(null);
                setLanguage(k);
              }}
            />
          ))}
        </View>
        {recordings.length ? (
          recordings.map((r) => (
            <View
              key={r.url}
              style={{
                gap: 8,
                borderTopWidth: 1,
                borderTopColor: C.line,
                paddingVertical: 10,
              }}
            >
              <T size={16} weight="600">
                {r.name}
              </T>
              <T color={C.muted}>
                {r.clinician} · {languages[language]} ·{" "}
                {Math.floor(r.seconds / 60)}m {r.seconds % 60}s
              </T>
              <View style={wrap}>
                <Button
                  icon={playing === r.url ? "stop" : "play"}
                  label={
                    playing === r.url ? "Stop recording" : "Play recording"
                  }
                  onPress={() => playback(r)}
                />
                <Button
                  label={
                    transcript === r.url ? "Hide transcript" : "Read transcript"
                  }
                  onPress={() =>
                    setTranscript(transcript === r.url ? null : r.url)
                  }
                />
              </View>
              {transcript === r.url && <T selectable>{r.transcript}</T>}
            </View>
          ))
        ) : (
          <T color={C.muted}>
            A clinician recording in this language is currently unavailable.
          </T>
        )}
      </Panel>}
    </View>
  );
}

export function GooglePhotoRefresh({ clientId, busy, refreshPhoto, onDone }) {
  const [error, setError] = useState("");
  async function refresh(credential) {
    setError("");
    try {
      const result = await refreshPhoto(credential);
      if (result) onDone(result.userPicture);
    } catch (cause) {
      setError(cause?.message || "Couldn’t refresh your Google photo. Try again.");
    }
  }
  return (
    <View style={{ gap: 14 }}>
      <T color={C.text}>Choose the Google account you use for this workspace.</T>
      <GoogleEntry clientId={clientId} busy={busy} onCredential={refresh}>
        <Button label="Continue with Google" disabled={busy} onPress={() => refresh()} />
      </GoogleEntry>
      {!!error && <T accessibilityLiveRegion="polite" color={C.text}>{error}</T>}
    </View>
  );
}

export function Settings({
  state,
  act,
  signIn,
  refreshPhoto,
  features,
  language,
  chooseLanguage,
  tour,
  resetSample,
  busy,
  notice,
}) {
  const [caseName, setCaseName] = useState(state.caseName || ""),
    [pan, setPan] = useState(""),
    [panOwner, setPanOwner] = useState("");
  return (
    <View style={{ gap: 16 }}>
      <Panel title="Case details">
        <T size={12} color={C.muted} weight="600">
          Case name
        </T>
        <TextInput
          accessibilityLabel="Case name"
          style={field}
          value={caseName}
          onChangeText={setCaseName}
          maxLength={80}
        />
        <View style={wrap}>
          <Button
            label="Save case name"
            disabled={
              busy || !caseName.trim() || caseName.trim() === state.caseName
            }
            onPress={() => act("caseName", { caseName: caseName.trim() })}
          />
        </View>
        <T size={12} color={C.muted}>
          {state.isDemo
            ? "This workspace contains fictional example records."
            : "Your case and original files are private to your account."}
        </T>
        {!state.isDemo && features?.google && (
          <View style={wrap}><Button label="Refresh Google photo" onPress={refreshPhoto} disabled={busy} /></View>
        )}
        {state.isDemo && (
          <Button
            label="Sign in with Google"
            disabled={!features?.google}
            onPress={signIn}
          />
        )}
        {Boolean(features?.aiProvider) && (
          <T size={12} color={C.muted}>
            The answer service receives redacted questions and relevant excerpts. Identity documents and private images are processed locally.
          </T>
        )}
        {Boolean(features?.speechProvider) && (
          <T size={12} color={C.muted}>
            Read aloud sends the answer’s text to a speech service. Tavomi does not keep the audio.
          </T>
        )}
        {state.isDemo && !features?.google && (
          <T size={12} color={C.muted}>
            Google sign-in is unavailable in this deployment.
          </T>
        )}
      </Panel>
      <Panel title="Conversation language">
        <View style={wrap}>
          <Button
            icon="globe"
            label={languages[language] || "English"}
            onPress={chooseLanguage}
          />
        </View>
        <T size={13} color={C.muted}>
          Tavomi keeps the controls in English and uses your chosen language for
          spoken answers.
        </T>
      </Panel>
      <Panel title="Optional PAN match">
        <T color={C.muted}>
          Add a PAN to find matching identifiers in this case’s authorised
          records. You can continue using the case without one.
        </T>
        {state.panMasked && (
          <T weight="600">
            On file · {state.panMasked}
            {state.panOwner ? " · " + state.panOwner : ""}
          </T>
        )}
        <T size={12} weight="600">
          Whose PAN is this?
        </T>
        <TextInput
          accessibilityLabel="Whose PAN is this?"
          style={field}
          value={panOwner}
          onChangeText={setPanOwner}
          placeholder="Person or organisation"
          placeholderTextColor={C.muted}
        />
        <TextInput
          accessibilityLabel="Optional PAN"
          style={field}
          value={pan}
          onChangeText={(v) => setPan(v.toUpperCase())}
          secureTextEntry
          autoCapitalize="characters"
          autoCorrect={false}
          maxLength={10}
          placeholder="10-character PAN"
          placeholderTextColor={C.muted}
        />
        <View style={wrap}>
          <Button
            label="Match PAN to records"
            disabled={
              busy || !panOwner.trim() || !/^[A-Z]{5}[0-9]{4}[A-Z]$/.test(pan)
            }
            onPress={async () => {
              const updated = await act("pan", {
                pan,
                panOwner: panOwner.trim(),
              });
              if (updated) {
                setPan("");
                notice("PAN match checked.");
              }
            }}
          />
        </View>
        {(state.documents || [])
          .filter((d) => d.panMatch)
          .map((d) => (
            <T key={d.id} size={12} color={C.accent}>
              PAN matches this record · {d.name}
            </T>
          ))}
        {(state.panMatches || []).map((match, i) => (
          <T key={i} size={12} color={C.accent}>
            {typeof match === "string"
              ? match
              : match.name || match.label || match.documentName}
          </T>
        ))}
      </Panel>
      <Panel title="Help">
        <View style={wrap}>
          <Button label="Replay the case tour" icon="help" onPress={tour} />
          {state.isDemo && (
            <Button label="Reset sample" onPress={resetSample} disabled={busy} />
          )}
        </View>
      </Panel>
    </View>
  );
}
