import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { ChatWidget } from "@/features/chat/components/chat/ChatWidget";
import { useChatStore } from "@/stores/chatStore";
import { useProfileProposalsStore } from "@/stores/profileProposalsStore";
import { resetConfigSummaryCache } from "@/hooks/useConfigSummary";
import type { ChatStreamCallbacks } from "@/api/chatStream";

const streamChatMessage = vi.hoisted(() => vi.fn());
const api = vi.hoisted(() => ({
  fetchChatSessions: vi.fn(),
  fetchMessages: vi.fn(),
  createChatSession: vi.fn(),
  renameChatSession: vi.fn(),
  deleteChatSession: vi.fn(),
}));

const personaApi = vi.hoisted(() => ({
  fetchPersonaBootstrap: vi.fn(),
  switchSessionPersona: vi.fn(),
  setPersonaDefault: vi.fn(),
  personaErrorCode: vi.fn(),
  duplicatePersona: vi.fn(),
  asPersonaApiError: vi.fn(),
}));

vi.mock("@/api/personas", () => ({
  fetchPersonaBootstrap: personaApi.fetchPersonaBootstrap,
  switchSessionPersona: personaApi.switchSessionPersona,
  setPersonaDefault: personaApi.setPersonaDefault,
  personaErrorCode: personaApi.personaErrorCode,
  duplicatePersona: personaApi.duplicatePersona,
  asPersonaApiError: personaApi.asPersonaApiError,
}));

vi.mock("@/api/chatStream", () => ({
  streamChatMessage: (
    sessionId: string,
    content: string,
    callbacks: ChatStreamCallbacks,
    signal?: AbortSignal,
  ) => streamChatMessage(sessionId, content, callbacks, signal),
}));

vi.mock("@/api/universities", () => ({
  fetchChatSessions: api.fetchChatSessions,
  fetchMessages: api.fetchMessages,
  createChatSession: api.createChatSession,
  renameChatSession: api.renameChatSession,
  deleteChatSession: api.deleteChatSession,
  fetchChatTree: vi.fn(),
}));

const aiApi = vi.hoisted(() => ({
  fetchAiTools: vi.fn(),
  fetchConfigSummary: vi.fn(),
  transcribeAudio: vi.fn(),
  classifyDictationError: vi.fn(),
}));

vi.mock("@/api/ai", () => ({
  fetchAiTools: aiApi.fetchAiTools,
  fetchConfigSummary: aiApi.fetchConfigSummary,
  transcribeAudio: aiApi.transcribeAudio,
  classifyDictationError: aiApi.classifyDictationError,
}));

function persona(overrides: Record<string, unknown>) {
  return {
    id: "p-general",
    key: "career-general",
    scope: "system",
    name: "General guide",
    description: "A balanced guide for everyday career questions.",
    icon: "sparkles",
    accent: "neutral",
    status: "published",
    copyable: true,
    is_default: true,
    is_mine: false,
    forked_from_id: null,
    current_version_id: null,
    dropped_tool_keys: [],
    created_at: "2026-09-01T10:00:00Z",
    updated_at: "2026-09-01T10:00:00Z",
    ...overrides,
  };
}

function bootstrap(overrides: Record<string, unknown> = {}) {
  return {
    enabled: true,
    personas: [
      persona({ id: "p-coach", key: "team-coach", name: "Interview coach", description: "Rehearse answers." }),
      persona({ id: "p-general", key: "career-general", name: "General guide", is_default: true }),
    ],
    default: { persona_id: "p-general", scope: "builtin", locked: false },
    pinned: { persona_id: "p-general", persona_locale: null, name: "General guide", state: "ok" },
    tool_catalog: [],
    unavailable_tools: [],
    ...overrides,
  };
}

function pendingStream(): {
  callbacks: ChatStreamCallbacks;
  finish: () => void;
} {
  const callbacks = {} as ChatStreamCallbacks;
  let finish: () => void = () => {};
  streamChatMessage.mockImplementation(
    (_id: string, _content: string, cbs: ChatStreamCallbacks, signal?: AbortSignal) => {
      Object.assign(callbacks, cbs);
      return new Promise<void>((resolve) => {
        finish = () => resolve();
        signal?.addEventListener("abort", () => resolve(), { once: true });
      });
    },
  );
  return { callbacks, finish: () => finish() };
}

