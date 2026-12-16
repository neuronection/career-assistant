import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";

import { PersonaEditor } from "@/components/settings/personas/PersonaEditor";
import { useAuthStore } from "@/stores/authStore";
import { expectNoA11yViolations } from "@/tests/a11y";
import { personaPackSchemaErrors } from "@/tests/personaSchema";

const personaApi = vi.hoisted(() => ({
  fetchSkillPacks: vi.fn(),
  fetchPersonaBootstrap: vi.fn(),
  fetchPersonas: vi.fn(),
  listAdminPersonas: vi.fn(),
  fetchPersonaDefault: vi.fn(),
  fetchAdminDefault: vi.fn(),
  fetchPersona: vi.fn(),
  fetchAdminPersona: vi.fn(),
  createPersona: vi.fn(),
  createAdminPersona: vi.fn(),
  updatePersona: vi.fn(),
  updateAdminPersona: vi.fn(),
  deletePersona: vi.fn(),
  duplicatePersona: vi.fn(),
  duplicateAdminPersona: vi.fn(),
  discardAdminDraft: vi.fn(),
  reviewAdminLocale: vi.fn(),
  publishPersona: vi.fn(),
  localizePersona: vi.fn(),
  localizeAdminPersona: vi.fn(),
  archivePersona: vi.fn(),
  fetchPersonaVersions: vi.fn(),
  diffPersonaVersion: vi.fn(),
  restorePersonaVersion: vi.fn(),
  previewPersona: vi.fn(),
  previewAdminPersona: vi.fn(),
  setPersonaDefault: vi.fn(),
  setAdminDefault: vi.fn(),
  setAdminDefaultLock: vi.fn(),
  asPersonaApiError: vi.fn(),
  uploadPersonaMedia: vi.fn(),
}));

vi.mock("@/api/personas", () => ({
  ...personaApi,
  PERSONA_MEDIA_UPLOAD_MAX_BYTES: 5 * 1024 * 1024,
  PersonaApiError: class PersonaApiError extends Error {
    status = 0;
    code: string | null = null;
  },
}));

function version(overrides: Record<string, unknown> = {}) {
  return {
    id: "v2",
    version: 2,
    default_locale: "en",
    prompt_template: "You are a blunt interview coach for {{user.first_name}}.",
    template_engine: "restricted",
    variables_schema: {},
    response_language: "auto",
    language_notes: "Keep answers short.",
    generation_config: {},
    content_hash: "hash",
    published_at: null,
    created_at: "2026-12-01T10:00:00Z",
    ...overrides,
  };
}

function detail(overrides: Record<string, unknown> = {}) {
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
    created_at: "2026-12-01T10:00:00Z",
    updated_at: "2026-12-01T10:00:00Z",
    current_version: version(),
    versions: [version()],
    tools: [
      {
        tool_key: "read_profile",
        mode: "allow",
        title: "Read your profile",
        group: "retrieval",
        risk_class: "read-only",
        available: true,
        entitled: true,
      },
    ],
    skills: [
      {
        skill_key: "interview",
        skill_version_id: null,
        activation: "available",
        variables: { tone: "direct" },
        priority: 0,
        title: "Interview",
        available: true,
      },
    ],
    locales: [
      {
        id: "loc-de",
        locale: "de",
        revision: 1,
        name: "Mein Coach",
        description: "Direkte Übung.",
        language_notes: "",
        status: "published",
        source: "authored",
      },
    ],
    ...overrides,
  };
}

function catalog() {
  return [
    {
      key: "read_profile",
      title: "Read your profile",
      group: "retrieval",
      risk_class: "read-only",
      available: true,
      entitled: true,
      always_on: false,
    },
    {
      key: "web_search",
      title: "Web search",
      group: "external",
      risk_class: "read-only",
      available: true,
      entitled: true,
      always_on: false,
    },
    {
      key: "set_stage",
      title: "Move application stage",
      group: "action",
      risk_class: "state-changing",
      available: true,
      entitled: true,
      always_on: false,
    },
    {
      key: "delete_note",
      title: "Delete note",
      group: "action",
      risk_class: "destructive",
      available: true,
      entitled: true,
      always_on: false,
    },
    {
      key: "web_lookup",
      title: "Lookup online",
      group: "external",
      risk_class: "read-only",
      available: true,
      entitled: false,
      always_on: false,
    },
  ];
}

function renderEditor(path = "/settings/personas/p-mine") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/settings/personas" element={<p>list</p>} />
        <Route path="/settings/personas/new" element={<PersonaEditor scope="user" />} />
        <Route path="/settings/personas/:id" element={<PersonaEditor scope="user" />} />
      </Routes>
    </MemoryRouter>,
  );
}

function renderAdminEditor(path = "/settings/personas-admin/p-admin") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/settings/general" element={<p>general</p>} />
        <Route path="/settings/personas-admin" element={<p>list</p>} />
        <Route
          path="/settings/personas-admin/new"
          element={<PersonaEditor scope="system" />}
        />
        <Route
          path="/settings/personas-admin/:id"
          element={<PersonaEditor scope="system" />}
        />
      </Routes>
    </MemoryRouter>,
  );
}

async function loadEditor() {
  renderEditor();
  await screen.findByDisplayValue("My coach");
  return screen.getByTestId("persona-editor");
}

