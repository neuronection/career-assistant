import { create } from "zustand";
import * as uniApi from "@/api/universities";
import type { ChatSession } from "@/types/wire";
import type { ChatCvAttachment, ChatMessage } from "@/types";

export type ChatMode = "bubble" | "docked";

/** Composer entry: the wire shape plus a client-only marker for
 * route-driven attaches — the open Studio CV's chip may be REPLACED by
 * the next opened CV while the conversation has not started (manual
 * chips, without the marker, are never touched by that swap). */
export type ComposerCvAttachment = ChatCvAttachment & { auto?: boolean };

const CHAT_MODE_KEY = "ca:chat:mode";

function loadPersistedChatMode(): ChatMode {
  if (typeof localStorage === "undefined") return "bubble";
  return localStorage.getItem(CHAT_MODE_KEY) === "docked" ? "docked" : "bubble";
}

/** True only when the user actually picked a surface (the switcher, the
 *  dock's close, an "Ask AI" gesture) — never for the implicit default. */
function chatModeWasChosen(): boolean {
  if (typeof localStorage === "undefined") return false;
  const raw = localStorage.getItem(CHAT_MODE_KEY);
  return raw === "bubble" || raw === "docked";
}

function persistChatMode(mode: ChatMode) {
  if (typeof localStorage === "undefined") return;
  localStorage.setItem(CHAT_MODE_KEY, mode);
}

/** Effective surface for a route. CV Studio pages are workspaces first:
 *  without an explicit user choice the sidepanel chatbot stays closed
 *  there and the floating launcher stands in — a chosen mode (switcher,
 *  dock close, "Ask AI") always wins. */
export function effectiveChatMode(
  state: { chatMode: ChatMode; chatModeChosen: boolean },
  pathname: string,
): ChatMode {
  if (state.chatMode === "docked" && !state.chatModeChosen && pathname.startsWith("/cv")) {
    return "bubble";
  }
  return state.chatMode;
}

interface ChatState {
  sessions: ChatSession[];
  activeSessionId: string | null;
  messages: ChatMessage[];
  /** Chat surface mode: floating bubble launcher or docked resizable
   * side column ( review — one chatbot, three shapes: bubble,
   *  docked, page). The page stays route-based (/chat). Bubble is the
   *  no-preference default: no assistant panel takes page width until the
   *  user opens it or explicitly chooses the dock. */
  chatMode: ChatMode;
  /** Whether the user explicitly chose the surface. Unchosen keeps the
   *  workspace defaults (CV Studio opens without the sidepanel chatbot). */
  chatModeChosen: boolean;
  /** Whether the bubble panel is expanded — transient, never persisted.
   *  Store-owned so the /chat page can close the floating window and
   *  take over its active conversation (one open surface at a time). */
  bubbleOpen: boolean;
  /** One pinned chat session per entity surface, keyed `cv:{id}` —
   *  study's `viewerAsks` pattern: the CV-builder copilot reuses its
   *  session instead of spawning a new one per visit. */
  pinnedAsks: Record<string, string>;
  loadSessions: () => Promise<void>;
  openSession: (id: string) => Promise<void>;
  newSession: () => Promise<ChatSession>;
  resetToDraft: () => void;
  renameSession: (id: string, title: string) => Promise<void>;
  deleteSession: (id: string) => Promise<void>;
  pinAsk: (key: string, sessionId: string) => void;
  /** One-shot CV attachment request (plan 78): set by openCvChat,
   * consumed by the chat hook once a session is active. */
  pendingCvAttach: { id: string; title: string } | null;
  setPendingCvAttach: (cv: { id: string; title: string } | null) => void;
  /** Composer CV references for the active session (plan 78). Store-owned
   * so the chips survive surface switches (bubble ↔ dock ↔ page) and the
   * session transition openCvChat performs after requesting the attach —
   * per-surface local state lost them between `setPendingCvAttach` and
   * `openSession` settling (the send then carried no attachments). */
  attachments: ComposerCvAttachment[];
  attachCv: (cv: { id: string; title: string }) => void;
  /** Auto-attach the open Studio CV: yields the previous auto chip so
   * the side panel references the CURRENTLY open CV only (manual
   * chips and already-started conversations are untouched). */
  autoAttachCv: (cv: { id: string; title: string }) => void;
  detachCv: (cvId: string) => void;
  clearAttachments: () => void;
  setChatMode: (mode: ChatMode) => void;
  setBubbleOpen: (open: boolean) => void;
  /** Refetch the persisted turn after a streamed reply lands. */
  refresh: (sessionId: string) => Promise<void>;
  reset: () => void;
  /** Persona pin per conversation (plan 87a §10.3). The key `draft` holds
   *  a chat that has no session yet, so a pick before the first send still
   *  survives the lazy session creation. */
  personaBySession: Record<string, string>;
  /** Chosen persona that applies from the next message. Kept until the
   *  first send so the trigger can show Active + Pending. */
  pendingPersonaIdBySession: Record<string, string>;
  /** Whether the pending choice has reached the server (queued switches
   *  are POSTed when the stream goes idle). */
  pendingPersonaAppliedBySession: Record<string, boolean>;
  setPersonaForSession: (sessionKey: string, personaId: string | null) => void;
  setPendingPersona: (sessionKey: string, personaId: string | null) => void;
  setPendingPersonaApplied: (sessionKey: string, applied: boolean) => void;
  clearPendingPersona: (sessionKey: string) => void;
}