function renderWidget() {
  return render(
    <MemoryRouter initialEntries={["/"]}>
      <ChatWidget />
    </MemoryRouter>,
  );
}

async function openBubble() {
  const user = userEvent.setup();
  renderWidget();
  await user.click(screen.getByRole("button", { name: "Open chat assistant" }));
  await screen.findByRole("textbox", { name: "Message" });
  return user;
}

async function switchToCoach(user: ReturnType<typeof userEvent.setup>) {
  await user.click(
    await screen.findByRole("button", {
      name: "Persona: General guide. Change persona",
    }),
  );
  const picker = await screen.findByRole("region", { name: "Choose a persona" });
  await user.click(
    within(picker).getByRole("button", { name: "Interview coach — Organization" }),
  );
}

describe("mid-thread persona switch", () => {
  beforeEach(async () => {
    vi.useRealTimers();
    Object.defineProperty(window.navigator, "onLine", {
      configurable: true,
      value: true,
    });
    resetConfigSummaryCache();
    streamChatMessage.mockReset();
    api.fetchChatSessions.mockReset().mockResolvedValue([]);
    api.fetchMessages.mockReset().mockResolvedValue([
      {
        id: "m1",
        role: "user",
        content: "hello",
        parent_id: null,
        variant_index: 1,
        variant_count: 1,
        sibling_ids: ["m1"],
        metadata_json: null,
        created_at: "2026-09-06T09:00:00Z",
      },
      {
        id: "m2",
        role: "assistant",
        content: "Hello! How can I help?",
        parent_id: "m1",
        variant_index: 1,
        variant_count: 1,
        sibling_ids: ["m2"],
        metadata_json: {
          persona: { id: "p-general", name: "General guide", version: 1 },
        },
        created_at: "2026-09-06T09:00:05Z",
      },
    ]);
    api.createChatSession.mockReset().mockResolvedValue({
      id: "s1",
      title: "New chat",
      context: null,
      created_at: "2026-09-06T10:00:00Z",
    });
    aiApi.fetchAiTools.mockReset().mockResolvedValue([]);
    aiApi.fetchConfigSummary.mockReset().mockResolvedValue({
      tasks: [],
      can_manage_global: false,
      mock_allowed: false,
    });
    aiApi.transcribeAudio.mockReset();
    aiApi.classifyDictationError.mockReset();
    personaApi.fetchPersonaBootstrap.mockReset().mockResolvedValue(bootstrap());
    personaApi.switchSessionPersona.mockReset().mockResolvedValue({
      session_id: "s1",
      persona_id: "p-coach",
      persona_locale: null,
    });
    personaApi.setPersonaDefault.mockReset();
    personaApi.personaErrorCode.mockReset().mockReturnValue(null);
    personaApi.duplicatePersona.mockReset();
    personaApi.asPersonaApiError.mockReset();
    useChatStore.getState().reset();
    useChatStore.setState({
      sessions: [],
      activeSessionId: "s1",
      messages: [],
      chatMode: "bubble",
      bubbleOpen: false,
      personaBySession: {},
      pendingPersonaIdBySession: {},
      pendingPersonaAppliedBySession: {},
      attachments: [],
    });
    await useChatStore.getState().openSession("s1");
    useProfileProposalsStore.setState({ pendingBySession: {} });
  });

  it("applies from the next send, keeps transcript/draft, announces and flips the trigger (A1/A9/A27)", async () => {
    const user = await openBubble();
    await user.type(screen.getByRole("textbox", { name: "Message" }), "half-written");
    expect(await screen.findByText("Hello! How can I help?")).toBeInTheDocument();

    await switchToCoach(user);

    expect(personaApi.switchSessionPersona).toHaveBeenCalledWith("s1", "p-coach");
    // Owner UX feedback: pending state is shown by the trigger identity +
    // Pending badge; no redundant "will reply from your next message" strip.
    expect(
      screen.queryByText("Interview coach will reply from your next message"),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("status").textContent,
    ).toContain("Persona will change to Interview coach from your next message.");
    expect(
      screen.getByRole("button", {
        name: "Persona: Interview coach. Change persona — Pending, applies from your next message",
      }),
    ).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue(
      "half-written",
    );
    expect(screen.getByText("Hello! How can I help?")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Send message" }));

    expect(streamChatMessage).toHaveBeenCalledWith(
      "s1",
      "half-written",
      expect.anything(),
      expect.anything(),
    );
    await waitFor(() =>
      expect(
        screen.getByRole("button", {
          name: /Persona: Interview coach\. Change persona/,
        }),
      ).toBeInTheDocument(),
    );
    expect(screen.getByTestId("turn-persona-chip")).toHaveTextContent(
      "General guide",
    );
    expect(
      screen.queryByText("Interview coach will reply from your next message"),
    ).not.toBeInTheDocument();
  });

  it("keeps pending identity without a redundant undo strip", async () => {
    const user = await openBubble();
    await switchToCoach(user);
    expect(
      screen.queryByRole("button", { name: "Undo" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText("Interview coach will reply from your next message"),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", {
        name: "Persona: Interview coach. Change persona — Pending, applies from your next message",
      }),
    ).toBeInTheDocument();
  });

  it("queues a switch while a reply streams and flushes it when the turn ends (A10)", async () => {
    const user = await openBubble();
    const { finish } = pendingStream();
    await user.type(screen.getByRole("textbox", { name: "Message" }), "first question");
    await user.keyboard("{Enter}");
    await waitFor(() => expect(streamChatMessage).toHaveBeenCalledTimes(1));

    await switchToCoach(user);
    expect(personaApi.switchSessionPersona).not.toHaveBeenCalled();
    expect(
      screen.queryByText("Switches to Interview coach when this reply finishes"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Stop and switch" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", {
        name: "Persona: Interview coach. Change persona — Pending, applies from your next message",
      }),
    ).toBeInTheDocument();

    finish();
    await waitFor(() =>
      expect(personaApi.switchSessionPersona).toHaveBeenCalledWith("s1", "p-coach"),
    );
  });

  it("blocks a switch while a HITL card is pending (A11)", async () => {
    const user = await openBubble();
    useProfileProposalsStore.setState({ pendingBySession: { s1: 1 } });
    await switchToCoach(user);
    expect(
      screen.getByText(
        "Resolve or dismiss the pending card before switching persona.",
      ),
    ).toBeInTheDocument();
    expect(personaApi.switchSessionPersona).not.toHaveBeenCalled();
    expect(
      screen.getByRole("button", {
        name: "Persona: General guide. Change persona",
      }),
    ).toBeInTheDocument();
  });

  it("blocks send when the pinned persona was deleted (A15 backstop)", async () => {
    personaApi.fetchPersonaBootstrap.mockResolvedValue(
      bootstrap({ pinned: "deleted" }),
    );
    const user = await openBubble();
    expect(
      await screen.findByRole("button", {
        name: "Persona: Unavailable persona. Change persona",
      }),
    ).toBeInTheDocument();
    await user.type(screen.getByRole("textbox", { name: "Message" }), "hello?");
    await user.keyboard("{Enter}");
    expect(
      screen.getByText("Choose another persona to continue."),
    ).toBeInTheDocument();
    expect(streamChatMessage).not.toHaveBeenCalled();
  });

  it("shows the error and keeps the active persona when a switch is refused (A17)", async () => {
    personaApi.switchSessionPersona.mockRejectedValueOnce(new Error("forbidden"));
    personaApi.personaErrorCode.mockReturnValueOnce("persona_unavailable");
    const user = await openBubble();
    await switchToCoach(user);
    expect(
      screen.getByText("That persona is no longer available. Choose another."),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", {
        name: "Persona: General guide. Change persona",
      }),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("persona-switch-strip")).not.toBeInTheDocument();
  });

  it("`/persona` opens the picker without sending or calling the API (A19)", async () => {
    const user = await openBubble();
    await user.type(screen.getByRole("textbox", { name: "Message" }), "/persona");
    await user.keyboard("{Enter}");
    expect(
      await screen.findByRole("region", { name: "Choose a persona" }),
    ).toBeInTheDocument();
    expect(streamChatMessage).not.toHaveBeenCalled();
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("");
  });
});
