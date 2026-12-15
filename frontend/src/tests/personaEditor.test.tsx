import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import { PersonaEditor } from "@/components/settings/personas/PersonaEditor";
import { useAuthStore } from "@/stores/authStore";
import { expectNoA11yViolations } from "@/tests/a11y";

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
}));

vi.mock("@/api/personas", () => ({
  ...personaApi,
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
    icon: "bot",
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

    expect(screen.getByText("Localized versions")).toBeInTheDocument();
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
    expect(save).toBeEnabled();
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
    await user.click(screen.getByRole("button", { name: "Save" }));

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

  it("admin locale review state and source-language select move into the locale editor", async () => {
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
          status: "needs-review",
          source: "machine",
          reviewed_at: null,
        },
      ],
    });
    personaApi.fetchAdminPersona.mockResolvedValue(adminDetail);
    personaApi.reviewAdminLocale.mockResolvedValue({
      ...adminDetail.locales![0],
      status: "published",
      reviewed_at: "2026-12-15T10:00:00Z",
    });
    personaApi.updateAdminPersona.mockResolvedValue(
      detail({ ...adminDetail, default_locale: "de" }),
    );
    renderAdminEditor();
    await screen.findByDisplayValue("Instance coach");
    await user.click(
      screen.getByRole("button", { name: "Localized versions" }),
    );

    expect(screen.getByText("Machine")).toBeInTheDocument();
    expect(screen.getByText("Needs review")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Mark reviewed" }));
    await waitFor(() =>
      expect(personaApi.reviewAdminLocale).toHaveBeenCalledWith("p-admin", "de", true),
    );
    expect(await screen.findByText("Reviewed")).toBeInTheDocument();

    await user.click(screen.getByRole("combobox", { name: "English" }));
    await user.click(await screen.findByRole("option", { name: /Deutsch/ }));
    await user.type(screen.getByLabelText("Name"), "!");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(personaApi.updateAdminPersona).toHaveBeenCalledTimes(1),
    );
    const [, body] = personaApi.updateAdminPersona.mock.calls[0] as [
      string,
      Record<string, unknown>,
    ];
    expect(body.default_locale).toBe("de");
    expect(body.expected_revision).toBe(5);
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
      expect(personaApi.diffPersonaVersion).toHaveBeenCalledWith("p-admin", 1),
    );
    expect(document.querySelector('[data-as="text-diff-view"]')).not.toBeNull();
    await user.click(screen.getByRole("button", { name: "Restore version 1" }));
    await waitFor(() =>
      expect(personaApi.restorePersonaVersion).toHaveBeenCalledWith("p-admin", 1),
    );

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

  it("has no axe violations with the editor and matrix open", async () => {
    await loadEditor();
    expect(document.querySelector('[data-as="tool-access-matrix"]')).not.toBeNull();
    await expectNoA11yViolations(screen.getByTestId("persona-editor"));
  });
});
