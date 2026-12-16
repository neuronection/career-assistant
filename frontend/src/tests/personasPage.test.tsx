import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import { Personas } from "@/pages/settings/Personas";
import { PersonasAdmin } from "@/pages/settings/PersonasAdmin";
import { useAuthStore } from "@/stores/authStore";
import { expectNoA11yViolations } from "@/tests/a11y";

const personaApi = vi.hoisted(() => ({
  fetchPersonas: vi.fn(),
  fetchPersonaDefault: vi.fn(),
  setPersonaDefault: vi.fn(),
  duplicatePersona: vi.fn(),
  deletePersona: vi.fn(),
  listAdminPersonas: vi.fn(),
  fetchAdminDefault: vi.fn(),
  fetchAdminPersona: vi.fn(),
  diffPersonaVersion: vi.fn(),
  publishPersona: vi.fn(),
  localizePersona: vi.fn(),
  localizeAdminPersona: vi.fn(),
  archivePersona: vi.fn(),
  createAdminPersona: vi.fn(),
  duplicateAdminPersona: vi.fn(),
  discardAdminDraft: vi.fn(),
  reviewAdminLocale: vi.fn(),
  setAdminDefault: vi.fn(),
  setAdminDefaultLock: vi.fn(),
  asPersonaApiError: vi.fn(),
}));

vi.mock("@/api/personas", () => ({
  ...personaApi,
  PersonaApiError: class PersonaApiError extends Error {
    status = 0;
    code: string | null = null;
  },
}));

function persona(overrides: Record<string, unknown> = {}) {
  return {
    id: "p-mine",
    key: "my-coach",
    scope: "user",
    name: "My coach",
    description: "Blunt interview practice.",
    icon: "sparkles",
    accent: "ai",
    status: "draft",
    copyable: true,
    forked_from_id: null,
    current_version_id: "v2",
    is_default: false,
    is_mine: true,
    dropped_tool_keys: [],
    created_at: "2026-12-01T10:00:00Z",
    updated_at: "2026-12-01T10:00:00Z",
    ...overrides,
  };
}

function detail(overrides: Record<string, unknown> = {}) {
  const base = persona(overrides);
  return {
    ...base,
    current_version: {
      id: "v2",
      version: 2,
      default_locale: "en",
      prompt_template: "Be direct.",
      template_engine: "restricted",
      variables_schema: {},
      response_language: "auto",
      language_notes: "",
      generation_config: {},
      content_hash: "hash",
      published_at: null,
      created_at: "2026-12-01T10:00:00Z",
    },
    versions: [
      {
        id: "v2",
        version: 2,
        default_locale: "en",
        prompt_template: "Be direct.",
        template_engine: "restricted",
        variables_schema: {},
        response_language: "auto",
        language_notes: "",
        generation_config: {},
        content_hash: "hash",
        published_at: null,
        created_at: "2026-12-01T10:00:00Z",
      },
    ],
    tools: [],
    skills: [],
    locales: (overrides.locales as unknown[] | undefined) ?? [],
  };
}