describe("persona editor", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({ user: { is_admin: false } as never });
    personaApi.fetchSkillPacks.mockResolvedValue([
      {
        id: "sp-interview-3",
        key: "interview",
        version: 3,
        title: "Interview",
        task: "chat",
        status: "published",
        scope: "system",
        active: true,
        instructions: "",
      },
      {
        id: "sp-cv-2",
        key: "cv",
        version: 2,
        title: "CV",
        task: "chat",
        status: "published",
        scope: "system",
        active: true,
        instructions: "",
      },
    ]);
    personaApi.fetchPersonaBootstrap.mockResolvedValue({
      enabled: true,
      personas: [],
      default: null,
      pinned: null,
      tool_catalog: catalog(),
      unavailable_tools: [],
      localize_available: false,
      localize_disabled_reason: "disabled",
    });
    personaApi.fetchPersonas.mockResolvedValue([detail()]);
    personaApi.fetchPersonaDefault.mockResolvedValue({
      persona_id: null,
      scope: null,
      locked: false,
    });
    personaApi.fetchPersona.mockResolvedValue(detail());
    personaApi.updatePersona.mockResolvedValue(detail({ name: "Renamed coach" }));
    personaApi.createPersona.mockResolvedValue(detail({ id: "p-new", name: "New coach" }));
    personaApi.setPersonaDefault.mockResolvedValue({
      persona_id: "p-mine",
      scope: "user",
      locked: false,
    });
    personaApi.previewAdminPersona.mockImplementation(async (_id, payload) => ({
      rendered_persona_layer: `Server preview: ${payload.prompt_template ?? ""}`,
      token_estimate: 7,
      unknown_variables: [],
      fallback: false,
    }));
    personaApi.listAdminPersonas.mockResolvedValue([]);
    personaApi.fetchAdminDefault.mockResolvedValue({
      persona_id: null,
      scope: null,
      locked: false,
    });
    personaApi.fetchAdminPersona.mockResolvedValue(
      detail({ id: "p-admin", scope: "system", name: "Instance coach", is_mine: false }),
    );
    personaApi.asPersonaApiError.mockImplementation((error: unknown) => {
      if (error instanceof Error) {
        return { status: 500, code: null, message: error.message };
      }
      return { status: 500, code: null, message: String(error) };
    });
  });

  it("loads fields, tool matrix groups/risks and always-on rows", async () => {
    await loadEditor();

    expect(screen.getByLabelText("Name")).toHaveValue("My coach");
    expect(screen.getByLabelText("Description")).toHaveValue("Blunt interview practice.");
    expect(screen.getByLabelText("Language notes")).toHaveValue("Keep answers short.");

    // This persona already has tool rules, so the matrix is open.
    const matrix = document.querySelector('[data-as="tool-access-matrix"]') as HTMLElement;
    expect(matrix).not.toBeNull();
    expect(within(matrix).getByText("Search & retrieval")).toBeInTheDocument();
    expect(within(matrix).getByText("External services")).toBeInTheDocument();
    expect(within(matrix).getByText("Read", { selector: "span" })).toBeInTheDocument();
    expect(within(matrix).getAllByText("External").length).toBeGreaterThan(0);
    expect(within(matrix).getByText("Needs approval")).toBeInTheDocument();
    expect(within(matrix).getByText("Always requires approval")).toBeInTheDocument();
    expect(within(matrix).getByText("Load skill")).toBeInTheDocument();
    expect(within(matrix).getAllByText("Always available").length).toBeGreaterThan(0);
    expect(within(matrix).getByText("Not available to you")).toBeInTheDocument();

    expect(screen.getByText("Languages & locales")).toBeInTheDocument();
    expect(screen.getByDisplayValue("Mein Coach")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Version history" })).toBeInTheDocument();
  });

  it("saves the nested payload and keeps the draft on error", async () => {
    const user = userEvent.setup();
    await loadEditor();

    const name = screen.getByLabelText("Name");
    await user.clear(name);
    await user.type(name, "Renamed coach");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(personaApi.updatePersona).toHaveBeenCalledTimes(1));
    const [id, body] = personaApi.updatePersona.mock.calls[0] as [string, Record<string, unknown>];
    expect(id).toBe("p-mine");
    expect(body).toMatchObject({
      name: "Renamed coach",
      description: "Blunt interview practice.",
      accent: "ai",
      response_language: "auto",
      tool_rules: [{ tool_key: "read_profile", mode: "allow" }],
      skill_defaults: [
        expect.objectContaining({ skill_key: "interview", activation: "available" }),
      ],
      locales: [
        expect.objectContaining({ locale: "de", name: "Mein Coach" }),
      ],
    });

    // A failed save keeps the edited draft and shows an alert with retry.
    personaApi.updatePersona.mockRejectedValueOnce(new Error("server says no"));
    await user.clear(screen.getByLabelText("Name"));
    await user.type(screen.getByLabelText("Name"), "Still mine");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("server says no");
    expect(screen.getByLabelText("Name")).toHaveValue("Still mine");
  });

  it("blocks unknown template tokens and empty names inline", async () => {
    const user = userEvent.setup();
    await loadEditor();

    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "" } });
    const prompt = screen.getByRole("textbox", { name: "Instructions" });
    fireEvent.change(prompt, { target: { value: "Hello {{not.a.variable}}" } });
    expect(screen.getByLabelText("Name")).toHaveValue("");
    const save = screen.getByRole("button", { name: "Save" });
    expect(save).toBeDisabled();
    expect(screen.getByTestId("persona-save-reason")).toHaveTextContent(
      /Fix the highlighted fields/i,
    );
    await user.click(save);

    const alerts = screen
      .getAllByRole("alert")
      .map((node) => node.textContent)
      .join(" ");
    expect(alerts).toMatch(/name of 1–40/i);
    expect(alerts).toMatch(/Unknown variables/);
    expect(personaApi.updatePersona).not.toHaveBeenCalled();
  });

  it("wires the dirty guard, Ctrl+S and beforeunload", async () => {
    const user = userEvent.setup();
    await loadEditor();

    await user.type(screen.getByLabelText("Name"), "!");
    const before = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(before);
    expect(before.defaultPrevented).toBe(true);

    fireEvent.keyDown(window, { key: "s", ctrlKey: true });
    await waitFor(() => expect(personaApi.updatePersona).toHaveBeenCalledTimes(1));
  });

  it("creates a persona from the new route", async () => {
    const user = userEvent.setup();
    renderEditor("/settings/personas/new");
    await screen.findByRole("heading", { name: "New persona" });

    await user.type(screen.getByLabelText("Name"), "New coach");
    await user.type(screen.getByLabelText("Description"), "Fresh start.");
    await user.click(screen.getByRole("button", { name: "Save & Create" }));

    await waitFor(() => expect(personaApi.createPersona).toHaveBeenCalledTimes(1));
    expect(personaApi.createPersona.mock.calls[0]![0]).toMatchObject({
      name: "New coach",
      description: "Fresh start.",
      tool_rules: [],
    });
  });

  it("pins a specific skill version and sends its UUID", async () => {
    const user = userEvent.setup();
    await loadEditor();

    const versionSelect = screen.getByRole("combobox", {
      name: "Version for Interview",
    });
    expect(versionSelect).toHaveTextContent("Latest published (unpinned)");
    await user.click(versionSelect);
    await user.click(await screen.findByRole("option", { name: "v3 (current)" }));
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(personaApi.updatePersona).toHaveBeenCalledTimes(1));
    const [, body] = personaApi.updatePersona.mock.calls[0] as [string, Record<string, unknown>];
    expect(body.skill_defaults).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          skill_key: "interview",
          skill_version_id: "sp-interview-3",
        }),
      ]),
    );
  });

  it("blocks a stale pinned skill version before calling the server", async () => {
    const user = userEvent.setup();
    personaApi.fetchPersona.mockResolvedValue(
      detail({
        skills: [
          {
            skill_key: "interview",
            skill_version_id: "gone-version",
            activation: "available",
            variables: {},
            priority: 0,
            title: "Interview",
            available: true,
          },
        ],
      }),
    );
    await loadEditor();
    await user.type(screen.getByLabelText("Name"), "!");
    expect(
      screen.getByRole("combobox", { name: "Version for Interview" }),
    ).toHaveTextContent("Pinned version unavailable");
    expect(screen.getAllByText("Pinned version unavailable").length).toBeGreaterThan(0);
    await user.click(screen.getByRole("button", { name: "Save" }));

    const alerts = screen
      .getAllByRole("alert")
      .map((node) => node.textContent)
      .join(" ");
    expect(alerts).toMatch(/skill versions are unavailable/i);
    expect(personaApi.updatePersona).not.toHaveBeenCalled();
  });

  it("renders the admin draft preview from the server endpoint", async () => {
    useAuthStore.setState({ user: { is_admin: true } as never });
    renderAdminEditor();
    await screen.findByDisplayValue("Instance coach");

    await waitFor(() => expect(personaApi.previewAdminPersona).toHaveBeenCalled());
    await waitFor(() =>
      expect(screen.getByTestId("persona-preview")).toHaveTextContent(
        "Server preview: You are a blunt interview coach",
      ),
    );
    const lastCall = personaApi.previewAdminPersona.mock.calls[
      personaApi.previewAdminPersona.mock.calls.length - 1
    ] as [string, { prompt_template?: string }] | undefined;
    expect(lastCall?.[0]).toBe("p-admin");
    expect(lastCall?.[1].prompt_template).toContain("blunt interview coach");
  });

  it("renders avatar/tags and saves them with contract snake_case keys", async () => {
    const user = userEvent.setup();
    const avatar =
      "data:image/webp;base64,UklGRh4AAABXRUJQVlA4TBEAAAAvAAAAAAfQ//73v/+BiOh/AAA=";
    const tagImage =
      "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==";
    personaApi.fetchPersona.mockResolvedValue(
      detail({
        avatar: { data_url: avatar },
        tags: [
          { label: "Interview", icon: "🎯" },
          { label: "Career", image_url: tagImage },
        ],
      }),
    );
    personaApi.fetchPersonas.mockResolvedValue([
      detail({
        avatar: { data_url: avatar },
        tags: [{ label: "Interview", icon: "🎯" }],
      }),
    ]);
    await loadEditor();

    expect(
      document.querySelector('[data-as="persona-avatar-preview"] img'),
    ).toHaveAttribute("src", avatar);
    expect(screen.getAllByText("Interview").length).toBeGreaterThan(0);
    expect(screen.getByText("Career")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Add tag" }));
    await user.type(screen.getByLabelText("Label 3"), "Focus");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(personaApi.updatePersona).toHaveBeenCalledTimes(1));
    const [, body] = personaApi.updatePersona.mock.calls[0] as [
      string,
      Record<string, unknown>,
    ];
    expect(body.avatar).toEqual({ data_url: avatar });
    expect(body.tags).toEqual([
      { label: "Interview", icon: "🎯" },
      { label: "Career", image_url: tagImage },
      { label: "Focus" },
    ]);
    const serialized = JSON.stringify(body);
    expect(serialized).not.toContain("avatarUrl");
    expect(serialized).not.toContain("imageUrl");
  });

  it("admin locale review refreshes the draft revision without dropping unsaved edits", async () => {
    const user = userEvent.setup();
    useAuthStore.setState({ user: { is_admin: true } as never });
    const adminDetail = detail({
      id: "p-admin",
      scope: "system",
      name: "Instance coach",
      is_mine: false,
      draft_revision: 5,
      has_draft: true,
      locales: [
        {
          id: "loc-de",
          locale: "de",
          revision: 1,
          name: "Mein Coach",
          description: "Direkte Übung.",
          language_notes: "",
          status: "draft",
          source: "machine",
          reviewed_at: null,
        },
      ],
    });
    const reviewedLocale = {
      ...adminDetail.locales![0],
      status: "published",
      reviewed_at: "2026-12-15T10:00:00Z",
    };
    const afterReview = detail({
      ...adminDetail,
      draft_revision: 6,
      locales: [reviewedLocale],
    });
    let adminFetches = 0;
    personaApi.fetchAdminPersona.mockImplementation(async () => {
      adminFetches += 1;
      return adminFetches === 1 ? adminDetail : afterReview;
    });
    personaApi.reviewAdminLocale.mockResolvedValue(reviewedLocale);
    personaApi.updateAdminPersona.mockResolvedValue(
      detail({ ...adminDetail, default_locale: "de" }),
    );
    renderAdminEditor();
    await screen.findByDisplayValue("Instance coach");
    await user.click(
      screen.getByTestId("settings-section-locales-toggle"),
    );

    expect(screen.getByText("Machine")).toBeInTheDocument();
    expect(screen.getByText("Needs review")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Name"), "!");
    await user.click(screen.getByRole("button", { name: "Mark reviewed" }));
    await waitFor(() =>
      expect(personaApi.reviewAdminLocale).toHaveBeenCalledWith("p-admin", "de", true),
    );
    await waitFor(() => expect(adminFetches).toBeGreaterThanOrEqual(2));
    expect(await screen.findByText("Reviewed")).toBeInTheDocument();
    expect(screen.getByLabelText("Name")).toHaveValue("Instance coach!");

    await user.click(screen.getByRole("combobox", { name: "English" }));
    await user.click(await screen.findByRole("option", { name: /Deutsch/ }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(personaApi.updateAdminPersona).toHaveBeenCalledTimes(1),
    );
    const [, body] = personaApi.updateAdminPersona.mock.calls[0] as [
      string,
      Record<string, unknown>,
    ];
    expect(body.name).toBe("Instance coach!");
    expect(body.default_locale).toBe("de");
    expect(body.expected_revision).toBe(6);
  });

  it("publishes with required note, expected revision and stale-hash recovery", async () => {
    const user = userEvent.setup();
    useAuthStore.setState({ user: { is_admin: true } as never });
    const adminDetail = detail({
      id: "p-admin",
      scope: "system",
      name: "Instance coach",
      is_mine: false,
      draft_revision: 7,
      has_draft: true,
    });
    personaApi.fetchAdminPersona.mockResolvedValue(adminDetail);
    personaApi.diffPersonaVersion.mockResolvedValue({
      diff_hash: "hash-1",
      from_version: 1,
      to_version: 2,
      prompt_diff: "+ Be direct.",
      tool_diff: [],
      skill_diff: [],
    });
    const stale = Object.assign(new Error("changed"), {
      name: "PersonaApiError",
    });
    personaApi.asPersonaApiError.mockImplementation((error: unknown) => {
      if (error === stale) return { status: 409, code: "diff_changed", message: "The draft changed" };
      return {
        status: 500,
        code: null,
        message: error instanceof Error ? error.message : String(error),
      };
    });
    personaApi.publishPersona
      .mockRejectedValueOnce(stale)
      .mockResolvedValueOnce(detail({ id: "p-admin", status: "published" }));
    renderAdminEditor();
    await screen.findByDisplayValue("Instance coach");

    // Dirty guard disables publish until saved.
    await user.type(screen.getByLabelText("Name"), "!");
    const publishButton = screen.getByRole("button", { name: "Publish" });
    expect(publishButton).toBeDisabled();
    await user.clear(screen.getByLabelText("Name"));
    await user.type(screen.getByLabelText("Name"), "Instance coach");
    expect(screen.getByRole("button", { name: "Publish" })).toBeEnabled();

    await user.click(screen.getByRole("button", { name: "Publish" }));
    const submit = await screen.findByRole("button", { name: "Publish version" });
    expect(submit).toBeDisabled();
    await user.type(screen.getByLabelText("Change note"), "Tightened intro");
    expect(submit).toBeEnabled();
    await user.click(submit);

    expect(
      await screen.findByText(/draft changed since you opened this dialog/i),
    ).toBeInTheDocument();
    expect(personaApi.diffPersonaVersion).toHaveBeenCalledTimes(2);
    await user.click(screen.getByRole("button", { name: "Publish version" }));
    await waitFor(() =>
      expect(personaApi.publishPersona).toHaveBeenLastCalledWith("p-admin", {
        change_note: "Tightened intro",
        confirm_diff_hash: "hash-1",
        expected_revision: 7,
      }),
    );
  });

  it("discards an admin draft and compares/restores versions", async () => {
    const user = userEvent.setup();
    useAuthStore.setState({ user: { is_admin: true } as never });
    const v1 = version({ id: "v1", version: 1, prompt_template: "Old prompt" });
    const v2 = version({ id: "v2", version: 2, prompt_template: "New prompt" });
    const adminDetail = detail({
      id: "p-admin",
      scope: "system",
      name: "Instance coach",
      is_mine: false,
      has_draft: true,
      draft_revision: 2,
      versions: [v1, v2],
    });
    personaApi.fetchAdminPersona.mockResolvedValue(adminDetail);
    personaApi.discardAdminDraft.mockResolvedValue(
      detail({ id: "p-admin", scope: "system", has_draft: false }),
    );
    personaApi.diffPersonaVersion.mockResolvedValue({
      diff_hash: "h",
      from_version: 1,
      to_version: 2,
      prompt_diff: "--- Old\n+++ New",
      tool_diff: [],
      skill_diff: [],
    });
    personaApi.restorePersonaVersion.mockResolvedValue(v1);
    renderAdminEditor("/settings/personas-admin/p-admin#history");
    await screen.findByDisplayValue("Instance coach");

    await user.click(screen.getByRole("button", { name: "Compare version 1" }));
    await waitFor(() =>
      expect(personaApi.diffPersonaVersion).toHaveBeenCalledWith("p-admin", 1, {
        scope: "system",
      }),
    );
    expect(document.querySelector('[data-as="text-diff-view"]')).not.toBeNull();
    await user.click(screen.getByRole("button", { name: "Restore version 1" }));
    const restoreDialog = await screen.findByRole("dialog", {
      name: "Restore version 1?",
    });
    expect(restoreDialog).toHaveTextContent(/discards any pending unpublished draft/i);
    await user.click(within(restoreDialog).getByRole("button", { name: "Cancel" }));
    expect(personaApi.restorePersonaVersion).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Restore version 1" }));
    const restoreDialog2 = await screen.findByRole("dialog", {
      name: "Restore version 1?",
    });
    await user.click(
      within(restoreDialog2).getByRole("button", { name: "Restore and publish" }),
    );
    await waitFor(() =>
      expect(personaApi.restorePersonaVersion).toHaveBeenCalledWith("p-admin", 1),
    );
    expect(
      await screen.findByText(/Version 1 restored and published/i),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Discard draft" }));
    const dialog = await screen.findByRole("dialog", {
      name: "Discard the unpublished draft?",
    });
    await user.type(
      within(dialog).getByLabelText("Type Instance coach to confirm"),
      "Instance coach",
    );
    await user.click(
      within(dialog).getByRole("button", { name: "Discard draft" }),
    );
    await waitFor(() =>
      expect(personaApi.discardAdminDraft).toHaveBeenCalledWith("p-admin"),
    );
  });

  it("opens a shared system persona read-only with no save or delete", async () => {
    const shared = detail({
      id: "p-shared",
      key: "career-general",
      scope: "system",
      name: "General guide",
      is_mine: false,
    });
    personaApi.fetchPersona.mockResolvedValue(shared);
    personaApi.fetchPersonas.mockResolvedValue([shared]);
    renderEditor("/settings/personas/p-shared");
    await screen.findByDisplayValue("General guide");

    expect(screen.getByLabelText("Name")).toBeDisabled();
    expect(screen.getByText("Read-only")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
  });

  it("round-trips deny and inherit tool rules unchanged", async () => {
    const user = userEvent.setup();
    personaApi.fetchPersona.mockResolvedValue(
      detail({
        tools: [
          {
            tool_key: "read_profile",
            mode: "allow",
            title: "Read your profile",
            group: "retrieval",
            risk_class: "read-only",
            available: true,
            entitled: true,
          },
          {
            tool_key: "web_search",
            mode: "deny",
            title: "Web search",
            group: "external",
            risk_class: "read-only",
            available: true,
            entitled: true,
          },
          {
            tool_key: "set_stage",
            mode: "inherit",
            title: "Move application stage",
            group: "action",
            risk_class: "state-changing",
            available: true,
            entitled: true,
          },
        ],
      }),
    );
    await loadEditor();

    const webGroup = screen.getByRole("radiogroup", {
      name: "Tool access for Web search",
    });
    expect(within(webGroup).getByRole("radio", { name: "Deny" })).toBeChecked();
    const stageGroup = screen.getByRole("radiogroup", {
      name: "Tool access for Move application stage",
    });
    expect(within(stageGroup).getByRole("radio", { name: "Inherit" })).toBeChecked();

    fireEvent.keyDown(window, { key: "s", ctrlKey: true });
    await waitFor(() => expect(personaApi.updatePersona).toHaveBeenCalledTimes(1));
    const [, firstBody] = personaApi.updatePersona.mock.calls[0] as [
      string,
      Record<string, unknown>,
    ];
    expect(firstBody.tool_rules).toEqual([
      { tool_key: "read_profile", mode: "allow" },
      { tool_key: "web_search", mode: "deny" },
      { tool_key: "set_stage", mode: "inherit" },
    ]);

    await user.click(within(stageGroup).getByRole("radio", { name: "Deny" }));
    fireEvent.keyDown(window, { key: "s", ctrlKey: true });
    await waitFor(() => expect(personaApi.updatePersona).toHaveBeenCalledTimes(2));
    const [, secondBody] = personaApi.updatePersona.mock.calls[1] as [
      string,
      Record<string, unknown>,
    ];
    expect(secondBody.tool_rules).toEqual([
      { tool_key: "read_profile", mode: "allow" },
      { tool_key: "web_search", mode: "deny" },
      { tool_key: "set_stage", mode: "deny" },
    ]);
  });

  it("blocks a cross-scope name collision after NFKC and casefold", async () => {
    const user = userEvent.setup();
    const mine = detail();
    const system = detail({
      id: "p-system",
      key: "career-general",
      scope: "system",
      status: "published",
      name: "Straße Guide",
      is_mine: false,
    });
    personaApi.fetchPersonas.mockResolvedValue([mine, system]);
    personaApi.fetchPersona.mockResolvedValue(mine);
    await loadEditor();

    const name = screen.getByLabelText("Name");
    await user.clear(name);
    await user.type(name, "STRASSE GUIDE");
    await user.click(screen.getByRole("button", { name: "Save" }));

    const alerts = screen
      .getAllByRole("alert")
      .map((node) => node.textContent)
      .join(" ");
    expect(alerts).toMatch(/already exists/);
    expect(personaApi.updatePersona).not.toHaveBeenCalled();
  });

  it("sends expected_revision 0 on the first admin draft save and reports a conflict", async () => {
    const user = userEvent.setup();
    useAuthStore.setState({ user: { is_admin: true } as never });
    const adminDetail = detail({
      id: "p-admin",
      scope: "system",
      name: "Instance coach",
      is_mine: false,
    });
    const conflict = Object.assign(new Error("conflict"), { name: "PersonaApiError" });
    personaApi.fetchAdminPersona.mockResolvedValue(adminDetail);
    personaApi.updateAdminPersona.mockRejectedValueOnce(conflict);
    personaApi.asPersonaApiError.mockImplementation((error: unknown) => {
      if (error === conflict) {
        return { status: 409, code: "draft_conflict", message: "The draft changed" };
      }
      return {
        status: 500,
        code: null,
        message: error instanceof Error ? error.message : String(error),
      };
    });
    renderAdminEditor();
    await screen.findByDisplayValue("Instance coach");

    await user.type(screen.getByLabelText("Name"), "!");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(personaApi.updateAdminPersona).toHaveBeenCalledTimes(1),
    );
    const [, body] = personaApi.updateAdminPersona.mock.calls[0] as [
      string,
      Record<string, unknown>,
    ];
    expect(body.expected_revision).toBe(0);
    expect(
      (await screen.findAllByText(/draft changed since you loaded/i)).length,
    ).toBeGreaterThan(0);
    expect(screen.getByLabelText("Name")).toHaveValue("Instance coach!");
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    expect(screen.getByTestId("persona-save-reason")).toHaveTextContent(
      /Reload the persona before saving again/i,
    );
    expect(
      screen.getByRole("button", { name: "Reload persona" }),
    ).toBeInTheDocument();
  });

  it("hides duplicate in the admin editor while a draft is pending", async () => {
    useAuthStore.setState({ user: { is_admin: true } as never });
    personaApi.fetchAdminPersona.mockResolvedValue(
      detail({
        id: "p-admin",
        scope: "system",
        name: "Instance coach",
        is_mine: false,
        has_draft: true,
        draft_revision: 3,
      }),
    );
    renderAdminEditor();
    await screen.findByDisplayValue("Instance coach");
    expect(
      screen.queryByRole("button", { name: "Duplicate" }),
    ).not.toBeInTheDocument();
  });

  it("renders identity/media-only publish diffs with every section", async () => {
    const user = userEvent.setup();
    useAuthStore.setState({ user: { is_admin: true } as never });
    personaApi.fetchAdminPersona.mockResolvedValue(
      detail({
        id: "p-admin",
        scope: "system",
        name: "Instance coach",
        is_mine: false,
        draft_revision: 7,
        has_draft: true,
      }),
    );
    personaApi.diffPersonaVersion.mockResolvedValue({
      diff_hash: "identity-hash",
      from_version: 1,
      to_version: 2,
      prompt_diff: "",
      identity_diff: [
        { key: "name", before: "Old name", after: "Instance coach" },
        { key: "avatar", before: null, after: { sha256: "abc123" } },
      ],
      locale_diff: [],
      tool_diff: [],
      skill_diff: [],
    });
    renderAdminEditor();
    await screen.findByDisplayValue("Instance coach");
    await user.click(screen.getByRole("button", { name: "Publish" }));

    const sections = await screen.findByTestId("persona-diff-sections");
    expect(within(sections).getByText("Identity & media")).toBeInTheDocument();
    expect(within(sections).getByText("Old name")).toBeInTheDocument();
    expect(within(sections).getByText("Avatar:")).toBeInTheDocument();
    expect(within(sections).getByText("Image attached")).toBeInTheDocument();
    expect(within(sections).getByText("No instruction changes.")).toBeInTheDocument();
    expect(within(sections).getByText("No locale changes.")).toBeInTheDocument();
    expect(within(sections).getByText("No tool changes.")).toBeInTheDocument();
    expect(within(sections).getByText("No skill changes.")).toBeInTheDocument();
  });

  it("disables manual skill activation with a localized explanation", async () => {
    const user = userEvent.setup();
    await loadEditor();
    expect(
      screen.getByText(/Manual activation isn’t supported yet/i),
    ).toBeInTheDocument();
    await user.click(
      screen.getByRole("combobox", { name: "Activation for Interview" }),
    );
    const manual = await screen.findByRole("option", {
      name: "Manual (not supported)",
    });
    expect(manual).toHaveAttribute("aria-disabled", "true");
  });

  it("requires the typed name before archiving in the editor", async () => {
    const user = userEvent.setup();
    useAuthStore.setState({ user: { is_admin: true } as never });
    personaApi.archivePersona.mockResolvedValue(
      detail({ id: "p-admin", status: "archived" }),
    );
    renderAdminEditor();
    await screen.findByDisplayValue("Instance coach");
    await user.click(screen.getByRole("button", { name: "Archive" }));
    const dialog = await screen.findByRole("dialog", { name: "Archive this persona?" });
    const confirm = within(dialog).getByRole("button", { name: "Archive" });
    expect(confirm).toBeDisabled();
    await user.type(
      within(dialog).getByLabelText("Type Instance coach to confirm"),
      "Instance coach",
    );
    expect(confirm).toBeEnabled();
    await user.click(confirm);
    await waitFor(() =>
      expect(personaApi.archivePersona).toHaveBeenCalledWith("p-admin"),
    );
  });

  it("preserves an API locale tag outside the six product locales", async () => {
    personaApi.fetchPersona.mockResolvedValue(
      detail({
        locales: [
          {
            id: "loc-pt",
            locale: "pt-BR",
            revision: 1,
            name: "Coach PT-BR",
            description: "Descrição",
            language_notes: "Notas",
            status: "published",
            source: "authored",
          },
        ],
      }),
    );
    await loadEditor();
    expect(screen.getByDisplayValue("Coach PT-BR")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "s", ctrlKey: true });
    await waitFor(() => expect(personaApi.updatePersona).toHaveBeenCalledTimes(1));
    const [, body] = personaApi.updatePersona.mock.calls[0] as [
      string,
      Record<string, unknown>,
    ];
    expect(body.locales).toEqual([
      {
        locale: "pt-BR",
        name: "Coach PT-BR",
        description: "Descrição",
        language_notes: "Notas",
      },
    ]);
  });

  it("adds a custom BCP-47 locale tag through the editor", async () => {
    const user = userEvent.setup();
    await loadEditor();
    const addRegion = screen.getByTestId("persona-locale-custom-add");
    const input = within(addRegion).getByLabelText("Custom locale tag");
    await user.type(input, "not a tag");
    expect(within(addRegion).getByRole("button", { name: "Add" })).toBeDisabled();
    await user.clear(input);
    await user.type(input, "zh-TW");
    await user.click(within(addRegion).getByRole("button", { name: "Add" }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(personaApi.updatePersona).toHaveBeenCalledTimes(1));
    const [, body] = personaApi.updatePersona.mock.calls[0] as [
      string,
      Record<string, unknown>,
    ];
    expect(body.locales).toEqual(
      expect.arrayContaining([
        expect.objectContaining({ locale: "zh-TW", name: "My coach" }),
      ]),
    );
  });

  it("keeps 44px touch targets, reduced-motion chevrons and legible meta text", async () => {
    await loadEditor();
    expect(
      screen.getByRole("button", { name: "Back to personas" }).className,
    ).toContain("max-sm:min-h-11");
    expect(
      screen.getByRole("button", { name: "Make default" }).className,
    ).toContain("max-sm:min-h-11");
    const toggle = screen.getByTestId("settings-section-locales-toggle");
    expect(toggle.querySelector("svg")?.getAttribute("class")).toContain(
      "motion-reduce:transition-none",
    );
    const previewHint = screen.getByText(/Sample values only/);
    expect(previewHint.className).not.toContain("text-[11px]");
  });

  it("uploads avatar media to the asset endpoint and saves asset references", async () => {
    const user = userEvent.setup();
    const assetId = "d".repeat(64);
    const full = `/api/v1/personas/media/${assetId}`;
    const thumb = `${full}/thumb`;
    personaApi.uploadPersonaMedia.mockResolvedValue({
      asset_id: assetId,
      kind: "avatar",
      url: full,
      thumb_url: thumb,
      width: 512,
      height: 512,
      bytes: 1234,
      content_type: "image/webp",
      sha256: assetId,
    });
    await loadEditor();

    const input = document.querySelector(
      '[data-as="persona-avatar-picker"] input[type="file"]',
    ) as HTMLInputElement;
    const pngBytes = Uint8Array.from(
      atob(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
      ),
      (char) => char.charCodeAt(0),
    );
    const file = new File([pngBytes], "avatar.png", { type: "image/png" });
    await user.upload(input, file);
    const dialog = await screen.findByRole("dialog", { name: "Crop image" });
    await user.click(within(dialog).getByRole("button", { name: "Use image" }));

    await waitFor(() =>
      expect(personaApi.uploadPersonaMedia).toHaveBeenCalledTimes(1),
    );
    expect(personaApi.uploadPersonaMedia.mock.calls[0]?.[1]).toBe("avatar");
    await waitFor(() =>
      expect(
        document.querySelector('[data-as="persona-avatar-preview"] img'),
      ).toHaveAttribute("src", full),
    );

    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(personaApi.updatePersona).toHaveBeenCalledTimes(1));
    const [, body] = personaApi.updatePersona.mock.calls[0] as [
      string,
      Record<string, unknown>,
    ];
    expect(body.avatar).toEqual({ asset_id: assetId, url: full });
    expect(JSON.stringify(body)).not.toContain("data_url");
    expect(JSON.stringify(body)).not.toContain("avatarUrl");
  });

  it("falls back to the client data_url encode path when media upload is unavailable", async () => {
    const user = userEvent.setup();
    const avatar =
      "data:image/webp;base64,UklGRh4AAABXRUJQVlA4TBEAAAAvAAAAAAfQ//73v/+BiOh/AAA=";
    const disabled = new Error("uploads disabled");
    personaApi.asPersonaApiError.mockImplementation((error: unknown) => {
      if (error === disabled) {
        return { status: 503, code: "media_upload_disabled", message: "Uploads disabled" };
      }
      if (error instanceof Error) {
        return { status: 500, code: null, message: error.message };
      }
      return { status: 500, code: null, message: String(error) };
    });
    personaApi.uploadPersonaMedia.mockRejectedValue(disabled);
    const originalImage = global.Image;
    const originalGetContext = HTMLCanvasElement.prototype.getContext;
    const originalToDataUrl = HTMLCanvasElement.prototype.toDataURL;
    class StubImage {
      naturalWidth = 1;
      naturalHeight = 1;
      width = 1;
      height = 1;
      onload: (() => void) | null = null;
      onerror: (() => void) | null = null;
      set src(_value: string) {
        Promise.resolve().then(() => this.onload?.());
      }
    }
    Object.defineProperty(global, "Image", {
      configurable: true,
      writable: true,
      value: StubImage,
    });
    Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
      configurable: true,
      writable: true,
      value: () => ({ drawImage: vi.fn() }),
    });
    Object.defineProperty(HTMLCanvasElement.prototype, "toDataURL", {
      configurable: true,
      writable: true,
      value: () => avatar,
    });
    try {
      await loadEditor();
      const input = document.querySelector(
        '[data-as="persona-avatar-picker"] input[type="file"]',
      ) as HTMLInputElement;
      const pngBytes = Uint8Array.from(
        atob(
          "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
        ),
        (char) => char.charCodeAt(0),
      );
      await user.upload(
        input,
        new File([pngBytes], "avatar.png", { type: "image/png" }),
      );
      const dialog = await screen.findByRole("dialog", { name: "Crop image" });
      await user.click(within(dialog).getByRole("button", { name: "Use image" }));

      await waitFor(() =>
        expect(personaApi.uploadPersonaMedia).toHaveBeenCalledTimes(1),
      );
      await waitFor(() =>
        expect(
          document.querySelector('[data-as="persona-avatar-preview"] img'),
        ).toHaveAttribute("src", avatar),
      );
      await user.click(screen.getByRole("button", { name: "Save" }));
      await waitFor(() => expect(personaApi.updatePersona).toHaveBeenCalledTimes(1));
      const [, body] = personaApi.updatePersona.mock.calls[0] as [
        string,
        Record<string, unknown>,
      ];
      expect(body.avatar).toEqual({ data_url: avatar });
    } finally {
      Object.defineProperty(global, "Image", {
        configurable: true,
        writable: true,
        value: originalImage,
      });
      Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
        configurable: true,
        writable: true,
        value: originalGetContext,
      });
      Object.defineProperty(HTMLCanvasElement.prototype, "toDataURL", {
        configurable: true,
        writable: true,
        value: originalToDataUrl,
      });
    }
  });

  it("surfaces validation and rate-limit upload errors without data_url fallback", async () => {
    const user = userEvent.setup();
    const rejected = new Error("upload rejected");
    personaApi.asPersonaApiError.mockImplementation((error: unknown) => {
      if (error === rejected) {
        return {
          status: 429,
          code: "rate_limited",
          message: "Too many persona writes; try again later",
        };
      }
      if (error instanceof Error) {
        return { status: 500, code: null, message: error.message };
      }
      return { status: 500, code: null, message: String(error) };
    });
    personaApi.uploadPersonaMedia.mockRejectedValue(rejected);
    const pngBytes = Uint8Array.from(
      atob(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
      ),
      (char) => char.charCodeAt(0),
    );
    await loadEditor();
    const input = document.querySelector(
      '[data-as="persona-avatar-picker"] input[type="file"]',
    ) as HTMLInputElement;
    await user.upload(
      input,
      new File([pngBytes], "avatar.png", { type: "image/png" }),
    );
    const dialog = await screen.findByRole("dialog", { name: "Crop image" });
    await user.click(within(dialog).getByRole("button", { name: "Use image" }));

    await waitFor(() =>
      expect(screen.getByTestId("persona-media-error")).toHaveTextContent(
        "Too many persona writes; try again later",
      ),
    );
    expect(
      document.querySelector('[data-as="persona-avatar-preview"] img'),
    ).toBeNull();
    expect(personaApi.updatePersona).not.toHaveBeenCalled();
  });

  it("round-trips saved asset avatar and tag references and clears on remove", async () => {
    const user = userEvent.setup();
    const assetId = "e".repeat(64);
    const full = `/api/v1/personas/media/${assetId}`;
    const saved = detail({
      avatar: { asset_id: assetId, url: full },
      tags: [{ label: "Career", icon: "🎯", asset_id: assetId, url: full }],
    });
    personaApi.fetchPersona.mockResolvedValue(saved);
    await loadEditor();
    expect(
      document.querySelector('[data-as="persona-avatar-preview"] img'),
    ).toHaveAttribute("src", full);

    await user.type(screen.getByLabelText("Name"), "!");
    fireEvent.keyDown(window, { key: "s", ctrlKey: true });
    await waitFor(() => expect(personaApi.updatePersona).toHaveBeenCalledTimes(1));
    const [, firstBody] = personaApi.updatePersona.mock.calls[0] as [
      string,
      Record<string, unknown>,
    ];
    expect(firstBody.avatar).toEqual({ asset_id: assetId, url: full });
    expect(firstBody.tags).toEqual([
      { label: "Career", icon: "🎯", asset_id: assetId, url: full },
    ]);

    await user.click(screen.getByRole("button", { name: "Remove" }));
    fireEvent.keyDown(window, { key: "s", ctrlKey: true });
    await waitFor(() => expect(personaApi.updatePersona).toHaveBeenCalledTimes(2));
    const [, secondBody] = personaApi.updatePersona.mock.calls[1] as [
      string,
      Record<string, unknown>,
    ];
    expect(secondBody.avatar).toBeNull();
  });

  it("shows the read-only identity subtitle, counters, source reset and context row", async () => {
    const user = userEvent.setup();
    await loadEditor();
    const identity = screen.getByTestId("settings-section-identity");
    expect(screen.getByTestId("persona-key")).toHaveTextContent("my-coach");
    expect(screen.getByTestId("persona-key")).toHaveTextContent("p-mine");
    expect(screen.queryByDisplayValue("my-coach")).not.toBeInTheDocument();
    expect(screen.getByTestId("persona-description-count")).toHaveTextContent(
      `${"Blunt interview practice.".length} / 120 characters`,
    );
    expect(within(identity).getByText("Source")).toBeInTheDocument();

    const description = screen.getByLabelText("Description");
    await user.type(description, "!");
    expect(screen.getByTestId("persona-description-count")).toHaveTextContent(
      `${"Blunt interview practice.!".length} / 120 characters`,
    );
    expect(within(identity).getByText("Custom")).toBeInTheDocument();
    await user.click(
      within(identity).getByRole("button", { name: "Reset to source" }),
    );
    expect(description).toHaveValue("Blunt interview practice.");
    expect(within(identity).getByText("Source")).toBeInTheDocument();

    const context = screen.getByTestId("persona-context-row");
    expect(context).toHaveTextContent(/configured chat model and task assignment/i);
    expect(within(context).getByRole("link", { name: /Open AI settings/i })).toHaveAttribute(
      "href",
      "/settings/ai",
    );
    expect(context.className).toContain("flex-wrap");
  });

  it("compares the unsaved draft with the current published version", async () => {
    const user = userEvent.setup();
    await loadEditor();
    await user.click(screen.getByRole("button", { name: "Compare revision" }));
    const panel = screen.getByTestId("persona-compare-panel");
    expect(panel).toHaveTextContent(
      "No changes compared to the current published version.",
    );

    const prompt = screen.getByRole("textbox", { name: "Instructions" });
    fireEvent.change(prompt, {
      target: { value: "You are a direct interview coach." },
    });
    await waitFor(() =>
      expect(
        screen.getByTestId("persona-compare-panel").querySelector('[data-as="text-diff-view"]'),
      ).not.toBeNull(),
    );
    expect(screen.getByTestId("persona-compare-panel")).toHaveTextContent(
      "Published version",
    );
    await user.click(screen.getByRole("button", { name: "Hide comparison" }));
    expect(screen.queryByTestId("persona-compare-panel")).not.toBeInTheDocument();
  });

  it("renders compact summary rows with values, +N overflow, keyboard toggles and hash deep links", async () => {
    const user = userEvent.setup();
    const translations = [
      { id: "loc-de", locale: "de", revision: 1, name: "Mein Coach", description: "Deutsch", language_notes: "", status: "published", source: "authored" },
      { id: "loc-fr", locale: "fr", revision: 1, name: "Coach FR", description: "Français", language_notes: "", status: "published", source: "authored" },
      { id: "loc-es", locale: "es", revision: 1, name: "Coach ES", description: "Español", language_notes: "", status: "published", source: "authored" },
    ];
    personaApi.fetchPersona.mockResolvedValue(
      detail({
        locales: translations,
        tools: [
          { tool_key: "read_profile", mode: "allow", title: "Read your profile", group: "retrieval", risk_class: "read-only", available: true, entitled: true },
          { tool_key: "web_search", mode: "deny", title: "Web search", group: "external", risk_class: "read-only", available: true, entitled: true },
          { tool_key: "set_stage", mode: "deny", title: "Move application stage", group: "action", risk_class: "state-changing", available: true, entitled: true },
        ],
      }),
    );
    await loadEditor();
    expect(screen.getByTestId("settings-section-tools-summary")).toHaveTextContent(
      "4 available",
    );
    expect(screen.getByTestId("settings-section-tool-rules-summary")).toHaveTextContent(
      /Read your profile, Web search \+1/,
    );
    expect(screen.getByTestId("settings-section-skills-summary")).toHaveTextContent(
      "1 enabled",
    );
    expect(screen.getByTestId("settings-section-generation-summary")).toHaveTextContent(
      "Default",
    );
    const localesToggle = screen.getByTestId("settings-section-locales-toggle");
    expect(screen.getByTestId("settings-section-locales-summary")).toHaveTextContent(
      /3 localized/,
    );
    expect(screen.getByTestId("settings-section-locales-summary")).toHaveTextContent(
      /\+1/,
    );
    expect(localesToggle).toHaveAttribute("aria-expanded", "false");
    localesToggle.focus();
    await user.keyboard("{Enter}");
    expect(localesToggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByTestId("settings-section-locales-body")).toBeInTheDocument();
    await user.keyboard(" ");
    expect(localesToggle).toHaveAttribute("aria-expanded", "false");
  });

  it("deep-links an expandable section hash, exposes ids and scrolls into view", async () => {
    const scrollSpy = vi.spyOn(Element.prototype, "scrollIntoView");
    try {
      renderEditor("/settings/personas/p-mine#locales");
      await screen.findByDisplayValue("My coach");
      const localesSection = screen.getByTestId("settings-section-locales");
      expect(localesSection).toHaveAttribute("id", "locales");
      expect(document.getElementById("locales")).toBe(localesSection);
      expect(document.getElementById("locales-anchor")).not.toBeNull();
      expect(document.getElementById("history")).not.toBeNull();
      expect(screen.getByTestId("settings-section-locales-toggle")).toHaveAttribute(
        "aria-expanded",
        "true",
      );
      await waitFor(() => expect(scrollSpy).toHaveBeenCalled());
      expect(scrollSpy.mock.contexts).toContain(localesSection);
      expect(scrollSpy).toHaveBeenCalledWith(
        expect.objectContaining({ block: "start" }),
      );
    } finally {
      scrollSpy.mockRestore();
    }
  });

  it("opens and scrolls on hashchange and keeps skills collapsible", async () => {
    const user = userEvent.setup();
    const scrollSpy = vi.spyOn(Element.prototype, "scrollIntoView");
    personaApi.fetchPersona.mockResolvedValue(
      detail({
        skills: [
          {
            skill_key: "interview",
            skill_version_id: null,
            activation: "off",
            variables: {},
            priority: 0,
            title: "Interview",
            available: true,
          },
        ],
      }),
    );
    try {
      await loadEditor();
      const skillsToggle = screen.getByTestId("settings-section-skills-toggle");
      expect(skillsToggle).toHaveAttribute("aria-expanded", "false");
      act(() => {
        window.location.hash = "#skills";
        window.dispatchEvent(new HashChangeEvent("hashchange"));
      });
      await waitFor(() =>
        expect(skillsToggle).toHaveAttribute("aria-expanded", "true"),
      );
      await waitFor(() => expect(scrollSpy).toHaveBeenCalled());
      expect(scrollSpy.mock.contexts).toContain(document.getElementById("skills"));
    } finally {
      await user.click(screen.getByTestId("settings-section-skills-toggle"));
      window.location.hash = "";
      window.dispatchEvent(new HashChangeEvent("hashchange"));
      scrollSpy.mockRestore();
    }
  });

  it("re-opens a collapsed section when its hash target rises again", async () => {
    const user = userEvent.setup();
    await loadEditor();
    const toolsToggle = screen.getByTestId("settings-section-tools-toggle");
    expect(toolsToggle).toHaveAttribute("aria-expanded", "true");
    await user.click(toolsToggle);
    expect(toolsToggle).toHaveAttribute("aria-expanded", "false");
    try {
      act(() => {
        window.location.hash = "#tools";
        window.dispatchEvent(new HashChangeEvent("hashchange"));
      });
      await waitFor(() =>
        expect(toolsToggle).toHaveAttribute("aria-expanded", "true"),
      );
    } finally {
      window.location.hash = "";
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    }
  });

  it("syncs section toggles to the route hash without dropping path or search", async () => {
    const user = userEvent.setup();
    function LocationProbe() {
      const location = useLocation();
      return (
        <span data-testid="route-location">
          {location.pathname}
          {location.search}
          {location.hash}
        </span>
      );
    }
    render(
      <MemoryRouter initialEntries={["/settings/personas/p-mine?view=compact"]}>
        <Routes>
          <Route
            path="/settings/personas/:id"
            element={
              <>
                <PersonaEditor scope="user" />
                <LocationProbe />
              </>
            }
          />
        </Routes>
      </MemoryRouter>,
    );
    await screen.findByDisplayValue("My coach");
    expect(screen.getByTestId("route-location")).toHaveTextContent(
      "/settings/personas/p-mine?view=compact",
    );
    const toggle = screen.getByTestId("settings-section-locales-toggle");
    await user.click(toggle);
    await waitFor(() =>
      expect(screen.getByTestId("route-location")).toHaveTextContent(
        "/settings/personas/p-mine?view=compact#locales",
      ),
    );
    await user.click(toggle);
    await waitFor(() =>
      expect(screen.getByTestId("route-location")).toHaveTextContent(
        "/settings/personas/p-mine?view=compact",
      ),
    );
  });

  it("previews and copies the contract persona-pack JSON validated by the vendored schema", async () => {
    const user = userEvent.setup();
    const assetId = "f".repeat(64);
    const full = `/api/v1/personas/media/${assetId}`;
    personaApi.fetchPersona.mockResolvedValue(
      detail({
        avatar: { asset_id: assetId, url: full },
        tags: [{ label: "Career", icon: "🎯", asset_id: assetId, url: full }],
      }),
    );
    const writeText = vi.fn().mockResolvedValue(undefined);
    const clipboardDescriptor = Object.getOwnPropertyDescriptor(navigator, "clipboard");
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    });
    try {
      await loadEditor();
      expect(screen.queryByTestId("persona-json-preview")).not.toBeInTheDocument();
      await user.click(screen.getByRole("button", { name: "Show" }));
      const preview = screen.getByTestId("persona-json-preview");
      const parsed = JSON.parse(preview.textContent ?? "{}") as {
        schema_version: number;
        kind: string;
        persona: Record<string, unknown>;
        version: Record<string, unknown>;
      };
      expect(personaPackSchemaErrors(parsed)).toEqual([]);
      expect(parsed.schema_version).toBe(1);
      expect(parsed.kind).toBe("persona-pack");
      expect(parsed).not.toHaveProperty("prompt_template");
      expect(parsed.persona).toMatchObject({
        key: "my-coach",
        name: "My coach",
        description: "Blunt interview practice.",
        scope: "user",
        tenant_ref: null,
        user_ref: "current-user",
        scope_ref: null,
        forked_from: null,
        copyable: true,
        status: "draft",
        created_by: null,
        archived_at: null,
        deleted_at: null,
        avatar: { asset_id: assetId, url: full },
        tags: [{ label: "Career", icon: "🎯", asset_id: assetId, url: full }],
      });
      for (const forbidden of ["id", "is_default", "expected_revision", "secrets"]) {
        expect(parsed.persona).not.toHaveProperty(forbidden);
      }
      expect(parsed.version).toMatchObject({
        version: 2,
        default_locale: "en",
        template_engine: "restricted",
        response_language: "auto",
        language_notes: "Keep answers short.",
        published_at: null,
        change_note: "",
      });
      expect(parsed.version.prompt_template).toContain("blunt interview coach");
      expect(parsed.version.content_hash).toMatch(/^[0-9a-f]{64}$/);
      expect(parsed.version.variables_schema).toMatchObject({
        "user.first_name": { type: "string", required: false, description: "" },
      });
      expect(parsed.version.generation).toEqual({
        temperature: 0.7,
        top_p: 1,
        max_tokens: 2048,
        stop: [],
      });
      expect(parsed.version.tool_rules).toEqual([
        { tool_key: "read_profile", mode: "allow" },
      ]);
      expect(parsed.version.skill_defaults).toEqual([
        {
          skill_key: "interview",
          skill_version_id: null,
          activation: "available",
          variables: { tone: "direct" },
          priority: 0,
        },
      ]);
      expect(parsed.version.locale_variants).toEqual([
        expect.objectContaining({
          locale: "de",
          revision: 1,
          name: "Mein Coach",
          description: "Direkte Übung.",
          status: "published",
          source: "authored",
          source_hash: expect.stringMatching(/^[0-9a-f]{64}$/),
          reviewed_by: null,
          reviewed_at: null,
        }),
      ]);

      await user.click(screen.getByRole("button", { name: "Copy" }));
      await waitFor(() =>
        expect(writeText).toHaveBeenCalledWith(JSON.stringify(parsed, null, 2)),
      );
      expect(screen.getByTestId("persona-json-copy-status")).toHaveTextContent(
        "Copied JSON to clipboard.",
      );
      await user.click(screen.getByRole("button", { name: "Hide" }));
      expect(screen.queryByTestId("persona-json-preview")).not.toBeInTheDocument();
    } finally {
      if (clipboardDescriptor) {
        Object.defineProperty(navigator, "clipboard", clipboardDescriptor);
      } else {
        delete (navigator as unknown as { clipboard?: unknown }).clipboard;
      }
    }
  });

  it("labels create save, disables it cleanly and explains submitting state", async () => {
    const user = userEvent.setup();
    renderEditor("/settings/personas/new");
    await screen.findByRole("heading", { name: "New persona" });
    const createSave = screen.getByRole("button", { name: "Save & Create" });
    expect(createSave).toBeDisabled();
    expect(screen.getByTestId("persona-save-reason")).toHaveTextContent(
      /No unsaved changes/i,
    );
    await user.type(screen.getByLabelText("Name"), "New coach");
    expect(createSave).toBeEnabled();
  });

  it("keeps the editor locked down while saving", async () => {
    const user = userEvent.setup();
    let resolveSave: ((value: unknown) => void) | null = null;
    personaApi.updatePersona.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveSave = resolve;
        }),
    );
    await loadEditor();
    await user.type(screen.getByLabelText("Name"), "!");
    await user.click(screen.getByRole("button", { name: "Save" }));
    const saveButton = screen.getByRole("button", { name: /Save|Saving/ });
    await waitFor(() => expect(saveButton).toBeDisabled());
    expect(screen.getByTestId("persona-save-reason")).toHaveTextContent(/Saving/i);
    resolveSave!(detail({ name: "My coach!" }));
    await waitFor(() =>
      expect(screen.getByTestId("persona-save-reason")).toHaveTextContent(
        /No unsaved changes/i,
      ),
    );
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("confirms leaving with a dirty draft", async () => {
    const user = userEvent.setup();
    await loadEditor();
    await user.type(screen.getByLabelText("Name"), "!");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    const dialog = await screen.findByRole("dialog", {
      name: "Discard unsaved changes?",
    });
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.getByLabelText("Name")).toHaveValue("My coach!");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    const dialog2 = await screen.findByRole("dialog", {
      name: "Discard unsaved changes?",
    });
    await user.click(within(dialog2).getByRole("button", { name: "Discard changes" }));
    expect(await screen.findByText("list")).toBeInTheDocument();
  });

  it("uses design tokens and 44px targets for the editor polish controls", async () => {
    await loadEditor();
    for (const name of [
      "Compare revision",
      "Show",
      "Copy",
      "Reset to source",
      "Back to personas",
      "Make default",
    ]) {
      const button = screen.queryByRole("button", { name });
      if (button) {
        expect(button.className).toContain("max-sm:min-h-11");
        expect(button.className).not.toMatch(/bg-white|text-black/);
      }
    }
    expect(screen.getByTestId("persona-context-row").className).toContain(
      "border-[var(--as-border)]",
    );
    expect(screen.getByTestId("persona-sticky-footer").className).toContain(
      "sticky",
    );
  });

  it("generates machine drafts in the target dialog without auto-saving", async () => {
    const user = userEvent.setup();
    personaApi.fetchPersonaBootstrap.mockResolvedValue({
      enabled: true,
      personas: [],
      default: null,
      pinned: null,
      tool_catalog: catalog(),
      unavailable_tools: [],
      localize_available: true,
      localize_disabled_reason: null,
    });
    personaApi.localizePersona.mockResolvedValue({
      localizations: [
        {
          locale: "fr",
          name: "Coach FR",
          description: "Français",
          language_notes: "Notes FR",
          source: "machine",
        },
      ],
    });
    await loadEditor();
    await user.click(screen.getByTestId("settings-section-locales-toggle"));
    const generateButton = screen.getByRole("button", {
      name: /Generate Deutsch with AI/i,
    });
    expect(generateButton).toBeEnabled();
    await user.click(generateButton);

    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent(/Only the source name, description, and language notes/i);
    await user.click(within(dialog).getByRole("checkbox", { name: /Deutsch/ }));
    await user.click(within(dialog).getByRole("checkbox", { name: /français/i }));
    await user.click(within(dialog).getByRole("button", { name: "Generate drafts" }));

    await waitFor(() =>
      expect(personaApi.localizePersona).toHaveBeenCalledWith({
        source_locale: "en",
        source: {
          name: "My coach",
          description: "Blunt interview practice.",
          language_notes: "Keep answers short.",
        },
        target_locales: ["fr"],
        persona_id: "p-mine",
      }),
    );
    await waitFor(() =>
      expect(screen.getByLabelText("Localized name")).toHaveValue("Coach FR"),
    );
    expect(screen.getByLabelText("Localized description")).toHaveValue("Français");
    expect(screen.getByTestId("persona-locale-ai-review")).toHaveTextContent(
      "AI-generated — review",
    );
    expect(personaApi.updatePersona).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();

    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(personaApi.updatePersona).toHaveBeenCalledTimes(1));
    const [, body] = personaApi.updatePersona.mock.calls[0] as [
      string,
      { locales: Array<Record<string, unknown>> },
    ];
    const fr = body.locales.find((row) => row.locale === "fr");
    const de = body.locales.find((row) => row.locale === "de");
    expect(fr).toMatchObject({ locale: "fr", name: "Coach FR", source: "machine" });
    expect(de).not.toHaveProperty("source");
  });

  it("requires explicit overwrite confirmation for an existing locale", async () => {
    const user = userEvent.setup();
    personaApi.fetchPersonaBootstrap.mockResolvedValue({
      enabled: true,
      personas: [],
      default: null,
      pinned: null,
      tool_catalog: catalog(),
      unavailable_tools: [],
      localize_available: true,
      localize_disabled_reason: null,
    });
    personaApi.localizePersona.mockResolvedValue({
      localizations: [
        {
          locale: "de",
          name: "Coach DE",
          description: "Deutsch",
          language_notes: "Hinweise",
          source: "machine",
        },
      ],
    });
    await loadEditor();
    await user.click(screen.getByTestId("settings-section-locales-toggle"));
    await user.click(
      screen.getByRole("button", { name: /Generate Deutsch with AI/i }),
    );
    const dialog = await screen.findByRole("dialog");
    const submit = within(dialog).getByRole("button", { name: "Generate drafts" });
    expect(submit).toBeDisabled();
    const ack = within(dialog).getByRole("checkbox", {
      name: /Replace the existing draft content for de/i,
    });
    await user.click(ack);
    expect(submit).toBeEnabled();
    await user.click(submit);

    await waitFor(() =>
      expect(personaApi.localizePersona).toHaveBeenCalledWith(
        expect.objectContaining({ target_locales: ["de"] }),
      ),
    );
    await waitFor(() =>
      expect(screen.getByLabelText("Localized name")).toHaveValue("Coach DE"),
    );
    expect(screen.getByLabelText("Name")).toHaveValue("My coach");
    expect(screen.getByLabelText("Description")).toHaveValue(
      "Blunt interview practice.",
    );
    expect(personaApi.updatePersona).not.toHaveBeenCalled();
  });

  it("uses the admin localize endpoint inside the instance editor", async () => {
    const user = userEvent.setup();
    useAuthStore.setState({ user: { is_admin: true } as never });
    personaApi.fetchPersonaBootstrap.mockResolvedValue({
      enabled: true,
      personas: [],
      default: null,
      pinned: null,
      tool_catalog: catalog(),
      unavailable_tools: [],
      localize_available: true,
      localize_disabled_reason: null,
    });
    personaApi.localizeAdminPersona.mockResolvedValue({
      localizations: [
        {
          locale: "de",
          name: "Coach DE",
          description: "Deutsch",
          language_notes: "",
          source: "machine",
        },
      ],
    });
    renderAdminEditor();
    await screen.findByDisplayValue("Instance coach");
    await user.click(screen.getByTestId("settings-section-locales-toggle"));
    await user.click(
      screen.getByRole("button", { name: /Generate Deutsch with AI/i }),
    );
    const dialog = await screen.findByRole("dialog");
    await user.click(
      within(dialog).getByRole("checkbox", {
        name: /Replace the existing draft content/i,
      }),
    );
    await user.click(within(dialog).getByRole("button", { name: "Generate drafts" }));
    await waitFor(() =>
      expect(personaApi.localizeAdminPersona).toHaveBeenCalledWith(
        expect.objectContaining({
          persona_id: "p-admin",
          target_locales: ["de"],
        }),
      ),
    );
    expect(personaApi.localizePersona).not.toHaveBeenCalled();
  });

  it("disables generate with an explanation when the flag is off", async () => {
    const user = userEvent.setup();
    await loadEditor();
    await user.click(screen.getByTestId("settings-section-locales-toggle"));
    expect(
      screen.getByRole("button", { name: /Generate Deutsch with AI/i }),
    ).toBeDisabled();
    expect(screen.getByText(/AI localization is turned off/i)).toBeInTheDocument();
  });

  it("disables generate with an explanation when the task is unassigned", async () => {
    const user = userEvent.setup();
    personaApi.fetchPersonaBootstrap.mockResolvedValue({
      enabled: true,
      personas: [],
      default: null,
      pinned: null,
      tool_catalog: catalog(),
      unavailable_tools: [],
      localize_available: false,
      localize_disabled_reason: "unassigned",
    });
    await loadEditor();
    await user.click(screen.getByTestId("settings-section-locales-toggle"));
    expect(
      screen.getByRole("button", { name: /Generate Deutsch with AI/i }),
    ).toBeDisabled();
    expect(screen.getByText(/no assigned model yet/i)).toBeInTheDocument();
  });

  it("shows per-locale errors, keeps partial results and retries", async () => {
    const user = userEvent.setup();
    personaApi.fetchPersonaBootstrap.mockResolvedValue({
      enabled: true,
      personas: [],
      default: null,
      pinned: null,
      tool_catalog: catalog(),
      unavailable_tools: [],
      localize_available: true,
      localize_disabled_reason: null,
    });
    personaApi.asPersonaApiError.mockImplementation((error: unknown) => {
      const record = error as {
        status?: number;
        code?: string | null;
        message?: string;
      };
      return {
        status: record.status ?? 500,
        code: record.code ?? null,
        message: record.message ?? String(error),
      };
    });
    let frAttempts = 0;
    personaApi.localizePersona.mockImplementation(
      async (payload: { target_locales: string[] }) => {
        const target = payload.target_locales[0];
        if (target === "fr") {
          frAttempts += 1;
          if (frAttempts === 1) {
            throw Object.assign(new Error("rate limited"), {
              status: 429,
              code: "localize_rate_limited",
            });
          }
        }
        if (target === "es") {
          return {
            localizations: [
              {
                locale: "es",
                name: "Coach ES",
                description: "Español",
                language_notes: "Notas",
                source: "machine",
              },
            ],
          };
        }
        return {
          localizations: [
            {
              locale: "fr",
              name: "Coach FR",
              description: "Français",
              language_notes: "Notes",
              source: "machine",
            },
          ],
        };
      },
    );
    await loadEditor();
    await user.click(screen.getByTestId("settings-section-locales-toggle"));
    await user.click(
      screen.getByRole("button", { name: /Generate Deutsch with AI/i }),
    );
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("checkbox", { name: /Deutsch/ }));
    await user.click(within(dialog).getByRole("checkbox", { name: /français/i }));
    await user.click(within(dialog).getByRole("checkbox", { name: /español/i }));
    await user.click(within(dialog).getByRole("button", { name: "Generate drafts" }));

    const errorAlert = await screen.findByTestId("persona-locale-generate-error-fr");
    expect(errorAlert).toHaveTextContent(
      /Too many localization requests\. Try again shortly\./i,
    );
    expect(screen.getByText(/Generated es\. Failed: fr\./i)).toBeInTheDocument();
    expect(screen.getByLabelText("Localized name")).toHaveValue("Coach ES");
    expect(personaApi.updatePersona).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Retry fr" }));
    await waitFor(() =>
      expect(personaApi.localizePersona).toHaveBeenCalledTimes(3),
    );
    await waitFor(() =>
      expect(screen.getByLabelText("Localized name")).toHaveValue("Coach FR"),
    );
    expect(
      screen.queryByTestId("persona-locale-generate-error-fr"),
    ).not.toBeInTheDocument();
  });

  it("keeps the generate dialog accessible", async () => {
    const user = userEvent.setup();
    personaApi.fetchPersonaBootstrap.mockResolvedValue({
      enabled: true,
      personas: [],
      default: null,
      pinned: null,
      tool_catalog: catalog(),
      unavailable_tools: [],
      localize_available: true,
      localize_disabled_reason: null,
    });
    await loadEditor();
    await user.click(screen.getByTestId("settings-section-locales-toggle"));
    await user.click(
      screen.getByRole("button", { name: /Generate Deutsch with AI/i }),
    );
    const dialog = await screen.findByRole("dialog");
    await expectNoA11yViolations(dialog);
  });

  it("requires acknowledgement for unreviewed machine locales before publishing", async () => {
    const user = userEvent.setup();
    useAuthStore.setState({ user: { is_admin: true } as never });
    const adminDetail = detail({
      id: "p-admin",
      scope: "system",
      name: "Instance coach",
      is_mine: false,
      draft_revision: 4,
      has_draft: true,
      locales: [
        {
          id: "loc-de",
          locale: "de",
          revision: 1,
          name: "Coach DE",
          description: "",
          language_notes: "",
          status: "draft",
          source: "machine",
          reviewed_at: null,
        },
      ],
    });
    personaApi.fetchAdminPersona.mockResolvedValue(adminDetail);
    personaApi.diffPersonaVersion.mockResolvedValue({
      diff_hash: "hash-machine",
      from_version: 1,
      to_version: 2,
      prompt_diff: "+ Be direct.",
      identity_diff: [],
      locale_diff: [],
      tool_diff: [],
      skill_diff: [],
    });
    personaApi.publishPersona.mockResolvedValue(
      detail({ id: "p-admin", scope: "system", status: "published" }),
    );
    renderAdminEditor();
    await screen.findByDisplayValue("Instance coach");
    await user.click(screen.getByRole("button", { name: "Publish" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Unreviewed AI-generated locales")).toBeInTheDocument();
    expect(
      within(dialog).getByText(/machine-generated locales have not been reviewed yet: de/i),
    ).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText("Change note"), "Ship locales");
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
        change_note: "Ship locales",
        confirm_diff_hash: "hash-machine",
        expected_revision: 4,
      }),
    );
  });

  it("has no axe violations with the editor and matrix open", async () => {
    await loadEditor();
    expect(document.querySelector('[data-as="tool-access-matrix"]')).not.toBeNull();
    await expectNoA11yViolations(screen.getByTestId("persona-editor"));
  });
});
