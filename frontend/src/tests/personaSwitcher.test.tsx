import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import { CareerChatProvider } from "@/features/chat/components/chat/useCareerChat";
import { PersonaHeaderIdentity } from "@/features/chat/components/persona/PersonaHeaderIdentity";
import { useChatStore } from "@/stores/chatStore";
import { useProfileProposalsStore } from "@/stores/profileProposalsStore";
import { expectNoA11yViolations } from "@/tests/a11y";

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
    is_default: false,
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
      persona({
        id: "p-mine",
        key: "my-coach",
        scope: "user",
        name: "My interview coach",
        description: "Blunt, practical rehearsal.",
        is_mine: true,
        is_default: true,
        response_language: "Deutsch",
      }),
      persona({
        id: "p-org",
        key: "team-guide",
        scope: "system",
        name: "Interview coach",
        description: "Rehearse answers and sharpen interview stories.",
      }),
      persona({
        id: "p-general",
        key: "career-general",
        name: "General guide",
        description: "A balanced guide for everyday career questions.",
      }),
      persona({
        id: "p-archived",
        key: "old-coach",
        scope: "system",
        name: "Old coach",
        description: "Archived instance persona.",
        status: "archived",
      }),
    ],
    default: { persona_id: "p-mine", scope: "user", locked: false },
    pinned: { persona_id: "p-org", persona_locale: null, name: "Interview coach", state: "ok" },
    tool_catalog: [],
    unavailable_tools: [],
    ...overrides,
  };
}

function renderHeader(variant: "page" | "sidebar" | "bubble" = "page") {
  return render(
    <MemoryRouter>
      <CareerChatProvider>
        <PersonaHeaderIdentity variant={variant} />
      </CareerChatProvider>
    </MemoryRouter>,
  );
}

async function openPicker(name = "Persona: Interview coach. Change persona") {
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name }));
  return { user, dialog: await screen.findByRole("dialog", { name: "Choose a persona" }) };
}

/** Library 0.99.1 hides the picker search behind a header toggle; 0.99.0
 * renders it open. Reveal it when needed so the tests fit both. */
async function revealSearch(
  user: ReturnType<typeof userEvent.setup>,
  dialog: HTMLElement,
) {
  const visible = within(dialog).queryByRole("textbox", { name: "Search personas" });
  if (visible) return visible;
  await user.click(
    within(dialog).getByRole("button", { name: "Search personas" }),
  );
  return await within(dialog).findByRole("textbox", { name: "Search personas" });
}

