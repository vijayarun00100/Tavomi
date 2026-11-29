import React, { useEffect, useMemo, useRef } from "react";
import {
  ActivityIndicator,
  Animated,
  Easing,
  Platform,
  StyleSheet,
  View,
} from "react-native";
import { C, Hit, Icon, T, row } from "./Design";
import { useMotionAllowed } from "./Motion";

export function VoiceStage({
  starting,
  transcribing,
  disabled,
  onPress,
  compact = false,
  inline = false,
  transcriber,
}) {
  const waiting = starting || transcribing;
  // Without a transcriber the button only focuses the field, for an installed dictation app.
  const flowLabel = Platform.OS === "web" ? "Dictate" : "Use Wispr Flow";
  const readyLabel = !transcriber ? flowLabel : inline ? "Speak" : "Tap to speak";
  return (
    <Hit
      label="Start voice input"
      accessibilityHint={transcriber ? `Record a question for ${transcriber}` : "Focus the question field to dictate using installed Wispr Flow"}
      disabled={disabled || waiting}
      onPress={onPress}
      style={[styles.start, compact && styles.smallStart, inline && styles.inlineStart]}
    >
      {waiting ? (
        <ActivityIndicator size="small" color="white" />
      ) : (
        <Icon name="mic" color="white" size={inline ? 16 : 20} weight={2} />
      )}
      <T size={inline ? 13 : compact ? 14 : 16} weight="600" color="white">
        {starting
          ? "Opening mic…"
          : transcribing
            ? "Transcribing…"
            : readyLabel}
      </T>
    </Hit>
  );
}

const barCount = 11;
const barHeight = 16;
const restingHeight = 2.5;
const meterInterval = 64;
const useNativeDriver = Platform.OS !== "web";

function LevelMeter({ microphoneLevel }) {
  const motionAllowed = useMotionAllowed();
  const scales = useMemo(
    () => Array.from({ length: barCount }, () => new Animated.Value(restingHeight / barHeight)),
    [],
  );
  useEffect(() => {
    scales.forEach(scale => scale.setValue(restingHeight / barHeight));
    if (!motionAllowed) return;

    let history = Array(barCount).fill(restingHeight);
    function sample() {
      // The adapters supply four times RMS. On this scale -42 dB is about -54 dBFS.
      const level = microphoneLevel.current;
      const intensity = level > 0 ? Math.max(0, Math.min(1, 1 + 20 * Math.log10(level) / 42)) : 0;
      const height = restingHeight + intensity * (barHeight - restingHeight);
      const next = [...history.slice(1), Math.round(height * 4) / 4];
      next.forEach((target, i) => {
        if (target === history[i]) return;
        Animated.timing(scales[i], {
          toValue: target / barHeight,
          duration: meterInterval - 8,
          easing: Easing.out(Easing.quad),
          isInteraction: false,
          useNativeDriver,
        }).start();
      });
      history = next;
    }
    sample();
    const timer = setInterval(sample, meterInterval);
    return () => {
      clearInterval(timer);
      scales.forEach(scale => scale.stopAnimation());
    };
  }, [microphoneLevel, motionAllowed, scales]);
  return (
    <View
      testID="voice-level-meter"
      accessible={false}
      aria-hidden
      importantForAccessibility="no-hide-descendants"
      style={styles.meter}
    >
      {scales.map((scaleY, index) => (
        <Animated.View
          key={index}
          testID="voice-level-bar"
          style={[styles.bar, { transform: [{ scaleY }] }]}
        />
      ))}
    </View>
  );
}

export function RecordingDock({ microphoneLevel, bottom, focusControls, onCancel, onFinish }) {
  // A ref guards two taps in the same frame before the recorder changes phase.
  const decided = useRef(false);
  const finishButton = useRef(null);
  const cancelRef = useRef(onCancel);
  cancelRef.current = onCancel;
  function choose(action) {
    if (decided.current) return;
    decided.current = true;
    action();
  }
  useEffect(() => {
    if (Platform.OS !== "web") return;
    if (focusControls) finishButton.current?.focus({ preventScroll: true });
    const escape = (event) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      event.preventDefault();
      choose(cancelRef.current);
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [focusControls]);
  return (
    <View pointerEvents="box-none" style={[styles.anchor, { bottom }]}>
      <View testID="recording-dock" style={styles.dock}>
        <View testID="recording-pill" pointerEvents="none" style={styles.pill} />
        <Hit
          label="Cancel recording"
          accessibilityHint="Discard this recording and keep your earlier draft"
          onPress={() => choose(onCancel)}
          style={styles.target}
        >
          <View style={[styles.circle, styles.cancel]}>
            <Icon name="x" size={15} weight={2.5} color="white" />
          </View>
        </Hit>
        <LevelMeter microphoneLevel={microphoneLevel} />
        <Hit
          ref={finishButton}
          label="Stop microphone"
          accessibilityHint="Finish recording and review the transcript"
          onPress={() => choose(onFinish)}
          style={styles.target}
        >
          <View style={[styles.circle, styles.done]}>
            <Icon name="check" size={15} weight={2.5} color="#171717" />
          </View>
        </Hit>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  start: {
    ...row,
    alignSelf: "center",
    justifyContent: "center",
    gap: 10,
    minHeight: 54,
    paddingHorizontal: 24,
    paddingVertical: 10,
    backgroundColor: C.accent,
    borderRadius: 27,
  },
  smallStart: { minHeight: 44, paddingHorizontal: 18, borderRadius: 22 },
  inlineStart: { gap: 6, paddingHorizontal: 13 },
  anchor: {
    position: "absolute",
    left: 0,
    right: 0,
    alignItems: "center",
    zIndex: 10,
  },
  // The visible capsule is inset inside the two full-size touch targets.
  dock: { ...row, height: 44 },
  pill: {
    position: "absolute",
    top: 5, bottom: 5, left: 5, right: 5,
    backgroundColor: "#090909",
    borderRadius: 17,
    boxShadow: "0 2px 6px rgba(16, 18, 24, 0.19)",
  },
  target: {
    alignItems: "center",
    justifyContent: "center",
    width: 44,
    height: 44,
    borderRadius: 22,
  },
  circle: {
    alignItems: "center",
    justifyContent: "center",
    width: 24,
    height: 24,
    borderRadius: 12,
  },
  cancel: { backgroundColor: "#494844" },
  done: { backgroundColor: "#fff" },
  meter: { ...row, height: 20, gap: 2, paddingHorizontal: 2 },
  bar: { width: 2.5, height: barHeight, borderRadius: 1.25, backgroundColor: "white" },
});
