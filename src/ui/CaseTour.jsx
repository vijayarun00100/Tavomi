import React, { createContext, useContext, useEffect, useRef } from "react";
import { AccessibilityInfo, Platform, View } from "react-native";
import { C, Hit, Icon, T, row } from "./Design";

export const tourSteps = [
  {
    screen: "Overview",
    title: "Start with a question",
    body: "Choose the microphone to dictate with Wispr Flow in Tamil, Hindi or English. Review the words in the question field, then send.",
  },
  {
    screen: "Documents",
    title: "Bring the record behind a payment",
    body: "Choose a file to add a statement or receipt. When Tavomi finds a payment, you can open the record it came from.",
  },
  {
    screen: "Transactions",
    title: "Trace a payment to its source",
    body: "Search for a name, date or reference. Open a matching payment to see what the statement says and what still needs proof.",
  },
  {
    screen: "Saved answers",
    title: "Pick up a question later",
    body: "Search for a question you’ve asked. Open its saved answer to check the evidence again after you add a receipt.",
  },
  {
    screen: "Visit notes",
    title: "Get ready for a visit",
    body: "Choose New note to write down what to ask at the bank, insurer or shop. You can edit the note and preview it before sharing.",
  },
];

export const TourScreen = createContext(null);

// The overlay follows the live control through scrolling and resizing.
export function TourRing({ screen, radius = 9 }) {
  const active = useContext(TourScreen);
  if (screen !== active) return null;
  return (
    <View
      testID="tour-target"
      pointerEvents="none"
      aria-hidden
      importantForAccessibility="no-hide-descendants"
      style={{
        position: "absolute", top: -3, right: -3, bottom: -3, left: -3,
        borderWidth: 2, borderColor: C.accent, borderRadius: radius + 3,
      }}
    />
  );
}

export function TourControl({ screen, children }) {
  return (
    <View style={{ position: "relative" }}>
      {children}
      <TourRing screen={screen} />
    </View>
  );
}

export function focusTourHeading(node) {
  if (!node) return;
  if (Platform.OS === "web") node.focus?.({ preventScroll: true });
  else AccessibilityInfo.sendAccessibilityEvent(node, "focus");
}

export function CaseTour({ index, wide, next, back, skip }) {
  const { screen, title, body } = tourSteps[index];
  const count = tourSteps.length;
  const heading = useRef(null);
  useEffect(() => {
    const id = requestAnimationFrame(() => focusTourHeading(heading.current));
    return () => cancelAnimationFrame(id);
  }, [index, count, screen, title, body]);

  return (
    <View
      testID="case-tour-coach"
      style={{
        backgroundColor: "#202745", borderRadius: 16,
        paddingHorizontal: wide ? 24 : 16, paddingTop: wide ? 14 : 8,
        paddingBottom: wide ? 19 : 13, gap: 4,
      }}
    >
      <View style={{ ...row, justifyContent: "space-between", gap: 8 }}>
        <View style={{ ...row, gap: 10 }}>
          <Icon name="help" color="#c9c2ff" size={16} />
          <T size={12} weight="600" color="#ebe8ff">Case tour · {index + 1} of {count}</T>
          <View aria-hidden style={{ ...row, gap: 3 }}>
            {tourSteps.map((item, i) => (
              <View key={item.screen} style={{
                width: i === index ? 16 : 6, height: 4, borderRadius: 2,
                backgroundColor: i <= index ? "#bcb1ff" : "#606681",
              }} />
            ))}
          </View>
        </View>
        <Hit label="Skip tour" onPress={skip} style={{ ...row, minHeight: 40, gap: 5, paddingHorizontal: 4 }}>
          <T size={12} color="#e8e9f2">Skip tour</T>
          <Icon name="x" color="#d4d6e5" size={13} />
        </Hit>
      </View>
      <View style={{
        flexDirection: wide ? "row" : "column", alignItems: wide ? "center" : "stretch",
        justifyContent: "space-between", gap: wide ? 22 : 9,
      }}>
        <View style={{ gap: 4, flexShrink: 1, maxWidth: 670 }}>
          <T
            ref={heading}
            {...(Platform.OS === "web"
              ? { tabIndex: -1 }
              : { accessible: true, accessibilityLabel: `Case tour. Step ${index + 1} of ${count}. ${screen}. ${title}. ${body}` })}
            accessibilityRole="header"
            size={wide ? 23 : 20}
            weight="600"
            color={C.white}
            style={{ letterSpacing: -0.45 }}
          >{title}</T>
          <T size={wide ? 14 : 13} color="#d9dceb">{body}</T>
        </View>
        <View style={{ ...row, alignSelf: wide ? "center" : "flex-end", gap: 9 }}>
          {index > 0 && (
            <Hit label="Back" onPress={back} style={{ ...row, minHeight: 42, paddingHorizontal: 10 }}>
              <T size={13} weight="600" color="#e8e9f2">Back</T>
            </Hit>
          )}
          <Hit label={index === count - 1 ? "Finish tour" : "Next"} onPress={next}
            style={{ ...row, gap: 8, minHeight: 42, paddingHorizontal: 16, borderRadius: 10, backgroundColor: "#eeebff" }}>
            <T size={13} weight="700" color="#332978">{index === count - 1 ? "Finish tour" : "Next"}</T>
            <Icon name={index === count - 1 ? "check" : "arrow"} color="#41358f" size={15} />
          </Hit>
        </View>
      </View>
    </View>
  );
}