/** Sessions + persisted messages; the live turn lives in `useChatStream`
 *  fed by `createChatTransport` (streaming state stays out of the store). */
export const useChatStore = create<ChatState>((set, get) => ({
  sessions: [],
  activeSessionId: null,
  messages: [],
  chatMode: loadPersistedChatMode(),
  chatModeChosen: chatModeWasChosen(),
  bubbleOpen: false,
  pinnedAsks: {},
  pendingCvAttach: null,
  attachments: [],
  personaBySession: {},
  pendingPersonaIdBySession: {},
  pendingPersonaAppliedBySession: {},

  loadSessions: async () => {
    const sessions = await uniApi.fetchChatSessions();
    set({ sessions });
  },

  openSession: async (id) => {
    const messages = await uniApi.fetchMessages(id);
    // Composer references belong to the conversation: switching sessions
    // drops them (the pending one-shot survives — it is consumed after
    // this settles by the openCvChat flow). Bootstrap is not a switch:
    // with no session active yet (or the target already claimed), the
    // attachments were added FOR this conversation — keep them.
    const switching =
      get().activeSessionId !== null && get().activeSessionId !== id;
    set({
      activeSessionId: id,
      messages,
      attachments: switching ? [] : get().attachments,
    });
  },

  newSession: async () => {
    const session = await uniApi.createChatSession({});
    set({ sessions: [session, ...get().sessions], activeSessionId: session.id, messages: [] });
    return session;
  },

  resetToDraft: () => {
    const personaBySession = { ...get().personaBySession };
    const pendingPersonaIdBySession = { ...get().pendingPersonaIdBySession };
    const pendingPersonaAppliedBySession = {
      ...get().pendingPersonaAppliedBySession,
    };
    delete personaBySession.draft;
    delete pendingPersonaIdBySession.draft;
    delete pendingPersonaAppliedBySession.draft;
    set({
      activeSessionId: null,
      messages: [],
      pendingCvAttach: null,
      attachments: [],
      personaBySession,
      pendingPersonaIdBySession,
      pendingPersonaAppliedBySession,
    });
  },

  renameSession: async (id, title) => {
    await uniApi.renameChatSession(id, title);
    set({
      sessions: get().sessions.map((session) =>
        session.id === id ? { ...session, title } : session,
      ),
    });
  },

  deleteSession: async (id) => {
    await uniApi.deleteChatSession(id);
    const sessions = get().sessions.filter((session) => session.id !== id);
    const activeSessionId =
      get().activeSessionId === id ? null : get().activeSessionId;
    const pinnedAsks = Object.fromEntries(
      Object.entries(get().pinnedAsks).filter(([, sessionId]) => sessionId !== id),
    );
    const personaBySession = { ...get().personaBySession };
    const pendingPersonaIdBySession = { ...get().pendingPersonaIdBySession };
    const pendingPersonaAppliedBySession = {
      ...get().pendingPersonaAppliedBySession,
    };
    delete personaBySession[id];
    delete pendingPersonaIdBySession[id];
    delete pendingPersonaAppliedBySession[id];
    set({
      sessions,
      activeSessionId,
      pinnedAsks,
      messages: activeSessionId === null ? [] : get().messages,
      attachments: activeSessionId === null ? [] : get().attachments,
      personaBySession,
      pendingPersonaIdBySession,
      pendingPersonaAppliedBySession,
    });
  },

  pinAsk: (key, sessionId) => {
    set({ pinnedAsks: { ...get().pinnedAsks, [key]: sessionId } });
  },

  setPendingCvAttach: (cv) => {
    set({ pendingCvAttach: cv });
  },

  attachCv: (cv) => {
    const current = get().attachments;
    if (current.some((entry) => entry.cv_id === cv.id) || current.length >= 2) {
      return;
    }
    set({
      attachments: [
        ...current,
        { kind: "cv", cv_id: cv.id, title: cv.title },
      ],
    });
  },

  autoAttachCv: (cv) => {
    const current = get().attachments;
    if (current.some((entry) => entry.cv_id === cv.id)) {
      return;
    }
    set({
      attachments: [
        ...current.filter((entry) => !entry.auto),
        { kind: "cv", cv_id: cv.id, title: cv.title, auto: true },
      ],
    });
  },

  detachCv: (cvId) => {
    set({
      attachments: get().attachments.filter((entry) => entry.cv_id !== cvId),
    });
  },

  clearAttachments: () => {
    set({ attachments: [] });
  },

  setChatMode: (mode) => {
    persistChatMode(mode);
    set({ chatMode: mode, chatModeChosen: true });
  },

  setBubbleOpen: (open) => {
    set({ bubbleOpen: open });
  },

  setPersonaForSession: (sessionKey, personaId) => {
    const personaBySession = { ...get().personaBySession };
    if (personaId === null) {
      delete personaBySession[sessionKey];
    } else {
      personaBySession[sessionKey] = personaId;
    }
    set({ personaBySession });
  },

  setPendingPersona: (sessionKey, personaId) => {
    const pendingPersonaIdBySession = { ...get().pendingPersonaIdBySession };
    if (personaId === null) {
      delete pendingPersonaIdBySession[sessionKey];
    } else {
      pendingPersonaIdBySession[sessionKey] = personaId;
    }
    set({ pendingPersonaIdBySession });
  },

  setPendingPersonaApplied: (sessionKey, applied) => {
    const pendingPersonaAppliedBySession = {
      ...get().pendingPersonaAppliedBySession,
    };
    if (applied) {
      pendingPersonaAppliedBySession[sessionKey] = true;
    } else {
      delete pendingPersonaAppliedBySession[sessionKey];
    }
    set({ pendingPersonaAppliedBySession });
  },

  clearPendingPersona: (sessionKey) => {
    const pendingPersonaIdBySession = { ...get().pendingPersonaIdBySession };
    const pendingPersonaAppliedBySession = {
      ...get().pendingPersonaAppliedBySession,
    };
    delete pendingPersonaIdBySession[sessionKey];
    delete pendingPersonaAppliedBySession[sessionKey];
    set({ pendingPersonaIdBySession, pendingPersonaAppliedBySession });
  },

  refresh: async (sessionId) => {
    const [messages, sessions] = await Promise.all([
      uniApi.fetchMessages(sessionId),
      uniApi.fetchChatSessions(),
    ]);
    set({ messages, sessions });
  },

  reset: () => {
    // Keep the persisted surface preference: reset clears data, not UI
    // choices — and never FORGES a choice (that flipped unchosen defaults
    // to "explicitly docked" after every logout).
    set({
      sessions: [],
      activeSessionId: null,
      messages: [],
      pinnedAsks: {},
      chatMode: loadPersistedChatMode(),
      chatModeChosen: chatModeWasChosen(),
      bubbleOpen: false,
      pendingCvAttach: null,
      attachments: [],
      personaBySession: {},
      pendingPersonaIdBySession: {},
      pendingPersonaAppliedBySession: {},
    });
  },
}));
