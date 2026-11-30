import { useCallback, useEffect, useRef, useState } from "react";
import { Platform } from "react-native";

const screens = {
  Overview: "overview",
  Documents: "documents",
  Transactions: "transactions",
  Chats: "chats",
  "Visit notes": "visit-notes",
  "Case guide": "case-guide",
  "Case settings": "settings",
  "Take a Moment": "take-a-moment",
  "Ask Tavomi": "chats",
};

function workspacePath({ stage, caseId, screen, chatId, folderId, record }) {
  if (stage === "welcome") return "/";
  if (stage === "picker") return "/workspaces";
  const page = `/workspaces/${encodeURIComponent(caseId)}/${screens[screen]}`;
  const thread = screen === "Ask Tavomi" ? `/${encodeURIComponent(chatId || "new")}` : "";
  const folder = screen === "Documents" && folderId ? `/folders/${encodeURIComponent(folderId)}` : "";
  const evidence = record ? `/${record.type === "file" ? "document" : "transaction"}/${encodeURIComponent(record.id)}` : "";
  return page + thread + folder + evidence;
}

function readLocation() {
  const path = window.location.pathname.replace(/\/$/, "");
  if (!path) return { stage: "welcome" };
  if (path === "/workspaces") return { stage: "picker" };
  const invalid = { stage: "invalid" };
  // Strip the evidence suffix first so a reader can sit over either a page or a chat.
  const evidence = /\/(document|transaction)\/([^/]+)$/.exec(path);
  const page = evidence ? path.slice(0, evidence.index) : path;
  const folder = /^(\/workspaces\/[\w-]+\/documents)\/folders\/([^/]+)$/.exec(page);
  const parts = /^\/workspaces\/([\w-]+)(?:\/([\w-]+))?(?:\/([^/]+))?$/.exec(folder ? folder[1] : page);
  if (!parts) return invalid;
  const [, caseId, slug = "overview", thread] = parts;
  const screen = slug === "chats" && thread ? "Ask Tavomi" : Object.keys(screens).find(name => screens[name] === slug);
  if (!screen || (thread && screen !== "Ask Tavomi")) return invalid;
  try {
    const entry = window.history.state?.tavomiRecord;
    const record = evidence ? {
      type: evidence[1] === "document" ? "file" : "row",
      id: decodeURIComponent(evidence[2]),
      entry,
    } : null;
    return {
      stage: "workspace", caseId, screen, record,
      chatId: thread && thread !== "new" ? decodeURIComponent(thread) : null,
      folderId: folder ? decodeURIComponent(folder[2]) : null,
    };
  } catch {
    return invalid;
  }
}

export function useWorkspaceLocation() {
  const nextEntry = useRef(0);
  const [location, setLocation] = useState(() => Platform.OS === "web" ? readLocation() : null);
  useEffect(() => {
    if (Platform.OS !== "web") return;
    const restore = () => setLocation(readLocation());
    window.addEventListener("popstate", restore);
    return () => window.removeEventListener("popstate", restore);
  }, []);

  const visit = useCallback((target, replace = false) => {
    if (Platform.OS !== "web") return;
    const path = workspacePath(target);
    const samePath = path === window.location.pathname;
    if (samePath && !target.record) return;
    const entry = target.record && (samePath ? window.history.state?.tavomiRecord : `${performance.timeOrigin}:${++nextEntry.current}`);
    window.history[replace || samePath ? "replaceState" : "pushState"]({ tavomiRecord: entry }, "", path);
    setLocation(readLocation());
    return entry;
  }, []);

  const closeRecord = () => {
    if (window.history.state?.tavomiRecord) window.history.back();
    else visit({ ...location, record: null }, true);
  };

  return { location, visit, closeRecord };
}