describe("persona switcher", () => {
  beforeEach(() => {
    vi.useRealTimers();
    Object.defineProperty(window.navigator, "onLine", {
      configurable: true,
      value: true,
    });
    useChatStore.setState({
      activeSessionId: null,
      messages: [],
      personaBySession: {},
      pendingPersonaIdBySession: {},
      pendingPersonaAppliedBySession: {},
    });
    useProfileProposalsStore.setState({ pendingBySession: {} });
    personaApi.fetchPersonaBootstrap.mockReset().mockResolvedValue(bootstrap());
    personaApi.switchSessionPersona.mockReset();
    personaApi.setPersonaDefault.mockReset();
    personaApi.personaErrorCode.mockReset().mockReturnValue(null);
    personaApi.duplicatePersona.mockReset();
    personaApi.asPersonaApiError.mockReset();
  });

  it("groups Yours, Organization and Built-in with scope/default/current/archived chips", async () => {
    renderHeader();
    const { dialog } = await openPicker();
    expect(within(dialog).getByRole("region", { name: "Yours" })).toBeInTheDocument();
    expect(
      within(dialog).getByRole("region", { name: "Organization" }),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByRole("region", { name: "Built-in" }),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByRole("button", { name: "Interview coach — Organization" }),
    ).toHaveAttribute("aria-current", "true");
    expect(within(dialog).getAllByText("Default").length).toBeGreaterThan(0);
    expect(within(dialog).getAllByText("Current").length).toBeGreaterThan(0);
    expect(within(dialog).getAllByText("Archived").length).toBeGreaterThan(0);
    // Rows are authored data, never translation keys.
    expect(within(dialog).getByText("Old coach")).toBeInTheDocument();
  });

  it("search matches name, description and reply language; no match names the query and Clear restores", async () => {
    renderHeader();
    const { user, dialog } = await openPicker();
    const search = await revealSearch(user, dialog);

    await user.type(search, "rehearsal");
    expect(
      within(dialog).getByRole("button", { name: "My interview coach — Yours" }),
    ).toBeInTheDocument();
    expect(
      within(dialog).queryByRole("button", { name: "General guide — Built-in" }),
    ).not.toBeInTheDocument();

    await user.clear(search);
    await user.type(search, "Deutsch");
    expect(
      within(dialog).getByRole("button", { name: "My interview coach — Yours" }),
    ).toBeInTheDocument();

    await user.clear(search);
    await user.type(search, "zzzz");
    expect(within(dialog).getByText("No personas match “zzzz”")).toBeInTheDocument();
    await user.click(within(dialog).getAllByRole("button", { name: "Clear" })[0]);
    expect(
      within(dialog).getByRole("button", { name: "General guide — Built-in" }),
    ).toBeInTheDocument();
  });

  it("keyboard path moves from search to rows and selects with Enter", async () => {
    renderHeader();
    const { user, dialog } = await openPicker();
    const search = await revealSearch(user, dialog);
    expect(search).toHaveFocus();
    await user.keyboard("{ArrowDown}{Enter}");
    await waitFor(() => {
      expect(useChatStore.getState().pendingPersonaIdBySession.draft).toBe("p-mine");
    });
  });

  it("pages at 320px: readable trigger and a capped, scrollable dialog", async () => {
    renderHeader();
    const { dialog } = await openPicker();
    expect(dialog.className).toContain("w-[min(22.5rem,calc(100vw_-_2rem))]");
    expect(dialog.className).toContain("overflow-hidden");
    expect(
      document.querySelector('[data-as="persona-trigger"]'),
    ).toHaveTextContent("Interview coach");
  });

  it("web offline disables the switch and explains why", async () => {
    const original = Object.getOwnPropertyDescriptor(window.navigator, "onLine");
    Object.defineProperty(window.navigator, "onLine", {
      configurable: true,
      value: false,
    });
    try {
      renderHeader();
      const trigger = await screen.findByRole("button", {
        name: "Persona: Interview coach. Change persona",
      });
      expect(trigger).toBeDisabled();
      expect(trigger).toHaveAttribute("title", "Reconnect to change persona");
    } finally {
      if (original) Object.defineProperty(window.navigator, "onLine", original);
    }
  });

  it("shows a loading skeleton while the bootstrap is in flight", async () => {
    personaApi.fetchPersonaBootstrap.mockReturnValue(new Promise(() => {}));
    const user = userEvent.setup();
    renderHeader();
    await user.click(
      await screen.findByRole("button", { name: "Choose a persona" }),
    );
    expect(
      await screen.findByText("Loading personas…", { selector: ".sr-only" }),
    ).toBeInTheDocument();
  });

  it("shows the empty state when no persona is visible", async () => {
    personaApi.fetchPersonaBootstrap.mockResolvedValue(
      bootstrap({ personas: [], pinned: null, default: null }),
    );
    const user = userEvent.setup();
    renderHeader();
    await user.click(await screen.findByRole("button", { name: "Choose a persona" }));
    const dialog = await screen.findByRole("dialog", { name: "Choose a persona" });
    expect(within(dialog).getByText("No personas available")).toBeInTheDocument();
  });

  it("shows an inline retry on list error and refetches", async () => {
    personaApi.fetchPersonaBootstrap.mockRejectedValueOnce(new Error("offline"));
    const user = userEvent.setup();
    renderHeader();
    await user.click(await screen.findByRole("button", { name: "Choose a persona" }));
    const dialog = await screen.findByRole("dialog", { name: "Choose a persona" });
    expect(
      await within(dialog).findByText("Couldn’t load personas."),
    ).toBeInTheDocument();
    personaApi.fetchPersonaBootstrap.mockResolvedValue(bootstrap());
    await user.click(within(dialog).getByRole("button", { name: "Retry" }));
    await waitFor(() =>
      expect(personaApi.fetchPersonaBootstrap).toHaveBeenCalledTimes(2),
    );
  });

  it("filters the picker by tags and renders avatar/tag chips", async () => {
    const avatar =
      "data:image/webp;base64,UklGRh4AAABXRUJQVlA4TBEAAAAvAAAAAAfQ//73v/+BiOh/AAA=";
    personaApi.fetchPersonaBootstrap.mockResolvedValue(
      bootstrap({
        personas: [
          persona({
            id: "p-mine",
            key: "my-coach",
            scope: "user",
            name: "My interview coach",
            is_mine: true,
            tags: [{ label: "Focus", icon: "🎯" }],
          }),
          persona({
            id: "p-org",
            key: "team-guide",
            scope: "system",
            name: "Interview coach",
            avatar: { data_url: avatar },
            tags: [{ label: "Interview", icon: "🎤" }],
          }),
        ],
      }),
    );
    renderHeader();
    const { user, dialog } = await openPicker();
    expect(within(dialog).getAllByText("Interview").length).toBeGreaterThan(0);
    expect(within(dialog).getAllByText("Focus").length).toBeGreaterThan(0);
    expect(
      dialog.querySelector('[data-as="persona-avatar"][data-has-image] img'),
    ).toHaveAttribute("src", avatar);

    await user.click(within(dialog).getByRole("button", { name: "Focus" }));
    expect(
      within(dialog).getByRole("button", { name: "My interview coach — Yours" }),
    ).toBeInTheDocument();
    expect(
      within(dialog).queryByRole("button", { name: "Interview coach — Organization" }),
    ).not.toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Clear filters" }));
    expect(
      within(dialog).getByRole("button", { name: "Interview coach — Organization" }),
    ).toBeInTheDocument();
  });

  it("renders asset avatar/tag thumbnails lazily, falls back on error and rejects remote URLs", async () => {
    const assetId = "a".repeat(64);
    const thumb = `/api/v1/personas/media/${assetId}/thumb`;
    const baseBootstrap = bootstrap();
    personaApi.fetchPersonaBootstrap.mockResolvedValue(
      bootstrap({
        personas: [
          ...baseBootstrap.personas,
          persona({
            id: "p-asset",
            key: "asset-coach",
            scope: "user",
            name: "Asset coach",
            is_mine: true,
            avatar: { asset_id: assetId, url: thumb },
            tags: [{ label: "Career", asset_id: assetId, url: thumb }],
          }),
          persona({
            id: "p-remote",
            key: "remote-coach",
            name: "Remote coach",
            avatar: { url: "https://evil.example/avatar.png" },
            tags: [{ label: "Remote", image_url: "https://evil.example/logo.png" }],
          }),
        ],
      }),
    );
    renderHeader();
    const { dialog } = await openPicker();
    const rows = within(dialog);
    expect(rows.getByRole("button", { name: "Asset coach — Yours" })).toBeInTheDocument();
    const avatarImg = dialog.querySelector(
      '[data-as="persona-avatar"] img',
    ) as HTMLImageElement;
    expect(avatarImg).toHaveAttribute("src", thumb);
    expect(avatarImg).toHaveAttribute("loading", "lazy");
    const tagImg = dialog.querySelector('[data-as="persona-tag-chip"] img') as HTMLImageElement;
    expect(tagImg).toHaveAttribute("src", thumb);
    fireEvent.error(avatarImg);
    await waitFor(() =>
      expect(dialog.querySelector('[data-as="persona-avatar"] img')).toBeNull(),
    );
    expect(dialog.innerHTML).not.toContain("evil.example");
  });

  it("wires the manage picker action and keeps duplicate out of the picker", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/"]}>
        <Routes>
          <Route
            path="/"
            element={
              <CareerChatProvider>
                <PersonaHeaderIdentity variant="page" />
              </CareerChatProvider>
            }
          />
          <Route path="/settings/personas" element={<p>personas settings</p>} />
        </Routes>
      </MemoryRouter>,
    );
    await user.click(
      await screen.findByRole("button", {
        name: "Persona: Interview coach. Change persona",
      }),
    );
    const dialog = await screen.findByRole("dialog", { name: "Choose a persona" });
    expect(
      within(dialog).queryByRole("button", { name: "Duplicate Interview coach" }),
    ).not.toBeInTheDocument();
    expect(
      within(dialog).queryByRole("button", { name: "New persona" }),
    ).not.toBeInTheDocument();

    await user.click(
      within(dialog).getByRole("button", { name: "Manage personas" }),
    );
    expect(await screen.findByText("personas settings")).toBeInTheDocument();
  });

  it("passes axe with the picker open", async () => {
    renderHeader();
    await openPicker();
    await expectNoA11yViolations(document.body);
  });
});
