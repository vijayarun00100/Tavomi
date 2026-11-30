import React, { useId } from "react";
import {
  Image,
  Platform,
  Pressable,
  Text,
  View,
} from "react-native";
import Svg, {
  Circle,
  Defs,
  Ellipse,
  G,
  Line,
  LinearGradient,
  Path,
  Polygon,
  RadialGradient,
  Rect,
  Stop,
  Text as SvgText,
} from "react-native-svg";
import tavomiMark from "../assets/tavomi-mark.png";

// Metro resolves bundled media to a native asset ID; Vite resolves it to a URL.
const imageSource = (asset) =>
  typeof asset === "string" ? { uri: asset } : asset;

export const C = {
  ink: "#101e3e",
  text: "#344562",
  muted: "#52647e",
  faint: "#657391",
  line: "#dce2ed",
  accent: "#5245d6",
  lavender: "#f0eeff",
  pale: "#f6f8fc",
  white: "#ffffff",
};
const font = Platform.select({
  ios: "System",
  android: "sans-serif",
  default: '"Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
});
const serif = Platform.select({
  ios: "Georgia",
  android: "serif",
  default: 'Georgia, "Times New Roman", serif',
});
export const row = { flexDirection: "row", alignItems: "center" };
export const wrap = { ...row, flexWrap: "wrap", gap: 8 };
export const box = {
  backgroundColor: C.white,
  borderColor: C.line,
  borderWidth: 1,
  borderRadius: 16,
};
export function T({
  children,
  size = 14,
  weight = "400",
  color = C.ink,
  style,
  display = false,
  ...props
}) {
  return (
    <Text
      {...props}
      style={[
        {
          fontFamily: display ? serif : font,
          fontSize: size,
          lineHeight: Math.round(size * 1.43),
          fontWeight: weight,
          color,
        },
        style,
      ]}
    >
      {children}
    </Text>
  );
}
const paths = {
  calendar: "M4 5h16v16H4z M4 10h16 M8 3v5 M16 3v5",
  download: "M12 3v12 M7 10l5 5 5-5 M4 16v4h16v-4",
  filter: "M3 5h18l-7 8v5l-4 2v-7z",
  inflow: "M18 5 6 17 M6 8v9h9",
  outflow: "M6 18 18 6 M9 6h9v9",
  repeat: "M3 10a6 6 0 016-6h10 M16 1l3 3-3 3 M21 14a6 6 0 01-6 6H5 M8 17l-3 3 3 3",
  grid: "M3.5 3.5h7v7h-7z M13.5 3.5h7v7h-7z M3.5 13.5h7v7h-7z M13.5 13.5h7v7h-7z",
  folder:
    "M3 7V5.5A1.5 1.5 0 014.5 4h5l2.5 3h7.5a1.5 1.5 0 011.5 1.5v10a1.5 1.5 0 01-1.5 1.5h-15A1.5 1.5 0 013 18.5V7z",
  rows: "M4 5h16 M4 12h16 M4 19h16 M8 3v4 M16 10v4 M9 17v4",
  history: "M3 10a9 9 0 119 11 M3 4v6h6 M12 7v5l3 2",
  note: "M5 3h10l4 4v14H5z M14 3v5h5 M8 12h8 M8 16h6",
  heart:
    "M20.5 5.8a5 5 0 00-7.1 0L12 7.2l-1.4-1.4a5 5 0 00-7.1 7.1L12 21l8.5-8.1a5 5 0 000-7.1z",
  leaf: "M5 19c1-6 5-10 12-12 M6 16C2 10 8 4 20 3c1 11-5 17-12 15",
  help: "M8 9a4 4 0 018 0c0 3-4 3-4 6 M12 18h.01 M22 12a10 10 0 11-20 0 10 10 0 0120 0z",
  settings:
    "M9 3h6l1 3 3 .7 2 3-2.1 2.3.2 3.1L17 18l-2 .2-1.5 2.8h-4L8 18.3 5 18l-2-3 1.4-2.9L3 10l2-3 3-.8z M15 12a3 3 0 11-6 0 3 3 0 016 0z",
  shield:
    "M12 2.5l8 3v6c0 5.7-4.5 8.8-8 10.1-3.5-1.3-8-4.4-8-10.1v-6z M8.5 11.8l2.2 2.2 4.8-4.8",
  plus: "M12 5v14 M5 12h14",
  arrow: "M4 12h15 M13 6l6 6-6 6",
  up: "M12 19V5 M6 11l6-6 6 6",
  right: "M9 5l7 7-7 7",
  down: "M6 9l6 6 6-6",
  keyboard: "M3 5.5h18v13H3z M6 9h.1 M9 9h.1 M12 9h.1 M15 9h.1 M18 9h.1 M6 12h.1 M9 12h.1 M12 12h.1 M15 12h.1 M18 12h.1 M8 15h8",
  mic: "M9 5a3 3 0 016 0v7a3 3 0 01-6 0z M5.5 10.5V12a6.5 6.5 0 0013 0v-1.5 M12 18.5V22 M9 22h6",
  waves: "M3 10v4 M7.5 6v12 M12 3v18 M16.5 6v12 M21 10v4",
  file: "M5 2.8h9l5 5V21H5z M14 3v5h5 M8.5 12h7 M8.5 16h5",
  exit: "M10 4H5v16h5 M9 12h12 M17 8l4 4-4 4",
  chat: "M21 11.5c0 4.7-4 8.2-9.2 8.2-1.2 0-2.4-.2-3.5-.6L3 21l1.6-4.6A7.6 7.6 0 013 11.5c0-4.6 4-8.2 9-8.2s9 3.6 9 8.2z",
  arrows: "M4 7h15 M15 3l4 4-4 4 M20 17H5 M9 13l-4 4 4 4",
  gold: "M4 17l2-6h6l2 6z M12 17l2-6h5l2 6z M8 10l2-6h6l2 6z",
  search: "M17 17l4.5 4.5 M19 10.5a8.5 8.5 0 11-17 0 8.5 8.5 0 0117 0z",
  clock: "M22 12a10 10 0 11-20 0 10 10 0 0120 0z M12 6v6l4 2",
  check: "M4.5 12l5 5 10-10",
  x: "M6 6l12 12 M18 6L6 18",
  upload: "M12 16V3 M6.5 8.5L12 3l5.5 5.5 M4 15v5h16v-5",
  copy: "M8 8h12v13H8z M4 16V3h12",
  save: "M5 3h14v18l-7-4-7 4z",
  like: "M4 10h4v11H4z M8 11l5-8c2 0 3 1 2 5l-.5 2h5a2 2 0 012 2l-1.5 7a2 2 0 01-2 2H8z",
  unlike:
    "M4 14h4V3H4z M8 13l5 8c2 0 3-1 2-5l-.5-2h5a2 2 0 002-2l-1.5-7a2 2 0 00-2-2H8z",
  trash: "M3 6h18 M9 6V3h6v3 M6 6l1 15h10l1-15 M10 10v7 M14 10v7",
  play: "M7 4l13 8-13 8z",
  stop: "M6 6h12v12H6z",
  globe:
    "M22 12a10 10 0 11-20 0 10 10 0 0120 0z M2 12h20 M12 2c5 5 5 15 0 20-5-5-5-15 0-20z",
  edit: "M14 5l5 5 M4 20l5-1L21 7l-5-5L4 14z",
  wallet: "M20 7H5a2 2 0 010-4h13v4 M4 6v13h16V7 M15 11h6v4h-6z",
  dot: "M6 12h.01 M12 12h.01 M18 12h.01",
  menu: "M3 6h18 M3 12h18 M3 18h18",
  volume: "M3 9h4l6-5v16l-6-5H3z M16 8c3 2 3 6 0 8 M19 5c5 4 5 10 0 14",
  lock: "M5 10h14v11H5z M8 10V7a4 4 0 018 0v3",
  bank: "M2 9l10-6 10 6H2z M5 11v7 M10 11v7 M15 11v7 M19 11v7 M3 21h18",
  info: "M22 12a10 10 0 11-20 0 10 10 0 0120 0z M12 11v6 M12 7h.01",
};
export function Icon({ name, color = C.accent, size = 19, weight = 1.65 }) {
  return (
    <Svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      accessible={false}
      aria-hidden
    >
      <Path
        d={paths[name] || paths.file}
        fill="none"
        stroke={color}
        strokeWidth={weight}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </Svg>
  );
}
export function DocumentMatchBadge({ size = 17 }) {
  return (
    <Svg testID="document-match-badge" width={size} height={size} viewBox="0 0 24 24"
      accessible={false} aria-hidden style={{ flexShrink: 0 }}>
      <Path fill="#B57A09" stroke="#B57A09" strokeWidth={0.65} strokeLinejoin="round"
        d="m12 1 2.76 2.13 3.48-.03 1.04 3.32 2.84 2.01-1.09 3.31 1.09 3.31-2.84 2.01-1.04 3.32-3.48-.03L12 22.48l-2.76-2.13-3.48.03-1.04-3.32-2.84-2.01 1.09-3.31-1.09-3.31 2.84-2.01L5.76 3.1l3.48.03Z" />
      <Path d="m7.35 11.85 3.05 3.05 6.4-6.65" fill="none"
        stroke="#fff" strokeWidth={2.35} strokeLinecap="round" strokeLinejoin="round" />
    </Svg>
  );
}
export function Mark({ size = 36 }) {
  return (
    <Image
      source={imageSource(tavomiMark)}
      accessible={false}
      aria-hidden
      resizeMode="cover"
      style={{
        width: size,
        height: size,
        borderRadius: Math.round(size * 0.23),
      }}
    />
  );
}
export function Hit({
  children,
  onPress,
  style,
  label,
  selected = false,
  disabled = false,
  ...props
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ selected, disabled }}
      disabled={disabled}
      onPress={onPress}
      style={(s) => [
        style,
        s.hovered && { opacity: 0.91 },
        Platform.OS === "web" &&
          s.focused && {
            outlineColor: C.accent,
            outlineWidth: 2,
            outlineStyle: "solid",
            outlineOffset: 2,
          },
        s.pressed && { opacity: 0.7 },
        disabled && { opacity: 0.52 },
      ]}
      {...props}
    >
      {children}
    </Pressable>
  );
}
export function Button({
  label,
  icon,
  onPress,
  kind = "light",
  small = false,
  disabled = false,
  selected = false,
  style,
}) {
  const main = kind === "primary",
    quiet = kind === "quiet",
    pigment = main ? C.white : C.accent;
  return (
    <Hit
      label={label}
      onPress={onPress}
      disabled={disabled}
      selected={selected}
      style={[
        {
          ...row,
          justifyContent: "center",
          gap: 7,
          paddingHorizontal: quiet ? 2 : small ? 11 : 15,
          paddingVertical: small ? 6 : 9,
          minHeight: small ? 32 : 40,
          borderWidth: quiet ? 0 : 1,
          borderColor: main ? C.accent : selected ? "#a99ff4" : C.line,
          borderRadius: 8,
          backgroundColor: main
            ? C.accent
            : quiet
              ? "transparent"
              : selected
                ? C.lavender
                : C.white,
        },
        style,
      ]}
    >
      {icon && <Icon name={icon} size={small ? 15 : 17} color={pigment} />}
      <T size={small ? 12 : 13} weight="600" color={pigment}>
        {label}
      </T>
    </Hit>
  );
}
export function Tile({ icon, color = C.accent, bg = C.lavender, size = 40 }) {
  return (
    <View
      style={{
        width: size,
        height: size,
        borderRadius: Math.round(size * 0.27),
        backgroundColor: bg,
        alignItems: "center",
        justifyContent: "center",
      }}
    >
      <Icon name={icon} size={size * 0.48} color={color} />
    </View>
  );
}
export function Kicker({ children, color = C.muted }) {
  return (
    <T size={10} weight="700" color={color} style={{ letterSpacing: 1.55 }}>
      {children}
    </T>
  );
}
export function LedgerBackdrop({ wide }) {
  const id = "ledger-light-" + useId().replace(/[^\w-]/g, "");
  return (
    <View
      pointerEvents="none"
      accessible={false}
      importantForAccessibility="no-hide-descendants"
      style={{ position: "absolute", top: 0, right: 0, bottom: 0, left: 0 }}
    >
      <Svg width="100%" height="100%" accessible={false} aria-hidden>
        <Defs>
          <RadialGradient
            id={id}
            cx={wide ? "83%" : "92%"}
            cy={wide ? "52%" : "12%"}
            rx={wide ? "62%" : "65%"}
            ry={wide ? "133%" : "76%"}
          >
            <Stop offset="0" stopColor="#d6cdf6" />
            <Stop offset=".39" stopColor="#e5e1f9" />
            <Stop offset="1" stopColor="#f6f5fc" />
          </RadialGradient>
        </Defs>
        <Rect width="100%" height="100%" fill={`url(#${id})`} />
      </Svg>
    </View>
  );
}

