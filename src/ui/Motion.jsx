import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { AccessibilityInfo, Animated, Easing, Platform, View } from "react-native";
import { C, Mark } from "./Design";

export function useMotionAllowed() {
  const [allowed, setAllowed] = useState(false);
  useEffect(() => {
    if (Platform.OS === "web" && typeof window.matchMedia === "function") {
      const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
      const sync = () => setAllowed(!preference.matches);
      sync();
      preference.addEventListener?.("change", sync);
      return () => preference.removeEventListener?.("change", sync);
    }
    let active = true;
    AccessibilityInfo.isReduceMotionEnabled().then(reduced => { if (active) setAllowed(!reduced); }).catch(() => {});
    const subscription = AccessibilityInfo.addEventListener("reduceMotionChanged", reduced => setAllowed(!reduced));
    return () => { active = false; subscription.remove(); };
  }, []);
  return allowed;
}

export function PageMotion({ scene, children, style }) {
  const progress = useRef(new Animated.Value(1)).current;
  const allowed = useMotionAllowed();
  useLayoutEffect(() => {
    if (!allowed) { progress.setValue(1); return; }
    progress.setValue(0);
    const entrance = Animated.timing(progress, {
      toValue: 1, duration: 175, easing: Easing.out(Easing.cubic), useNativeDriver: Platform.OS !== "web",
      isInteraction: false,
    });
    entrance.start();
    return () => entrance.stop();
  }, [scene, allowed, progress]);
  return (
    <Animated.View style={[style, {
      opacity: progress.interpolate({ inputRange: [0, 1], outputRange: [0.86, 1] }),
      transform: [{ translateY: progress.interpolate({ inputRange: [0, 1], outputRange: [5, 0] }) }],
    }]}>{children}</Animated.View>
  );
}

export function OpeningApp() {
  return (
    <View accessible accessibilityRole="progressbar" accessibilityLabel="Opening Tavomi"
      style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: C.white }}>
      <Mark size={72} />
    </View>
  );
}
