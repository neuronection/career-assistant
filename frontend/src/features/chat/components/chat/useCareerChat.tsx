import { createContext, useContext, useEffect, useRef, useState } from "react";
import { useMatch } from "react-router-dom";
import { useTranslation } from "react-i18next";

import * as uniApi from "@/api/universities";
import * as personaApi from "@/api/personas";
import type { Persona, PersonaBootstrap } from "@/api/personas";
import { useChatStore } from "@/stores/chatStore";
import { createChatTransport, type CareerChatTransport } from "@/features/chat/components/chat/chatTransport";
import { getDraft, writeDraft } from "@/features/chat/components/chat/drafts";
import { cvTitle } from "@/features/chat/components/chat/cvChatLink";
import { useCvBuilderLink } from "@/stores/cvBuilderLinkStore";
import { useProfileProposalsStore } from "@/stores/profileProposalsStore";
import { useTemplatePreviewsStore } from "@/stores/templatePreviewsStore";
import type { CvAssistantState } from "@/types/cvAssistant";
import {
  useChatStream,
  type ChatMessageView,
} from "@/components/ui/chat";
import type { FlowStep } from "@/components/ui";

/** Write-scope tools whose completion changes a CV's resolved content. */
const CHAT_MUTATION_TOOLS = new Set([
  "variant_pin",
  "cv_synth_update",
  "cv_set_template",
  "cv_apply_theme",
  "cv_update_design",
  "cv_set_context",
  "cv_set_doc_options",
  "cv_add_block",
  "cv_remove_block",
  "cv_move_block",
  "cv_update_block_props",
  "cv_set_override",
  "cv_set_bullets",
]);

/** The open Studio CV id, or null. */
export function useOpenStudioCv(): string | null {
  return useMatch("/cv/:id")?.params.id ?? null;
}

/** Web persona switching needs the server (a prompt is never cached
 *  client-side), so the trigger follows the browser's connectivity. */
function useOnlineStatus(): boolean {
  const [online, setOnline] = useState(
    () => typeof navigator === "undefined" || navigator.onLine !== false,
  );
  useEffect(() => {
    const goOnline = () => setOnline(true);
    const goOffline = () => setOnline(false);
    window.addEventListener("online", goOnline);
    window.addEventListener("offline", goOffline);
    return () => {
      window.removeEventListener("online", goOnline);
      window.removeEventListener("offline", goOffline);
    };
  }, []);
  return online;
}

/**
 * Career chat wiring shared by the bubble widget and the full page
 *: sessions/messages come from the zustand store, the live
 * turn runs on the library's `useChatStream` through the SSE adapter.
 * Provided once per surface via `CareerChatProvider`. Drafts persist per
 * session.
 */