export function LedgerArt({ width = 280 }) {
  const id = "ledger-" + useId().replace(/[^\w-]/g, "");
  return (
    <Svg
      accessible={false}
      aria-hidden
      width={width}
      height={width * 0.78}
      viewBox="0 0 330 258"
    >
      <Defs>
        <LinearGradient id={id + "-folio"} x1="0" y1="0" x2="1" y2="1">
          <Stop offset="0" stopColor="#aaa7e4" />
          <Stop offset="1" stopColor="#7472bf" />
        </LinearGradient>
        <LinearGradient id={id + "-paper"} x1="0" y1="0" x2="1" y2="1">
          <Stop offset="0" stopColor="#fefeff" />
          <Stop offset="1" stopColor="#e8eaf4" />
        </LinearGradient>
        <LinearGradient id={id + "-front"} x1="0" y1="0" x2="1" y2="1">
          <Stop offset="0" stopColor="#aba8ed" />
          <Stop offset="1" stopColor="#7974ca" />
        </LinearGradient>
      </Defs>
      <Ellipse
        cx="166"
        cy="225"
        rx="121"
        ry="13"
        fill="#726caa"
        opacity=".12"
      />
      <G rotation="-9" origin="157,153">
        <Path
          d="M35 84q0-7 8-7h64l13 12h135q8 0 8 8v109q0 8-8 8H43q-8 0-8-8z"
          fill={`url(#${id}-folio)`}
          stroke="#7471b3"
          strokeWidth="1.4"
        />
        <G rotation="2" origin="165,125">
          <Rect
            x="83"
            y="34"
            width="149"
            height="156"
            rx="4"
            fill="#e2e2ef"
            stroke="#c1c4da"
          />
          <Rect
            x="87"
            y="26"
            width="149"
            height="159"
            rx="4"
            fill={`url(#${id}-paper)`}
            stroke="#b8c0d8"
          />
          <Rect x="101" y="43" width="12" height="12" rx="3" fill="#7772bc" />
          <Path d="M104 50l2 2 4-5" fill="none" stroke="#fff" strokeWidth="1" />
          <SvgText
            x="119"
            y="52"
            fontSize="7.5"
            fontWeight="bold"
            fill="#464666"
            letterSpacing="1"
          >
            BANK STATEMENT
          </SvgText>
          <Line x1="101" x2="221" y1="65" y2="65" stroke="#cacddd" />
          <Rect x="102" y="75" width="45" height="3" rx="1.5" fill="#a9b0c9" />
          {[0, 1, 2, 3, 4].map((n) => (
            <G key={n}>
              <Rect
                x="102"
                y={89 + n * 13}
                width={35 + (n % 3) * 7}
                height="2.5"
                rx="1"
                fill="#c2c7db"
              />
              <Rect
                x="166"
                y={89 + n * 13}
                width="18"
                height="2.5"
                rx="1"
                fill="#c2c6d9"
              />
              <Rect
                x="198"
                y={89 + n * 13}
                width="22"
                height="2.5"
                rx="1"
                fill="#9da6c7"
              />
            </G>
          ))}
        </G>
        <Path
          d="M38 127q0-6 7-6h76l11 9h128q7 0 5 7l-16 76q-1 6-8 6H48q-7 0-8-8z"
          fill={`url(#${id}-front)`}
          stroke="#7876b7"
          strokeWidth="1.4"
        />
        <Path
          d="M46 129h74l11 9h125"
          fill="none"
          stroke="#c8c6f0"
          opacity=".68"
        />
        <Rect
          x="58"
          y="153"
          width="75"
          height="27"
          rx="3"
          fill="#eae8fa"
          stroke="#9591c0"
        />
        <SvgText
          x="66"
          y="169.5"
          fontSize="7"
          fontWeight="bold"
          fill="#535372"
          letterSpacing="1.2"
        >
          FAMILY RECORDS
        </SvgText>
      </G>
      <G rotation="12" origin="228,163">
        <Path
          d="M184 106h93v110l-5-3-5 3-5-3-5 3-5-3-5 3-5-3-5 3-5-3-5 3-5-3-5 3-5-3-5 3-5-3-5 3-5-3-4 3z"
          fill="#555578"
          opacity=".18"
          transform="translate(2 4)"
        />
        <Path
          d="M184 106h93v110l-5-3-5 3-5-3-5 3-5-3-5 3-5-3-5 3-5-3-5 3-5-3-5 3-5-3-5 3-5-3-5 3-5-3-4 3z"
          fill={`url(#${id}-paper)`}
          stroke="#bdc5dc"
        />
        <SvgText
          x="198"
          y="126"
          fontSize="8.5"
          letterSpacing="1.7"
          fontWeight="bold"
          fill="#545671"
        >
          RECEIPT
        </SvgText>
        <Line
          x1="196"
          y1="135"
          x2="265"
          y2="135"
          stroke="#b9bbcf"
          strokeDasharray="3 2"
        />
        {[0, 1, 2].map((n) => (
          <G key={n}>
            <Rect
              x="197"
              y={145 + 10 * n}
              width={25 + 4 * n}
              height="2.5"
              rx="1"
              fill="#b9bdd2"
            />
            <Rect
              x="250"
              y={145 + 10 * n}
              width="13"
              height="2.5"
              rx="1"
              fill="#b9bdd2"
            />
          </G>
        ))}
        <Circle
          cx="246"
          cy="187"
          r="12"
          stroke="#857ab1"
          fill="none"
          strokeWidth="1.2"
        />
        <Circle
          cx="246"
          cy="187"
          r="9"
          stroke="#aea2cb"
          fill="none"
          strokeWidth=".6"
        />
        <Path
          d="M241 187l4 3 6-8"
          fill="none"
          stroke="#8673ae"
          strokeWidth="1.5"
        />
      </G>
      <G rotation="9" origin="252,110">
        <Path
          d="M245 111V93a5 5 0 0110 0v26a3 3 0 01-6 0V99"
          stroke="#817c9e"
          strokeWidth="3"
          fill="none"
          strokeLinecap="round"
        />
        <Path
          d="M245 111V93a5 5 0 0110 0"
          stroke="#cac1dc"
          strokeWidth="1"
          fill="none"
        />
      </G>
    </Svg>
  );
}