function renderPersonal() {
  return render(
    <MemoryRouter initialEntries={["/settings/personas"]}>
      <Routes>
        <Route path="/settings/personas" element={<Personas />} />
        <Route path="/settings/personas/new" element={<p>editor-new</p>} />
        <Route path="/settings/personas/:id" element={<p>editor</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

function renderAdmin() {
  return render(
    <MemoryRouter initialEntries={["/settings/personas-admin"]}>
      <Routes>
        <Route path="/settings/general" element={<p>general-settings</p>} />
        <Route path="/settings/personas-admin" element={<PersonasAdmin />} />
        <Route path="/settings/personas-admin/new" element={<p>admin-editor-new</p>} />
        <Route path="/settings/personas-admin/:id" element={<p>admin-editor</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("personas list", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({ user: { is_admin: true } as never });
    personaApi.fetchPersonaDefault.mockResolvedValue({
      persona_id: null,
      scope: null,
      locked: false,
    });
    personaApi.fetchPersonas.mockResolvedValue([
      persona(),
      persona({
        id: "p-org",
        key: "career-general",
        scope: "system",
        name: "General guide",
        description: "Balanced everyday help.",
        status: "published",
        is_mine: false,
        is_default: true,
      }),
      persona({
        id: "p-archived",
        key: "old",
        name: "Old coach",
        status: "archived",
        is_mine: false,
        copyable: false,
      }),
    ]);
    personaApi.asPersonaApiError.mockImplementation((error: unknown) => ({
      status: 500,
      code: null,
      message: error instanceof Error ? error.message : String(error),
    }));
  });

  it("renders scope, default and status badges with search", async () => {
    const user = userEvent.setup();
    renderPersonal();

    expect(await screen.findByText("My coach")).toBeInTheDocument();
    expect(screen.getByText("General guide")).toBeInTheDocument();
    expect(screen.getByText("Old coach")).toBeInTheDocument();
    expect(screen.getAllByText("Yours").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Built-in").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Default").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Published").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Archived").length).toBeGreaterThan(0);

    await user.type(screen.getByRole("textbox", { name: "Search personas" }), "general");
    expect(screen.getByText("General guide")).toBeInTheDocument();
    expect(screen.queryByText("My coach")).not.toBeInTheDocument();
    expect(screen.queryByText("Old coach")).not.toBeInTheDocument();
  });

  it("shows an error and retries", async () => {
    const user = userEvent.setup();
    personaApi.fetchPersonas
      .mockRejectedValueOnce(new Error("list exploded"))
      .mockResolvedValueOnce([persona()]);
    renderPersonal();

    expect(await screen.findByText("list exploded")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("My coach")).toBeInTheDocument();
  });

  it("duplicates, names dropped tools, and makes a default", async () => {
    const user = userEvent.setup();
    personaApi.duplicatePersona.mockResolvedValue(
      persona({ id: "p-copy", name: "Copy of My coach", dropped_tool_keys: ["web_search"] }),
    );
    personaApi.setPersonaDefault.mockResolvedValue({
      persona_id: "p-mine",
      scope: "user",
      locked: false,
    });
    renderPersonal();

    await user.click(await screen.findByRole("button", { name: "Duplicate My coach" }));
    expect(
      await screen.findByText(
        "Created Copy of My coach without tools you no longer have access to: web_search.",
      ),
    ).toBeInTheDocument();
    expect(personaApi.duplicatePersona).toHaveBeenCalledWith("p-mine");

    await user.click(screen.getByRole("button", { name: "Make My coach the default persona" }));
    expect(personaApi.setPersonaDefault).toHaveBeenCalledWith("p-mine");
  });

  it("confirms a typed-echo delete and calls the API", async () => {
    const user = userEvent.setup();
    personaApi.deletePersona.mockResolvedValue(undefined);
    renderPersonal();

    await user.click(await screen.findByRole("button", { name: "Delete My coach" }));
    const dialog = await screen.findByRole("dialog", { name: "Delete this persona?" });
    await user.type(within(dialog).getByLabelText("Type My coach to confirm"), "My coach");
    await user.click(within(dialog).getByRole("button", { name: "Delete" }));

    await waitFor(() => expect(personaApi.deletePersona).toHaveBeenCalledWith("p-mine"));
  });

  it("has no axe violations", async () => {
    renderPersonal();
    await screen.findByText("My coach");
    await expectNoA11yViolations(screen.getByTestId("settings-personas"));
  });

  it("uses 44px touch targets for the list's compact buttons", async () => {
    renderPersonal();
    await screen.findByText("My coach");
    expect(screen.getByRole("button", { name: "New persona" }).className).toContain(
      "max-sm:min-h-11",
    );
  });

  it("paginates the card grid and opens a card on its deep-linkable route", async () => {
    const user = userEvent.setup();
    const many = Array.from({ length: 25 }, (_, index) =>
      persona({
        id: `p-${index + 1}`,
        name: `Persona ${String(index + 1).padStart(2, "0")}`,
        is_mine: index === 0,
      }),
    );
    personaApi.fetchPersonas.mockResolvedValue(many);
    renderPersonal();

    expect(await screen.findByText("Persona 01")).toBeInTheDocument();
    expect(screen.getByText("Showing 20 of 25")).toBeInTheDocument();
    expect(screen.queryByText("Persona 21")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Next page" }));
    expect(screen.getByText("Persona 21")).toBeInTheDocument();
    expect(screen.queryByText("Persona 01")).not.toBeInTheDocument();
    expect(screen.getByText("Showing 5 of 25")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Open Persona 21" }));
    expect(await screen.findByText("editor")).toBeInTheDocument();
  });

  it("renders asset avatar/tag thumbnails lazily with error fallback and rejects remote URLs", async () => {
    const assetId = "a".repeat(64);
    const thumb = `/api/v1/personas/media/${assetId}/thumb`;
    personaApi.fetchPersonas.mockResolvedValue([
      persona({
        id: "p-asset",
        name: "Asset coach",
        avatar: { asset_id: assetId, url: thumb },
        tags: [{ label: "Career", asset_id: assetId, url: thumb }],
      }),
      persona({
        id: "p-remote",
        name: "Remote coach",
        is_mine: true,
        avatar: { url: "https://evil.example/avatar.png" },
        tags: [{ label: "Remote", image_url: "https://evil.example/logo.png" }],
      }),
    ]);
    renderPersonal();
    expect(await screen.findByText("Asset coach")).toBeInTheDocument();

    const card = document.querySelector(
      '[data-as="persona-card"][data-persona-id="p-asset"]',
    ) as HTMLElement;
    const avatarImg = card.querySelector(
      '[data-as="persona-avatar"] img',
    ) as HTMLImageElement;
    expect(avatarImg).toHaveAttribute("src", thumb);
    expect(avatarImg).toHaveAttribute("loading", "lazy");
    const tagImg = card.querySelector('[data-as="persona-tag-chip"] img') as HTMLImageElement;
    expect(tagImg).toHaveAttribute("src", thumb);
    expect(tagImg).toHaveAttribute("loading", "lazy");

    fireEvent.error(avatarImg);
    await waitFor(() =>
      expect(card.querySelector('[data-as="persona-avatar"] img')).toBeNull(),
    );
    expect(card.querySelector('[data-as="persona-avatar"] svg')).not.toBeNull();

    const remoteCard = document.querySelector(
      '[data-as="persona-card"][data-persona-id="p-remote"]',
    ) as HTMLElement;
    expect(remoteCard.querySelector("img")).toBeNull();
    expect(remoteCard.innerHTML).not.toContain("evil.example");
  });

  it("filters cards by tags and hides delete on read-only rows", async () => {
    const user = userEvent.setup();
    personaApi.fetchPersonas.mockResolvedValue([
      persona({
        id: "p-mine",
        name: "Focus coach",
        is_mine: true,
        tags: [{ label: "Focus", icon: "🎯" }],
      }),
      persona({
        id: "p-other",
        name: "Shared coach",
        is_mine: false,
        scope: "system",
        tags: [{ label: "Interview", icon: "🎤" }],
      }),
    ]);
    renderPersonal();
    expect(await screen.findByText("Shared coach")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Delete Shared coach" }),
    ).not.toBeInTheDocument();
    expect(screen.getByText("Focus")).toBeInTheDocument();

    await user.click(screen.getByRole("combobox", { name: "Filter by tags" }));
    await user.click(await screen.findByRole("option", { name: "Focus" }));
    expect(screen.getByText("Focus coach")).toBeInTheDocument();
    expect(screen.queryByText("Shared coach")).not.toBeInTheDocument();
  });
});

describe("instance personas admin", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({ user: { is_admin: true } as never });
    personaApi.listAdminPersonas.mockResolvedValue([
      persona({
        id: "p-admin",
        key: "career-general",
        scope: "system",
        name: "General guide",
        description: "Balanced everyday help.",
        status: "draft",
        is_mine: false,
      }),
    ]);
    personaApi.fetchAdminDefault.mockResolvedValue({
      persona_id: "p-admin",
      scope: "system",
      locked: false,
    });
    personaApi.fetchAdminPersona.mockResolvedValue(detail({ id: "p-admin", scope: "system" }));
    personaApi.diffPersonaVersion.mockResolvedValue({
      diff_hash: "diff-hash",
      from_version: 1,
      to_version: 2,
      prompt_diff: "+ Be direct.",
      tool_diff: [],
      skill_diff: [],
    });
    personaApi.publishPersona.mockResolvedValue(persona({ status: "published" }));
    personaApi.setAdminDefaultLock.mockResolvedValue({
      persona_id: "p-admin",
      scope: "system",
      locked: true,
    });
    personaApi.asPersonaApiError.mockImplementation((error: unknown) => ({
      status: 500,
      code: null,
      message: error instanceof Error ? error.message : String(error),
    }));
  });

  it("publishes with the reviewed diff hash and a change note", async () => {
    const user = userEvent.setup();
    renderAdmin();

    await user.click(await screen.findByRole("button", { name: "Publish General guide" }));
    const note = await screen.findByLabelText("Change note");
    expect(screen.getByText("+ Be direct.")).toBeInTheDocument();
    await user.type(note, "Tightened the intro.");
    await user.click(screen.getByRole("button", { name: "Publish version" }));

    await waitFor(() =>
      expect(personaApi.publishPersona).toHaveBeenCalledWith("p-admin", {
        change_note: "Tightened the intro.",
        confirm_diff_hash: "diff-hash",
        expected_revision: 0,
      }),
    );
  });

  it("requires acknowledgement before publishing unreviewed machine locales", async () => {
    const user = userEvent.setup();
    personaApi.fetchAdminPersona.mockResolvedValue(
      detail({
        id: "p-admin",
        scope: "system",
        name: "General guide",
        locales: [
          {
            id: "loc-fr",
            locale: "fr",
            revision: 1,
            name: "Guide général",
            description: "",
            language_notes: "",
            status: "draft",
            source: "machine",
            reviewed_at: null,
          },
        ],
      }),
    );
    renderAdmin();

    await user.click(await screen.findByRole("button", { name: "Publish General guide" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Unreviewed AI-generated locales")).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText("Change note"), "Ship it");
    const submit = within(dialog).getByRole("button", { name: "Publish version" });
    expect(submit).toBeDisabled();
    await user.click(
      within(dialog).getByRole("checkbox", {
        name: /I understand these machine locales are unreviewed/i,
      }),
    );
    expect(submit).toBeEnabled();
    await user.click(submit);
    await waitFor(() =>
      expect(personaApi.publishPersona).toHaveBeenCalledWith("p-admin", {
        change_note: "Ship it",
        confirm_diff_hash: "diff-hash",
        expected_revision: 0,
      }),
    );
  });

  it("retries a stale publish with the refreshed revision and diff hash", async () => {
    const user = userEvent.setup();
    const listed = persona({
      id: "p-admin",
      key: "career-general",
      scope: "system",
      name: "General guide",
      status: "published",
      has_draft: true,
      draft_revision: 3,
      is_mine: false,
    });
    personaApi.listAdminPersonas.mockResolvedValue([listed]);
    const firstDetail = detail({ ...listed, draft_revision: 3, has_draft: true });
    const freshDetail = detail({ ...listed, draft_revision: 4, has_draft: true });
    let fetches = 0;
    personaApi.fetchAdminPersona.mockImplementation(async () => {
      fetches += 1;
      return fetches === 1 ? firstDetail : freshDetail;
    });
    personaApi.diffPersonaVersion
      .mockResolvedValueOnce({
        diff_hash: "hash-old",
        from_version: 2,
        to_version: 3,
        prompt_diff: "+ Old change.",
        identity_diff: [],
        locale_diff: [],
        tool_diff: [],
        skill_diff: [],
      })
      .mockResolvedValueOnce({
        diff_hash: "hash-new",
        from_version: 2,
        to_version: 3,
        prompt_diff: "+ New change.",
        identity_diff: [],
        locale_diff: [],
        tool_diff: [],
        skill_diff: [],
      });
    const stale = Object.assign(new Error("changed"), { name: "PersonaApiError" });
    personaApi.asPersonaApiError.mockImplementation((error: unknown) => {
      if (error === stale) {
        return { status: 409, code: "diff_changed", message: "The draft changed" };
      }
      return {
        status: 500,
        code: null,
        message: error instanceof Error ? error.message : String(error),
      };
    });
    personaApi.publishPersona
      .mockRejectedValueOnce(stale)
      .mockResolvedValueOnce(persona({ id: "p-admin", status: "published" }));
    renderAdmin();

    await user.click(await screen.findByRole("button", { name: "Publish General guide" }));
    await user.type(await screen.findByLabelText("Change note"), "Retry me");
    await user.click(screen.getByRole("button", { name: "Publish version" }));
    expect(
      await screen.findByText(/draft changed since you opened this dialog/i),
    ).toBeInTheDocument();
    expect(await screen.findByText("+ New change.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Publish version" }));
    await waitFor(() =>
      expect(personaApi.publishPersona).toHaveBeenLastCalledWith("p-admin", {
        change_note: "Retry me",
        confirm_diff_hash: "hash-new",
        expected_revision: 4,
      }),
    );
  });

  it("renders identity/media-only diffs in the admin publish dialog", async () => {
    const user = userEvent.setup();
    personaApi.diffPersonaVersion.mockResolvedValue({
      diff_hash: "identity-hash",
      from_version: 1,
      to_version: 2,
      prompt_diff: "",
      identity_diff: [{ key: "avatar", before: null, after: { sha256: "abc" } }],
      locale_diff: [],
      tool_diff: [],
      skill_diff: [],
    });
    renderAdmin();

    await user.click(await screen.findByRole("button", { name: "Publish General guide" }));
    const sections = await screen.findByTestId("persona-diff-sections");
    expect(within(sections).getByText("Identity & media")).toBeInTheDocument();
    expect(within(sections).getByText("Avatar:")).toBeInTheDocument();
    expect(within(sections).getByText("Image attached")).toBeInTheDocument();
    expect(within(sections).getByText("No instruction changes.")).toBeInTheDocument();
    expect(within(sections).getByText("No locale changes.")).toBeInTheDocument();
    expect(within(sections).getByText("No tool changes.")).toBeInTheDocument();
    expect(within(sections).getByText("No skill changes.")).toBeInTheDocument();
  });

  it("locks the instance default from the header", async () => {
    const user = userEvent.setup();
    renderAdmin();

    await user.click(await screen.findByRole("button", { name: "Lock default" }));
    const dialog = await screen.findByRole("dialog", { name: "Lock the instance default?" });
    await user.click(within(dialog).getByRole("button", { name: "Lock default" }));

    await waitFor(() => expect(personaApi.setAdminDefaultLock).toHaveBeenCalledWith(true));
  });

  it("redirects non-admins without mounting the page", async () => {
    useAuthStore.setState({ user: { is_admin: false } as never });
    renderAdmin();
    expect(await screen.findByText("general-settings")).toBeInTheDocument();
    expect(screen.queryByTestId("settings-personas-admin")).not.toBeInTheDocument();
    expect(personaApi.listAdminPersonas).not.toHaveBeenCalled();
  });

  it("hides duplicate on draft-backed rows and duplicates clean rows via the admin endpoint", async () => {
    const user = userEvent.setup();
    personaApi.listAdminPersonas.mockResolvedValue([
      persona({
        id: "p-admin",
        key: "career-general",
        scope: "system",
        name: "General guide",
        status: "published",
        has_draft: true,
        draft_revision: 3,
      }),
      persona({
        id: "p-clean",
        key: "career-clean",
        scope: "system",
        name: "Clean guide",
        status: "published",
        has_draft: false,
      }),
    ]);
    personaApi.duplicateAdminPersona.mockResolvedValue(
      persona({ id: "p-copy", name: "Copy of Clean guide", scope: "system" }),
    );
    renderAdmin();
    expect(await screen.findByText("Draft pending")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Duplicate General guide" }),
    ).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Duplicate Clean guide" }));
    await waitFor(() =>
      expect(personaApi.duplicateAdminPersona).toHaveBeenCalledWith("p-clean"),
    );
  });

  it("archives with typed confirmation", async () => {
    const user = userEvent.setup();
    personaApi.archivePersona.mockResolvedValue(persona({ status: "archived" }));
    renderAdmin();
    await user.click(
      await screen.findByRole("button", { name: "Archive General guide" }),
    );
    const dialog = await screen.findByRole("dialog", {
      name: "Archive General guide?",
    });
    await user.type(
      within(dialog).getByLabelText("Type General guide to confirm"),
      "General guide",
    );
    await user.click(within(dialog).getByRole("button", { name: "Archive" }));
    await waitFor(() =>
      expect(personaApi.archivePersona).toHaveBeenCalledWith("p-admin"),
    );
  });
});