export function useCareerChat() {
  const { t } = useTranslation();
  const sessions = useChatStore((state) => state.sessions);
  const activeSessionId = useChatStore((state) => state.activeSessionId);
  const messages = useChatStore((state) => state.messages);
  const loadSessions = useChatStore((state) => state.loadSessions);
  const openSession = useChatStore((state) => state.openSession);
  const newSession = useChatStore((state) => state.newSession);
  const refresh = useChatStore((state) => state.refresh);

  const personaSessionKey = activeSessionId ?? "draft";
  const personaActiveId = useChatStore(
    (state) => state.personaBySession[personaSessionKey] ?? null,
  );
  const personaPendingId = useChatStore(
    (state) => state.pendingPersonaIdBySession[personaSessionKey] ?? null,
  );
  const personaPendingApplied = useChatStore(
    (state) => Boolean(state.pendingPersonaAppliedBySession[personaSessionKey]),
  );
  const [personaBootstrap, setPersonaBootstrap] = useState<PersonaBootstrap | null>(null);
  const [personaLoading, setPersonaLoading] = useState(true);
  const [personaError, setPersonaError] = useState<string | null>(null);
  const [personaReloadToken, setPersonaReloadToken] = useState(0);
  const [personaPickerOpen, setPersonaPickerOpen] = useState(false);
  const [personaBlockedReason, setPersonaBlockedReason] = useState<string | null>(null);
  const [personaAnnouncement, setPersonaAnnouncement] = useState<string | null>(null);
  const personaOnline = useOnlineStatus();
  const personaSwitchInFlight = useRef<Set<string>>(new Set());

  const [draft, setDraftState] = useState(() => getDraft(activeSessionId));
  const attachments = useChatStore((state) => state.attachments);

  useEffect(() => {
    setDraftState(getDraft(activeSessionId));
  }, [activeSessionId]);

  const changeDraft = (value: string) => {
    setDraftState(value);
    writeDraft(useChatStore.getState().activeSessionId, value);
  };

  const attachCv = useChatStore((state) => state.attachCv);
  const storeDetachCv = useChatStore((state) => state.detachCv);

  const pendingCvAttach = useChatStore((state) => state.pendingCvAttach);
  useEffect(() => {
    if (pendingCvAttach === null || activeSessionId === null) {
      return;
    }
    attachCv(pendingCvAttach);
    useChatStore.getState().setPendingCvAttach(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingCvAttach, activeSessionId]);

  // Auto-attach the open Studio CV: on /cv/:id the assistant answers
  // about the CV in view without asking. Detaching (the chip's X)
  // suppresses the re-attach for this CV until the route leaves it —
  // the paperclip picker re-attaches on demand.
  const openCvId = useOpenStudioCv();
  const detachedHere = useRef<Set<string>>(new Set());
  const prevOpenCv = useRef<string | null>(null);
  useEffect(() => {
    if (openCvId !== prevOpenCv.current) {
      detachedHere.current.clear();
      prevOpenCv.current = openCvId;
    }
    if (
      openCvId === null ||
      detachedHere.current.has(openCvId) ||
      useChatStore
        .getState()
        .attachments.some((entry) => entry.cv_id === openCvId)
    ) {
      return;
    }
    let cancelled = false;
    void cvTitle(openCvId).then((title) => {
      if (cancelled || detachedHere.current.has(openCvId)) {
        return;
      }
      // A chat without messages has no conversation to protect: the
      // open CV is THE reference, so the previous auto chip yields.
      // Once the conversation started, references accumulate as before.
      const fresh = useChatStore.getState().messages.length === 0;
      if (fresh) {
        useChatStore.getState().autoAttachCv({ id: openCvId, title });
      } else {
        attachCv({ id: openCvId, title });
      }
    });
    return () => {
      cancelled = true;
    };
  }, [openCvId, attachments, attachCv]);

  const detachCv = (cvId: string) => {
    detachedHere.current.add(cvId);
    storeDetachCv(cvId);
  };

  const transportRef = useRef<CareerChatTransport | null>(null);
  const linkNotified = useRef<Set<string>>(new Set());
  if (transportRef.current === null) {
    transportRef.current = createChatTransport({
      getSessionId: () => useChatStore.getState().activeSessionId,
      // Copilot turns: the terminal `builder_state` payload is
      // forwarded to the link store; the builder page — when mounted —
      // re-syncs from it. Other pages simply ignore it.
      onBuilderState: (state) =>
        useCvBuilderLink
          .getState()
          .applyBuilderState(state as unknown as CvAssistantState),
      // HITL proposal cards (plan 77): stream into the shared store so
      // every surface renders them live; the persisted pair that lands
      // with `refresh` takes over rendering.
      onProposal: (card) => useProfileProposalsStore.getState().receiveLive(card),
      // Template previews (plan 83): stream into the live store; the
      // persisted metadata takes over once the turn completes.
      onPreview: (preview) =>
        useTemplatePreviewsStore.getState().receiveLive(preview),
      onFlowEvent: (event) => {
        if (event.event === "flow_started") {
          useTemplatePreviewsStore.getState().reset();
        }
      },
    });
  }
  const stream = useChatStream({ transport: transportRef.current });
  const reset = stream.reset;
  const sending = stream.status === "pending" || stream.status === "streaming";

  const blockPersonaSwitch = (code: string | null) => {
    if (code === "pending_hitl") {
      setPersonaBlockedReason(t("chat.persona.pendingHitl"));
    } else if (code === "persona_unavailable") {
      setPersonaBlockedReason(t("chat.persona.unavailable"));
    } else if (code === "default_locked") {
      setPersonaBlockedReason(t("chat.persona.defaultLocked"));
    } else {
      setPersonaBlockedReason(t("chat.persona.switchError"));
    }
  };

  /** POST the pin. Keeps `personaBySession` on the ACTIVE persona: the
   *  trigger keeps Active + Pending until the first send (plan 87a A27). */
  const applyPersonaSwitch = async (
    sessionId: string,
    personaId: string,
  ): Promise<boolean> => {
    if (personaSwitchInFlight.current.has(sessionId)) return false;
    personaSwitchInFlight.current.add(sessionId);
    try {
      await personaApi.switchSessionPersona(sessionId, personaId);
      const store = useChatStore.getState();
      store.setPendingPersona(sessionId, personaId);
      store.setPendingPersonaApplied(sessionId, true);
      setPersonaBlockedReason(null);
      return true;
    } catch (error) {
      const code = personaApi.personaErrorCode(error);
      blockPersonaSwitch(code);
      setPersonaAnnouncement(null);
      if (code === "persona_unavailable") {
        useChatStore.getState().clearPendingPersona(sessionId);
        setPersonaReloadToken((value) => value + 1);
      }
      return false;
    } finally {
      personaSwitchInFlight.current.delete(sessionId);
    }
  };

  const switchPersona = async (persona: Persona): Promise<void> => {
    if (!personaOnline) {
      setPersonaBlockedReason(t("chat.persona.offline"));
      return;
    }
    if (persona.status === "archived" || persona.status === "deleted") {
      setPersonaBlockedReason(t("chat.persona.unavailable"));
      return;
    }
    const store = useChatStore.getState();
    const sessionId = store.activeSessionId;
    const sessionKey = sessionId ?? "draft";
    const currentActive = store.personaBySession[sessionKey] ?? null;
    const currentPending = store.pendingPersonaIdBySession[sessionKey] ?? null;
    setPersonaPickerOpen(false);
    if (persona.id === currentPending) return;
    if (persona.id === currentActive && currentPending === null) return;
    if (
      sessionId !== null &&
      (useProfileProposalsStore.getState().pendingBySession[sessionId] ?? 0) > 0
    ) {
      setPersonaBlockedReason(t("chat.persona.pendingHitl"));
      return;
    }
    setPersonaBlockedReason(null);
    setPersonaAnnouncement(
      t("chat.persona.announceSwitch", { name: persona.name }),
    );
    if (sessionId === null) {
      store.setPersonaForSession(sessionKey, currentActive);
      store.setPendingPersona(sessionKey, persona.id);
      store.setPendingPersonaApplied(sessionKey, false);
      return;
    }
    if (sending) {
      store.setPendingPersona(sessionId, persona.id);
      store.setPendingPersonaApplied(sessionId, false);
      return;
    }
    await applyPersonaSwitch(sessionId, persona.id);
  };

  const undoPersonaSwitch = async (): Promise<void> => {
    const store = useChatStore.getState();
    const sessionId = store.activeSessionId;
    const sessionKey = sessionId ?? "draft";
    const pending = store.pendingPersonaIdBySession[sessionKey] ?? null;
    if (pending === null) return;
    const applied = Boolean(store.pendingPersonaAppliedBySession[sessionKey]);
    const previous =
      store.personaBySession[sessionKey] ??
      personaBootstrap?.default?.persona_id ??
      null;
    store.clearPendingPersona(sessionKey);
    setPersonaBlockedReason(null);
    setPersonaAnnouncement(null);
    if (sessionId !== null && applied && previous !== null) {
      try {
        await personaApi.switchSessionPersona(sessionId, previous);
      } catch (error) {
        blockPersonaSwitch(personaApi.personaErrorCode(error));
      }
    }
  };

  const stopAndSwitchPersona = async (): Promise<void> => {
    const store = useChatStore.getState();
    const sessionId = store.activeSessionId;
    const pending = sessionId
      ? (store.pendingPersonaIdBySession[sessionId] ?? null)
      : null;
    if (sessionId === null || pending === null) return;
    await stream.stop();
    await applyPersonaSwitch(sessionId, pending);
  };

  const setDefaultPersona = async (persona: Persona): Promise<void> => {
    if (!personaOnline) {
      setPersonaBlockedReason(t("chat.persona.offline"));
      return;
    }
    try {
      const result = await personaApi.setPersonaDefault(persona.id);
      setPersonaBootstrap((current) =>
        current === null
          ? current
          : {
              ...current,
              default: result,
              personas: current.personas?.map((row) => ({
                ...row,
                is_default: row.id === result.persona_id,
              })),
            },
      );
      setPersonaBlockedReason(null);
    } catch (error) {
      const code = personaApi.personaErrorCode(error);
      setPersonaBlockedReason(
        code === "default_locked"
          ? t("chat.persona.defaultLocked")
          : t("chat.persona.defaultError"),
      );
    }
  };

  // Queued switch: the pin POST waits until the in-flight turn stops, so
  // the user's current reply is never aborted silently (plan 87a A10).
  useEffect(() => {
    if (!personaOnline || sending) return;
    if (activeSessionId === null) return;
    if (personaPendingId === null || personaPendingApplied) return;
    if (
      (useProfileProposalsStore.getState().pendingBySession[activeSessionId] ?? 0) >
      0
    ) {
      setPersonaBlockedReason(t("chat.persona.pendingHitl"));
      return;
    }
    void applyPersonaSwitch(activeSessionId, personaPendingId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    sending,
    personaOnline,
    activeSessionId,
    personaPendingId,
    personaPendingApplied,
  ]);

  useEffect(() => {
    // Reconcile card statuses from the list endpoint (metadata is a
    // snapshot; resolves elsewhere — other surface, session deleted —
    // must flip cards here too).
    void useProfileProposalsStore.getState().hydrate();
  }, []);

  // Persona bootstrap: one round trip gives the visible rows, the resolved
  // default, the conversation pin and the tool catalog. The header keeps
  // the previous list while a new session loads (no layout shift).
  useEffect(() => {
    let cancelled = false;
    setPersonaLoading(true);
    void personaApi
      .fetchPersonaBootstrap(activeSessionId)
      .then((data) => {
        if (cancelled) return;
        setPersonaBootstrap(data);
        setPersonaError(null);
        const pinned = data.pinned;
        const resolved =
          pinned !== null && typeof pinned === "object"
            ? pinned.persona_id
            : pinned === "deleted"
              ? null
              : (data.default?.persona_id ?? null);
        useChatStore
          .getState()
          .setPersonaForSession(activeSessionId ?? "draft", resolved ?? null);
      })
      .catch(() => {
        if (cancelled) return;
        setPersonaError(t("chat.persona.loadError"));
      })
      .finally(() => {
        if (!cancelled) setPersonaLoading(false);
      });
    return () => {
      cancelled = true;
    };
    // `t` is stable per language; a language change should re-render copy.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeSessionId, personaReloadToken]);

  useEffect(() => {
    // Done turns refetch the persisted pair; interrupted turns now persist
    // their partial server-side so they refresh too. Error turns refresh
    // WITHOUT resetting: the user message is already persisted server-side
    // (the turn saves it before the LLM runs) — it must appear in the
    // transcript even when the reply failed — while the live error tile
    // (Retry) stays until the user retries or sends again.
    if (
      stream.status !== "done" &&
      stream.status !== "interrupted" &&
      stream.status !== "error"
    ) {
      return;
    }
    const sessionId = useChatStore.getState().activeSessionId;
    if (sessionId === null) {
      return;
    }
    let cancelled = false;
    void (async () => {
      await refresh(sessionId);
      if (!cancelled && stream.status !== "error") {
        reset();
        useProfileProposalsStore.getState().clearLive();
        void useProfileProposalsStore.getState().hydrate();
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [stream.status, refresh, reset]);

  const lastResolved = useProfileProposalsStore((state) => state.lastResolved);
  useEffect(() => {
    // Auto-continue (plan 77.1 follow-on): when the resolution burst for
    // THIS session ends — its last card hit a terminal state and none are
    // left pending — the assistant answers once from a visible synthetic
    // user message (the transcript stays honest). The store's
    // `claimFollowup` guard makes multiple mounted surfaces
    // double-send-proof, the `(resolved card: …)` prefix on the previous
    // user message prevents chaining, and a resolve that happened while
    // this surface was mid-turn waits for the stream to idle.
    if (
      lastResolved === null ||
      stream.status !== "idle" ||
      lastResolved.sessionId === null ||
      lastResolved.sessionId !== activeSessionId
    ) {
      return;
    }
    const proposalsStore = useProfileProposalsStore.getState();
    if ((proposalsStore.pendingBySession[lastResolved.sessionId] ?? 0) > 0) {
      return;
    }
    const messages = useChatStore.getState().messages;
    const lastUser = [...messages].reverse().find((m) => m.role === "user");
    if (!lastUser || lastUser.content.startsWith("(resolved card:")) {
      return;
    }
    if (
      lastResolved.status !== "approved" &&
      lastResolved.status !== "rejected"
    ) {
      return;
    }
    const key = `${lastResolved.id}:${lastResolved.status}`;
    if (!proposalsStore.claimFollowup(key)) {
      return;
    }
    void stream.send(
      `(resolved card: ${lastResolved.title} — ${lastResolved.status})`,
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lastResolved, stream.status]);

  useEffect(() => {
    // Plan 104: write-scope tools mutate CV-visible data the moment they
    // finish (variant_pin, copilot cv_synth_*). The mounted builder
    // refetches its preview — per tool card, never re-fired on re-renders.
    if (stream.toolCalls.length === 0) {
      // New/reset turn: drop the per-turn guard state.
      if (linkNotified.current.size > 0) linkNotified.current.clear();
      return;
    }
    const done = stream.toolCalls.filter(
      (call) => CHAT_MUTATION_TOOLS.has(call.name) && call.status === "done",
    );
    const fresh = done.filter((call) => !linkNotified.current.has(call.id));
    if (fresh.length === 0) {
      return;
    }
    for (const call of fresh) linkNotified.current.add(call.id);
    useCvBuilderLink.getState().notifyDataChanged();
  }, [stream.toolCalls]);

  const submit = async () => {
    // The state draft can lag the persisted one by a render (batched
    // programmatic input events) — prefer whichever holds text so a
    // submit pressed right after typing is never silently dropped.
    const content =
      draft.trim() ||
      getDraft(useChatStore.getState().activeSessionId).trim();
    // `/persona` opens the picker and never calls the API (plan 87a §10.3).
    if (content.toLowerCase() === "/persona") {
      writeDraft(useChatStore.getState().activeSessionId, "");
      setDraftState("");
      if (!personaOnline) {
        setPersonaBlockedReason(t("chat.persona.offline"));
        return;
      }
      setPersonaPickerOpen(true);
      return;
    }
    if (content === "" || sending) {
      return;
    }
    const personaDeleted =
      personaBootstrap?.enabled === true && personaBootstrap.pinned === "deleted";
    if (personaDeleted) {
      setPersonaBlockedReason(t("chat.persona.deletedBlock"));
      return;
    }
    const draftSessionKey = useChatStore.getState().activeSessionId ?? "draft";
    const previousActive =
      useChatStore.getState().personaBySession[draftSessionKey] ?? null;
    if (useChatStore.getState().activeSessionId === null) {
      await newSession();
    }
    let store = useChatStore.getState();
    const sessionId = store.activeSessionId;
    if (sessionId === null) {
      return;
    }
    if (draftSessionKey === "draft") {
      // First send: move the draft choice onto the new conversation. The
      // server pin is applied below, before the message is streamed.
      const draftPending = store.pendingPersonaIdBySession.draft ?? null;
      store.setPersonaForSession(sessionId, previousActive);
      if (draftPending !== null) {
        store.setPendingPersona(sessionId, draftPending);
        store.clearPendingPersona("draft");
      }
    }
    store = useChatStore.getState();
    const pending = store.pendingPersonaIdBySession[sessionId] ?? null;
    if (pending !== null) {
      const applied = Boolean(store.pendingPersonaAppliedBySession[sessionId]);
      if (!applied) {
        const ok = await applyPersonaSwitch(sessionId, pending);
        if (!ok) return;
      }
      // The first send is the moment the trigger flips from Active +
      // Pending to the chosen persona (A27).
      useChatStore.getState().setPersonaForSession(sessionId, pending);
      useChatStore.getState().clearPendingPersona(sessionId);
      setPersonaAnnouncement(null);
    }
    store = useChatStore.getState();
    writeDraft(store.activeSessionId, "");
    setDraftState("");
    const attachments = useChatStore.getState().attachments;
    transportRef.current?.setPendingAttachments(
      attachments.map(({ kind, cv_id }) => ({ kind, cv_id })),
    );
    useChatStore.getState().clearAttachments();
    // Optimistic user message: the transcript shows it immediately; the
    // done-turn refresh replaces it with the persisted pair.
    useChatStore.setState({
      messages: [
        ...store.messages,
        {
          id: `local-${Date.now()}`,
          role: "user",
          content,
          metadata_json: null,
          created_at: new Date().toISOString(),
        },
      ],
    });
    await stream.send(content);
  };

  const submitEdit = async (messageId: string, content: string) => {
    if (content.trim() === "" || sending) {
      return;
    }
    transportRef.current?.beginEdit(messageId);
    await stream.send(content);
  };

  const regenerate = async (messageId: string, content: string) => {
    if (sending) {
      return;
    }
    transportRef.current?.beginRegenerate(messageId);
    await stream.send(content);
  };

  const retry = async () => {
    if (sending) {
      return;
    }
    const current = useChatStore.getState().messages;
    const lastUser = [...current].reverse().find((message) => message.role === "user");
    if (!lastUser) {
      return;
    }
    await regenerate(lastUser.id, lastUser.content);
  };

  const selectVariant = async (messageId: string) => {
    const sessionId = useChatStore.getState().activeSessionId;
    if (sessionId === null) {
      return;
    }
    const messages = await uniApi.selectChatMessage(messageId);
    useChatStore.setState({ messages });
  };

  const flowSteps = useRef<FlowStep[] | null>(null);
  flowSteps.current =
    stream.nodes.length > 0
      ? stream.nodes.map((node) => ({ id: node.id, label: node.label ?? node.id, status: node.status }))
      : flowSteps.current;
  const currentFlowSteps = flowSteps.current ?? [];

  const viewMessages = messages.map<ChatMessageView>((message) => ({
    id: message.id,
    role: message.role,
    content: message.content,
    status: "done",
    parentId: message.parent_id ?? null,
    variants:
      (message.variant_count ?? 1) > 1
        ? {
            index: message.variant_index ?? 1,
            count: message.variant_count ?? 1,
            siblingIds: message.sibling_ids ?? [message.id],
          }
        : undefined,
  }));

  return {
    sessions,
    activeSessionId,
    messages,
    viewMessages,
    stream,
    sending,
    flowSteps: currentFlowSteps,
    draft,
    setDraft: changeDraft,
    attachments,
    attachCv,
    detachCv,
    submit,
    submitEdit,
    regenerate,
    retry,
    selectVariant,
    loadSessions,
    openSession,
    newSession,
    personaBootstrap,
    personaLoading,
    personaError,
    personaOnline,
    personaActiveId,
    personaPendingId,
    personaPendingApplied,
    personaPickerOpen,
    personaBlockedReason,
    personaAnnouncement,
    switchPersona,
    undoPersonaSwitch,
    stopAndSwitchPersona,
    setDefaultPersona,
    openPersonaPicker: () => {
      if (!personaOnline) {
        setPersonaBlockedReason(t("chat.persona.offline"));
        return;
      }
      setPersonaPickerOpen(true);
    },
    closePersonaPicker: () => setPersonaPickerOpen(false),
    retryPersonas: () => setPersonaReloadToken((value) => value + 1),
    dismissPersonaNotice: () => setPersonaBlockedReason(null),
  };
}

export type CareerChat = ReturnType<typeof useCareerChat>;

const CareerChatContext = createContext<CareerChat | null>(null);

export function CareerChatProvider({ children }: { children: React.ReactNode }) {
  const chat = useCareerChat();
  return <CareerChatContext.Provider value={chat}>{children}</CareerChatContext.Provider>;
}

export function useCareerChatContext(): CareerChat {
  const chat = useContext(CareerChatContext);
  if (chat === null) {
    throw new Error("useCareerChatContext requires a CareerChatProvider ancestor");
  }
  return chat;
}
