import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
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
  archivePersona: vi.fn(),
  createAdminPersona: vi.fn(),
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
    icon: "bot",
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
    locales: [],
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
      }),
    );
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
});
