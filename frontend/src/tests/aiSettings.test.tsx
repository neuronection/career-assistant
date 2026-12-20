import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import { fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { AIConfig } from "@/pages/settings/AIConfig";
import { useAuthStore } from "@/stores/authStore";
import type { AIModel, AIProvider } from "@/api/ai";

vi.mock("@/api/ai", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/ai")>();
  return {
    ...actual,
    fetchConfigSummary: vi.fn(),
    fetchProviders: vi.fn(),
    fetchAssignments: vi.fn().mockResolvedValue([]),
    fetchModels: vi.fn().mockResolvedValue([]),
    fetchAllModels: vi.fn().mockResolvedValue([]),
    fetchExternalModels: vi.fn().mockResolvedValue([]),
    fetchTasks: vi.fn().mockResolvedValue([
      { value: "match_score", label: "match score" },
      { value: "text", label: "default (text models)", is_slot: true },
    ]),
    fetchProviderPresets: vi.fn().mockResolvedValue({}),
    setAssignment: vi.fn(),
    addModel: vi.fn(),
    updateModel: vi.fn(),
    deleteModel: vi.fn(),
    testConnection: vi.fn(),
    deleteProvider: vi.fn(),
    createProvider: vi.fn(),
    setupProviderPreset: vi.fn(),
  };
});

const mocked = vi.mocked(await import("@/api/ai"));

const provider: AIProvider = {
  id: "p1",
  name: "Org OpenAI",
  scope: "user",
  user_id: null,
  provider_type: "openai",
  api_base: "https://api.openai.com/v1",
  api_key: "***",
  is_active: true,
  is_local: false,
  country: "US",
  preset_key: "openai",
  is_mine: true,
  created_at: "2026-01-01T00:00:00Z",
};

const systemProvider: AIProvider = {
  ...provider,
  id: "sp1",
  name: "Instance OpenAI",
  scope: "system",
  user_id: null,
};

const presets = {
  openai: {
    name: "OpenAI",
    type: "openai",
    base_url: "https://api.openai.com/v1",
    local: false,
    fixed_base: false,
    key_url: "https://platform.openai.com/api-keys",
    steps: ["Create a key", "Paste it below"],
    curated_models: ["gpt-5.6-terra"],
    stt_model: null,
    embeddings_model: "text-embedding-3-small",
    decision_models: null,
    decision_default: null,
    provisional: null,
  },
  gemini: {
    name: "Google Gemini",
    type: "google",
    base_url: "https://generativelanguage.googleapis.com",
    local: false,
    fixed_base: true,
  },
  openrouter: {
    name: "OpenRouter",
    type: "openai_compatible",
    base_url: "https://openrouter.ai/api/v1",
    local: false,
    fixed_base: false,
    key_url: "https://openrouter.ai/settings/keys",
    steps: ["Create a key", "Paste it below"],
    curated_models: ["openrouter/auto"],
    stt_model: null,
    decision_models: [
      {
        id: "openrouter.jev-latest",
        name: "Jev via OpenRouter (latest)",
        transport: "systemone",
        caps: ["tool-dispatch", "boolean-gate", "choice", "score"],
        provisional: true,
      },
    ],
    decision_default: "openrouter.jev-latest",
    provisional: null,
  },
  ollama: {
    name: "Ollama (local)",
    type: "openai_compatible",
    base_url: "http://localhost:11434/v1",
    local: true,
    fixed_base: false,
  },
};

const model: AIModel = {
  id: "m1",
  provider_id: "p1",
  name: "GPT 4o Mini",
  model_name: "gpt-4o-mini",
  is_active: true,
  temperature: null,
  max_tokens: null,
  reasoning_effort: null,
  caps: ["text", "vision", "tools"],
};

function renderPage(
  initialEntries = ["/settings/ai"],
  scope: "user" | "system" = "user",
) {
  return render(
    <MemoryRouter initialEntries={initialEntries}>
      <AIConfig scope={scope} />
    </MemoryRouter>
  );
}

describe("AIConfig (settings > AI)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({
      
      user: { id: "1", email: "a@b.c", full_name: "", is_active: true, is_admin: true },
    });
    mocked.fetchConfigSummary.mockResolvedValue({
      can_manage_global: true,
      mock_allowed: true,
      tasks: [
        {
          task_type: "match_score",
          source: "system:match_score",
          provider_type: "openai",
          model_name: "gpt-4o-mini",
          api_base: "https://api.openai.com/v1",
        },
      ],
    });
    mocked.fetchProviders.mockResolvedValue([provider]);
    mocked.fetchAssignments.mockResolvedValue([]);
    mocked.fetchModels.mockResolvedValue([]);
    mocked.fetchAllModels.mockResolvedValue([]);
    mocked.fetchExternalModels.mockResolvedValue([]);
  });

  it("defaults to the providers tab and lists providers", async () => {
    renderPage();
    await waitFor(() =>
      expect(screen.getByRole("tab", { name: "Providers" })).toHaveAttribute(
        "aria-selected",
        "true"
      )
    );
    await waitFor(() => expect(screen.getByText("Org OpenAI")).toBeInTheDocument());
    expect(screen.queryByText("Global providers")).not.toBeInTheDocument();
    expect(screen.queryByText("Personal providers")).not.toBeInTheDocument();
  });

  it("models tab: fetches every provider's models and expands a provider card", async () => {
    renderPage(["/settings/ai?tab=models"]);
    await waitFor(() => expect(screen.getByTestId("models-tab")).toBeInTheDocument());
    await waitFor(() => expect(mocked.fetchModels).toHaveBeenCalledWith("p1"));
    fireEvent.click(screen.getByRole("button", { name: /Org OpenAI/ }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Add model" })).toBeInTheDocument());
  });

  it("models tab: adds a model from the provider catalog", async () => {
    mocked.fetchModels.mockResolvedValue([model]);
    mocked.fetchExternalModels.mockResolvedValue([
      { id: "gpt-4o-mini", name: "GPT 4o mini", owned_by: "openai" },
    ]);
    renderPage(["/settings/ai?tab=models"]);
    fireEvent.click(await screen.findByRole("button", { name: /Org OpenAI/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Add model" }));
    const dialog = await screen.findByRole("dialog");
    // step 1 — the LLM kind; the catalog pick infers the chat family
    fireEvent.click(within(dialog).getByRole("button", { name: "Text" }));
    fireEvent.keyDown(within(dialog).getByRole("combobox", { name: "Model" }), { key: "ArrowDown" });
    fireEvent.click(await screen.findByRole("option", { name: /gpt-4o-mini/ }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Add model" }));
    await waitFor(() =>
      expect(mocked.addModel).toHaveBeenCalledWith("p1", {
        name: "GPT 4o Mini",
        model_name: "gpt-4o-mini",
        temperature: null,
        max_tokens: null,
        reasoning_effort: null,
        caps: ["text", "vision", "tools"],
        decision_transport: null,
      }),
    );
  });

  it("models tab: edits a registered model — reasoning effort and token cap", async () => {
    mocked.fetchModels.mockResolvedValue([model]);
    mocked.updateModel.mockResolvedValue(model);
    renderPage(["/settings/ai?tab=models"]);
    fireEvent.click(await screen.findByRole("button", { name: /Org OpenAI/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Edit gpt-4o-mini" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Reasoning effort"), {
      target: { value: "high" },
    });
    fireEvent.change(within(dialog).getByLabelText("Max tokens"), {
      target: { value: "2048" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(mocked.updateModel).toHaveBeenCalledWith(
        "m1",
        expect.objectContaining({
          reasoning_effort: "high",
          max_tokens: 2048,
          caps: ["text", "vision", "tools"],
        }),
      ),
    );
  });

  it("models tab: supports manual model ids in the add modal", async () => {
    renderPage(["/settings/ai?tab=models"]);
    fireEvent.click(await screen.findByRole("button", { name: /Org OpenAI/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Add model" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Text" }));
    fireEvent.click(within(dialog).getByRole("button", { name: /manual/i }));
    const idInput = within(dialog).getByLabelText("Model");
    fireEvent.change(idInput, { target: { value: "custom-model" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add model" }));
    await waitFor(() =>
      expect(mocked.addModel).toHaveBeenCalledWith(
        "p1",
        expect.objectContaining({ name: "Custom Model", model_name: "custom-model" }),
      ),
    );
  });

  it("models tab: deletes a model through a confirm dialog", async () => {
    mocked.fetchModels.mockResolvedValue([model]);
    renderPage(["/settings/ai?tab=models"]);
    fireEvent.click(await screen.findByRole("button", { name: /Org OpenAI/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Remove gpt-4o-mini" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/Delete model gpt-4o-mini\?/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete model" }));
    await waitFor(() => expect(mocked.deleteModel).toHaveBeenCalledWith("m1"));
  });

  it("models tab: personal scope filters embedding models and hides the embeddings kind", async () => {
    mocked.fetchModels.mockResolvedValue([
      model,
      {
        ...model,
        id: "m-embed",
        name: "Embed",
        model_name: "text-embedding-3-small",
        caps: ["embeddings"],
      },
    ]);
    renderPage(["/settings/ai?tab=models"]);
    fireEvent.click(await screen.findByRole("button", { name: /Org OpenAI/ }));
    await waitFor(() => expect(screen.getByText("gpt-4o-mini")).toBeInTheDocument());
    expect(screen.queryByText("text-embedding-3-small")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Add model" }));
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByRole("button", { name: "Text" })).toBeInTheDocument();
    expect(within(dialog).queryByRole("button", { name: "Embeddings" })).not.toBeInTheDocument();
  });

  it("models tab: instance scope lists embedding models and offers the embeddings kind", async () => {
    mocked.fetchProviders.mockResolvedValue([systemProvider]);
    mocked.fetchModels.mockResolvedValue([
      {
        ...model,
        id: "m-embed",
        provider_id: "sp1",
        name: "Embed",
        model_name: "text-embedding-3-small",
        caps: ["embeddings"],
      },
    ]);
    renderPage(["/settings/ai-admin?tab=models"], "system");
    fireEvent.click(await screen.findByRole("button", { name: /Instance OpenAI/ }));
    await waitFor(() =>
      expect(screen.getByText("text-embedding-3-small")).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: "Add model" }));
    const dialog = await screen.findByRole("dialog");
    expect(
      await within(dialog).findByRole("button", { name: "Embeddings" }),
    ).toBeInTheDocument();
  });

  it("models tab: hides instance providers on the personal page", async () => {
    mocked.fetchProviders.mockResolvedValue([provider, systemProvider]);
    mocked.fetchModels.mockResolvedValue([model]);
    renderPage(["/settings/ai?tab=models"]);
    const userProvider = await screen.findByRole("button", { name: /Org OpenAI/ });
    expect(userProvider).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Instance OpenAI/ })).not.toBeInTheDocument();
    fireEvent.click(userProvider);
    await waitFor(() => expect(screen.getByText("gpt-4o-mini")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Add model" })).toBeInTheDocument();
  });

  it("providers tab: tests a connection through the first active model", async () => {
    const user = userEvent.setup();
    mocked.fetchAllModels.mockResolvedValue([
      // a decision model must be skipped — pinging it over
      // chat/completions 400s on mixed providers (e.g. OpenRouter)
      {
        ...model,
        id: "m2",
        model_name: "typesafe/jev-1.13",
        name: "Jev 1.13 via OpenRouter (pinned)",
        caps: ["decision"],
        decision_transport: "systemone",
        provider_name: "Org OpenAI",
        provider_scope: "user",
        provider_type: "openai",
      },
      { ...model, provider_name: "Org OpenAI", provider_scope: "user", provider_type: "openai" },
    ]);
    mocked.testConnection.mockResolvedValue({ ok: true, reply: "OK" });
    renderPage();
    await waitFor(() => expect(screen.getByText("Org OpenAI")).toBeInTheDocument());
    await waitFor(() =>
      expect(screen.getByText(/2 models/)).toBeInTheDocument(),
    );
    // a configured key is implied — the warning chip only appears when absent
    expect(screen.queryByTestId("provider-key-p1")).toBeNull();
    await user.click(
      screen.getByRole("button", { name: "Actions for Org OpenAI" }),
    );
    fireEvent.click(await screen.findByRole("menuitem", { name: "Test" }));
    await waitFor(() =>
      expect(mocked.testConnection).toHaveBeenCalledWith("p1", "m1"),
    );
    expect(await screen.findByText("Connected")).toBeInTheDocument();
  });

  it("providers tab: connection test is unavailable without a registered model", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("Org OpenAI")).toBeInTheDocument());
    expect(screen.getByText(/Register a model first/)).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: "Actions for Org OpenAI" }),
    );
    // no testable model → the Test action is omitted entirely
    expect(await screen.findByRole("menuitem", { name: "Edit" })).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: "Test" })).toBeNull();
  });

  it("providers tab: deletes a provider through a confirm dialog", async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(
      await screen.findByRole("button", { name: "Actions for Org OpenAI" }),
    );
    fireEvent.click(await screen.findByRole("menuitem", { name: "Delete" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Delete Org OpenAI?")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(mocked.deleteProvider).toHaveBeenCalledWith("p1"));
  });

  it("tasks tab: renders defaults-first, the Decision group and task rows", async () => {
    mocked.fetchTasks.mockResolvedValue([
      { value: "text", label: "default (text models)", is_slot: true },
      { value: "vision", label: "default (vision models)", is_slot: true },
      { value: "decision", label: "decision", requires: "decision" },
      { value: "decision_tool_dispatch", label: "decision tool dispatch", requires: "decision" },
      {
        value: "match_score",
        label: "match score",
        description: "Per-user job match score with rationale + prerequisites",
        requires: "text",
      },
    ]);
    mocked.fetchAllModels.mockResolvedValue([
      { ...model, provider_name: "Org OpenAI", provider_scope: "user", provider_type: "openai" },
    ]);
    mocked.fetchAssignments.mockResolvedValue([
      { id: "a1", task_type: "text", scope: "user", model_id: "m1", is_active: true },
    ]);
    renderPage(["/settings/ai?tab=tasks"]);
    await waitFor(() => expect(screen.getByText("Default models")).toBeInTheDocument());
    expect(screen.getByText("Decision kinds")).toBeInTheDocument();
    expect(screen.getByText("Default decision model")).toBeInTheDocument();
    expect(screen.getByText("Tool dispatch")).toBeInTheDocument();
    expect(await screen.findByRole("combobox", { name: "Text" })).toHaveTextContent("GPT 4o Mini");
    // ADR-0070: per-task overrides start collapsed behind Advanced.
    const advanced = screen.getByTestId("task-overrides-advanced") as HTMLDetailsElement;
    expect(advanced.open).toBe(false);
    fireEvent.click(screen.getByText("Advanced — per-task overrides"));
    expect(advanced.open).toBe(true);
    expect(screen.getByText("Job Match Scoring")).toBeInTheDocument();
    expect(
      screen.getByText("Per-user job match score with rationale + prerequisites")
    ).toBeInTheDocument();
    expect(screen.getAllByText(/Unassigned — inherits/).length).toBeGreaterThan(0);
    expect(mocked.fetchAllModels).toHaveBeenCalled();
  });

  it("tasks tab: the legacy default pseudo-task can never come back", async () => {
    mocked.fetchTasks.mockResolvedValue([
      { value: "text", label: "default (text models)", is_slot: true },
      { value: "match_score", label: "match score", requires: "text" },
    ]);
    mocked.fetchAllModels.mockResolvedValue([
      { ...model, provider_name: "Org OpenAI", provider_scope: "user", provider_type: "openai" },
    ]);
    renderPage(["/settings/ai?tab=tasks"]);
    await waitFor(() => expect(screen.getByText("Default models")).toBeInTheDocument());
    expect(screen.queryByText("Fallback model")).not.toBeInTheDocument();
    expect(screen.queryByText("All tasks")).not.toBeInTheDocument();
  });

  it("tasks tab: assigns a model to a task from its picker", async () => {
    mocked.fetchTasks.mockResolvedValue([
      { value: "text", label: "default (text models)", is_slot: true },
      { value: "match_score", label: "match score" },
    ]);
    mocked.fetchAllModels.mockResolvedValue([
      { ...model, provider_name: "Org OpenAI", provider_scope: "user", provider_type: "openai" },
    ]);
    mocked.setAssignment.mockResolvedValue({
      id: "a2",
      task_type: "match_score",
      scope: "user",
      model_id: "m1",
      is_active: true,
    });
    renderPage(["/settings/ai?tab=tasks"]);
    const picker = await screen.findByRole("combobox", { name: "Job Match Scoring" });
    fireEvent.keyDown(picker, { key: "ArrowDown" });
    fireEvent.click(await screen.findByRole("option", { name: /GPT 4o Mini/ }));
    await waitFor(() =>
      expect(mocked.setAssignment).toHaveBeenCalledWith("match_score", {
        scope: "user",
        model_id: "m1",
      }),
    );
  });

  it("tasks tab: hides the scope toggle for non-admins (personal only)", async () => {
    useAuthStore.setState({
      
      user: { id: "1", email: "a@b.c", full_name: "", is_active: true, is_admin: false },
    });
    mocked.fetchConfigSummary.mockResolvedValue({
      can_manage_global: false,
      mock_allowed: false,
      tasks: [],
    });
    renderPage(["/settings/ai?tab=tasks"]);
    await waitFor(() => expect(screen.getByText("Task Assignments")).toBeInTheDocument());
    expect(screen.queryByText("Global")).not.toBeInTheDocument();
    expect(screen.getByText("Personal")).toBeInTheDocument();
    await waitFor(() => expect(mocked.fetchAssignments).toHaveBeenCalledWith("user"));
  });

  it("tasks tab: explains an empty scope instead of silent empty pickers", async () => {
    mocked.fetchConfigSummary.mockResolvedValue({
      can_manage_global: true,
      mock_allowed: true,
      tasks: [],
    });
    mocked.fetchTasks.mockResolvedValue([{ value: "match_score", label: "match score" }]);
    mocked.fetchAllModels.mockResolvedValue([]);
    renderPage(["/settings/ai?tab=tasks"]);
    await waitFor(() => expect(screen.getByTestId("tasks-scope-empty")).toBeInTheDocument());
    expect(screen.getByText(/No models are registered in this scope/)).toBeInTheDocument();
  });

  it("tasks tab: shows an instance assignment as inherited, not unassigned", async () => {
    mocked.fetchConfigSummary.mockResolvedValue({
      can_manage_global: false,
      mock_allowed: false,
      tasks: [
        {
          task_type: "match_score",
          source: "system:match_score",
          provider_type: "openai",
          model_name: "gpt-4o-mini",
          api_base: "https://api.openai.com/v1",
        },
      ],
    });
    mocked.fetchTasks.mockResolvedValue([{ value: "match_score", label: "match score" }]);
    mocked.fetchAllModels.mockResolvedValue([]);
    renderPage(["/settings/ai?tab=tasks"]);
    expect(
      await screen.findByText("Inherited from instance: gpt-4o-mini")
    ).toBeInTheDocument();
    expect(screen.queryByTestId("tasks-scope-empty")).not.toBeInTheDocument();
    expect(screen.queryByText(/Unassigned — inherits/)).not.toBeInTheDocument();
  });

  it("tasks tab: requests personal tasks and omits system-only and embeddings rows", async () => {
    mocked.fetchTasks.mockResolvedValue([
      { value: "text", label: "default (text models)", is_slot: true, scope_policy: "user_overridable" },
      { value: "embeddings", label: "default (embedding models)", is_slot: true, scope_policy: "system_only" },
      { value: "chat", label: "chat", requires: "text", scope_policy: "user_overridable" },
      { value: "posting_map", label: "posting map", requires: "text", scope_policy: "system_only" },
      { value: "embed", label: "embed", requires: "embeddings", scope_policy: "system_only" },
    ]);
    mocked.fetchAllModels.mockResolvedValue([]);
    renderPage(["/settings/ai?tab=tasks"]);
    await waitFor(() => expect(mocked.fetchTasks).toHaveBeenCalledWith("user"));
    expect(await screen.findByText("Default models")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Advanced — per-task overrides"));
    expect(screen.getByText("Career Assistant Chat")).toBeInTheDocument();
    expect(screen.queryByText(/posting map/i)).not.toBeInTheDocument();
    expect(screen.queryByText("Embeddings")).not.toBeInTheDocument();
    expect(screen.queryByText("Embed")).not.toBeInTheDocument();
  });

  it("tasks tab: clears an assignment with the row button", async () => {
    mocked.fetchTasks.mockResolvedValue([
      { value: "text", label: "default (text models)", is_slot: true },
      { value: "match_score", label: "match score" },
    ]);
    mocked.fetchAllModels.mockResolvedValue([
      { ...model, provider_name: "Org OpenAI", provider_scope: "user", provider_type: "openai" },
    ]);
    mocked.fetchAssignments.mockResolvedValue([
      { id: "a2", task_type: "match_score", scope: "user", model_id: "m1", is_active: true },
    ]);
    renderPage(["/settings/ai?tab=tasks"]);
    fireEvent.click(await screen.findByRole("button", { name: "Clear assignment — Job Match Scoring" }));
    await waitFor(() =>
      expect(mocked.setAssignment).toHaveBeenCalledWith("match_score", {
        scope: "user",
        model_id: null,
      }),
    );
  });
});

describe("AIConfig (instance scope)", () => {
  it("renders the instance surface with only system providers", async () => {
    mocked.fetchProviders.mockResolvedValue([provider, systemProvider]);
    renderPage(["/settings/ai-admin"], "system");
    await waitFor(() =>
      expect(
        screen.getByRole("heading", { name: "Instance AI Configuration" })
      ).toBeInTheDocument()
    );
    expect(await screen.findByText("Instance OpenAI")).toBeInTheDocument();
    expect(screen.queryByText("Org OpenAI")).not.toBeInTheDocument();
    expect(screen.getByTestId("ai-config")).toHaveAttribute("data-scope", "system");
  });

  it("pins provider setup to the instance scope", async () => {
    mocked.fetchProviders.mockResolvedValue([]);
    mocked.createProvider.mockResolvedValue({
      ...systemProvider,
      id: "sp-new",
      name: "Instance Provider",
    });
    renderPage(["/settings/ai-admin"], "system");
    await screen.findByRole("heading", { name: "Instance AI Configuration" });
    fireEvent.click(screen.getByRole("button", { name: "Add provider" }));
    fireEvent.click(await screen.findByRole("button", { name: "Set up manually" }));
    fireEvent.change(await screen.findByLabelText("Name"), {
      target: { value: "Instance Provider" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save provider" }));
    await waitFor(() =>
      expect(mocked.createProvider).toHaveBeenCalledWith(
        expect.objectContaining({ name: "Instance Provider", scope: "system" })
      )
    );
  });

  it("links admins between the personal and instance surfaces", async () => {
    mocked.fetchProviders.mockResolvedValue([provider, systemProvider]);
    const personal = renderPage(["/settings/ai"]);
    const toInstance = await screen.findByRole("link", {
      name: "Instance AI Configuration",
    });
    expect(toInstance).toHaveAttribute("href", "/settings/ai-admin");
    personal.unmount();

    renderPage(["/settings/ai-admin"], "system");
    const toPersonal = await screen.findByRole("link", {
      name: "My AI Configuration",
    });
    expect(toPersonal).toHaveAttribute("href", "/settings/ai");
  });

  it("pins provider setup to the personal scope", async () => {
    mocked.fetchProviders.mockResolvedValue([]);
    mocked.createProvider.mockResolvedValue({
      ...provider,
      id: "p-new",
      name: "Personal Provider",
    });
    renderPage();
    await screen.findByRole("heading", { name: "My AI Configuration" });
    fireEvent.click(screen.getByRole("button", { name: "Add provider" }));
    fireEvent.click(await screen.findByRole("button", { name: "Set up manually" }));
    fireEvent.change(await screen.findByLabelText("Name"), {
      target: { value: "Personal Provider" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save provider" }));
    await waitFor(() =>
      expect(mocked.createProvider).toHaveBeenCalledWith(
        expect.objectContaining({ name: "Personal Provider", scope: "user" })
      )
    );
  });

  it("instance tasks tab lists system-only tasks and embeddings with a label", async () => {
    mocked.fetchTasks.mockResolvedValue([
      { value: "text", label: "default (text models)", is_slot: true, scope_policy: "user_overridable" },
      { value: "embeddings", label: "default (embedding models)", is_slot: true, scope_policy: "system_only" },
      { value: "posting_map", label: "posting map", requires: "text", scope_policy: "system_only" },
      { value: "chat", label: "chat", requires: "text", scope_policy: "user_overridable" },
    ]);
    mocked.fetchAllModels.mockResolvedValue([]);
    renderPage(["/settings/ai-admin?tab=tasks"], "system");
    await waitFor(() => expect(mocked.fetchTasks).toHaveBeenCalledWith("system"));
    expect(await screen.findByTestId("task-system-only-embeddings")).toHaveTextContent(
      "Instance only — cannot be overridden per user",
    );
    fireEvent.click(screen.getByText("Advanced — per-task overrides"));
    expect(screen.getByTestId("task-system-only-posting_map")).toBeInTheDocument();
    expect(screen.getByText("Career Assistant Chat")).toBeInTheDocument();
  });

  it("redirects a non-admin away from the instance surface", async () => {
    useAuthStore.setState({
      user: { id: "1", email: "a@b.c", full_name: "", is_active: true, is_admin: false },
    });
    mocked.fetchProviders.mockResolvedValue([systemProvider]);
    renderPage(["/settings/ai-admin"], "system");
    await waitFor(() =>
      expect(
        screen.queryByRole("heading", { name: "Instance AI Configuration" })
      ).not.toBeInTheDocument()
    );
  });
});

describe("AIConfig providers: preset catalog + hosting + country", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({
      
      user: { id: "1", email: "a@b.c", full_name: "", is_active: true, is_admin: true },
    });
    mocked.fetchConfigSummary.mockResolvedValue({
      can_manage_global: true,
      mock_allowed: true,
      tasks: [],
    });
    mocked.fetchProviders.mockResolvedValue([provider]);
    mocked.fetchAssignments.mockResolvedValue([]);
    mocked.fetchModels.mockResolvedValue([]);
    mocked.fetchAllModels.mockResolvedValue([]);
    mocked.fetchExternalModels.mockResolvedValue([]);
    mocked.fetchProviderPresets.mockResolvedValue(presets);
  });

  it("add provider opens the setup tiles (family assembly)", async () => {
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: /Add provider/i }));
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText("OpenAI")).toBeInTheDocument();
    expect(within(dialog).getByText("Google Gemini")).toBeInTheDocument();
    expect(within(dialog).getByText("Ollama (local)")).toBeInTheDocument();
    expect(within(dialog).getByText("Set up manually")).toBeInTheDocument();
  });

  it("setup: manual tile hands off to the full provider modal", async () => {
    mocked.createProvider.mockResolvedValue(provider);
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: /Add provider/i }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(await within(dialog).findByText("Set up manually"));
    const manualDialog = await screen.findByRole("dialog");
    const presetSelect = await within(manualDialog).findByLabelText("Provider");
    fireEvent.change(presetSelect, { target: { value: "ollama" } });
    expect(within(manualDialog).getByLabelText("Name")).toHaveValue("Ollama (local)");
    expect(within(manualDialog).getByLabelText("API base URL")).toHaveValue(
      "http://localhost:11434/v1"
    );
    fireEvent.click(within(manualDialog).getByRole("button", { name: "Save provider" }));
    await waitFor(() => expect(mocked.createProvider).toHaveBeenCalledTimes(1));
    expect(mocked.createProvider).toHaveBeenCalledWith(
      expect.objectContaining({ is_local: true, provider_type: "openai_compatible" })
    );
  });

  it("setup: guided form connects a preset and shows the success defaults", async () => {
    mocked.setupProviderPreset.mockResolvedValue({
      ok: true,
      provider,
      catalog_count: 3,
      curated_missed: false,
      assigned_chat_model: "gpt-5.6-terra",
      assigned_vision_model: null,
      assigned_stt_model: null,
      assigned_decision_slots: null,
    });
    mocked.fetchAllModels.mockResolvedValue([
      { ...model, provider_name: "Org OpenAI", provider_scope: "user", provider_type: "openai" },
    ]);
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: /Add provider/i }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(await within(dialog).findByText("OpenAI"));
    const keyInput = await within(dialog).findByLabelText(/API key/i);
    fireEvent.change(keyInput, { target: { value: "sk-live-key" } });
    fireEvent.click(within(dialog).getByRole("button", { name: /Set up automatically/i }));
    // connect is bind-less — the review step decides what registers/binds
    await waitFor(() =>
      expect(mocked.setupProviderPreset).toHaveBeenCalledWith("openai", {
        api_key: "sk-live-key",
        name: null,
        scope: "user",
        options: { bind_chat: false, bind_vision: false, bind_stt: false, bind_embeddings: false, bind_decision: false },
      })
    );
    // step 2 is explicit: the wizard header names it, and the assignment
    // rows carry now/fills context per task type
    expect(await within(dialog).findByText("Choose defaults")).toBeInTheDocument();
    expect(await within(dialog).findByText("Default assignments")).toBeInTheDocument();
    // terra serves both chat and vision — both rows name it
    expect(
      await within(dialog).findAllByText(/fills: gpt-5.6-terra/)
    ).toHaveLength(2);
    fireEvent.click(within(dialog).getByRole("button", { name: "Apply setup" }));
    await waitFor(() =>
      expect(mocked.setupProviderPreset).toHaveBeenCalledWith(
        "openai",
        expect.objectContaining({
          api_key: "sk-live-key",
          options: expect.objectContaining({ bind_chat: true, bind_decision: false }),
        })
      )
    );
    expect(await within(dialog).findByText(/is ready/)).toBeInTheDocument();
  });

  it("setup: personal review hides embeddings and never binds them", async () => {
    mocked.setupProviderPreset.mockResolvedValue({
      ok: true,
      provider,
      catalog_count: 2,
      curated_missed: false,
      assigned_chat_model: null,
      assigned_vision_model: null,
      assigned_stt_model: null,
      assigned_embeddings_model: null,
      assigned_decision_slots: null,
    });
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: /Add provider/i }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(await within(dialog).findByText("OpenAI"));
    fireEvent.change(await within(dialog).findByLabelText(/API key/i), {
      target: { value: "sk-live-key" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: /Set up automatically/i }));
    expect(await within(dialog).findByText("Default assignments")).toBeInTheDocument();
    expect(within(dialog).queryByText("Embeddings")).not.toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Apply setup" }));
    await waitFor(() =>
      expect(mocked.setupProviderPreset).toHaveBeenLastCalledWith(
        "openai",
        expect.objectContaining({
          scope: "user",
          options: expect.objectContaining({ bind_embeddings: false }),
        }),
      ),
    );
  });

  it("setup: instance review pins the system scope and offers embeddings", async () => {
    mocked.fetchProviders.mockResolvedValue([systemProvider]);
    mocked.setupProviderPreset.mockResolvedValue({
      ok: true,
      provider: { ...systemProvider, preset_key: "openai" },
      catalog_count: 2,
      curated_missed: false,
      assigned_chat_model: null,
      assigned_vision_model: null,
      assigned_stt_model: null,
      assigned_embeddings_model: "text-embedding-3-small",
      assigned_decision_slots: null,
    });
    renderPage(["/settings/ai-admin"], "system");
    fireEvent.click(await screen.findByRole("button", { name: /Add provider/i }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(await within(dialog).findByText("OpenAI"));
    fireEvent.change(await within(dialog).findByLabelText(/API key/i), {
      target: { value: "sk-live-key" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: /Set up automatically/i }));
    await waitFor(() =>
      expect(mocked.setupProviderPreset).toHaveBeenCalledWith(
        "openai",
        expect.objectContaining({
          scope: "system",
          options: expect.objectContaining({ bind_embeddings: false }),
        }),
      ),
    );
    expect(await within(dialog).findByText("Embeddings")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Apply setup" }));
    await waitFor(() =>
      expect(mocked.setupProviderPreset).toHaveBeenLastCalledWith(
        "openai",
        expect.objectContaining({
          scope: "system",
          options: expect.objectContaining({ bind_embeddings: true }),
        }),
      ),
    );
  });

  it("setup: review offers the decision default for decision-capable presets", async () => {
    mocked.setupProviderPreset.mockResolvedValue({
      ok: true,
      provider: { ...provider, preset_key: "openrouter" },
      catalog_count: 4,
      curated_missed: false,
      assigned_chat_model: null,
      assigned_vision_model: null,
      assigned_stt_model: null,
      assigned_decision_slots: null,
    });
    // decision specs ride the preset (openrouter) and register at connect —
    // they must surface in the done panel's default-decision picker
    mocked.fetchAllModels.mockResolvedValue([
      {
        ...model,
        model_name: "openrouter/auto",
        name: "Auto (best match)",
        provider_name: "OpenRouter",
        provider_scope: "user",
        provider_type: "openai_compatible",
      },
      {
        ...model,
        id: "m2",
        model_name: "typesafe/jev-1.13",
        name: "Jev 1.13 via OpenRouter (pinned)",
        caps: ["decision"],
        decision_transport: "systemone",
        provider_name: "OpenRouter",
        provider_scope: "user",
        provider_type: "openai_compatible",
      },
    ]);
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: /Add provider/i }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(await within(dialog).findByText("OpenRouter"));
    const keyInput = await within(dialog).findByLabelText(/API key/i);
    fireEvent.change(keyInput, { target: { value: "sk-or-v1-key" } });
    fireEvent.click(within(dialog).getByRole("button", { name: /Set up automatically/i }));
    // review: the decision default row names the model it would bind
    // (openrouter declares decision models; the Jev card never rides the
    // curated list, so the sub-line is where it must surface)
    expect(await within(dialog).findByText("Default decision model")).toBeInTheDocument();
    expect(
      (await within(dialog).findAllByText(/fills: Jev via OpenRouter \(latest\)/)).length
    ).toBeGreaterThan(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Apply setup" }));
    await waitFor(() =>
      expect(mocked.setupProviderPreset).toHaveBeenLastCalledWith(
        "openrouter",
        expect.objectContaining({
          options: expect.objectContaining({ bind_decision: true }),
        })
      )
    );
    // done: the registered decision model feeds the default-decision picker
    expect(await within(dialog).findByText("Default decision model")).toBeInTheDocument();
  });

  it("setup: classified failure renders the vendor hint, not a stack trace", async () => {
    mocked.setupProviderPreset.mockRejectedValue({
      response: {
        data: {
          detail: {
            code: "invalid_key",
            suspected_vendor: "openrouter",
            detail: "401 Incorrect API key",
          },
        },
      },
    });
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: /Add provider/i }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(await within(dialog).findByText("OpenAI"));
    const keyInput = await within(dialog).findByLabelText(/API key/i);
    fireEvent.change(keyInput, { target: { value: "sk-or-v1-wrong" } });
    fireEvent.click(within(dialog).getByRole("button", { name: /Set up automatically/i }));
    expect(
      await screen.findByText(/looks like a[n]? openrouter key/i)
    ).toBeInTheDocument();
  });

  it("setup: re-run dialog emits the five-bind body (append semantics)", async () => {
    mocked.setupProviderPreset.mockResolvedValue({
      ok: true,
      provider: { ...provider, preset_key: "openrouter" },
      catalog_count: 2,
      curated_missed: false,
      assigned_chat_model: null,
      assigned_vision_model: null,
      assigned_stt_model: null,
      assigned_decision_slots: null,
    });
    mocked.fetchProviderPresets.mockResolvedValue(presets);
    mocked.fetchProviders.mockResolvedValue([{ ...provider, preset_key: "openrouter" }]);
    renderPage();
    const user = userEvent.setup();
    await user.click(
      await screen.findByRole("button", { name: "Actions for Org OpenAI" }),
    );
    fireEvent.click(await screen.findByRole("menuitem", { name: "Set up automatically" }));
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText(/stored key/i)).toBeInTheDocument();
    expect(within(dialog).getByText("Set the default decision model")).toBeInTheDocument();
    expect(
      within(dialog).queryByText("Fill the embeddings default if empty"),
    ).not.toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Apply setup" }));
    await waitFor(() =>
      expect(mocked.setupProviderPreset).toHaveBeenCalledWith(
        "openrouter",
        expect.objectContaining({
          api_key: null,
          scope: "user",
          options: expect.objectContaining({
            bind_chat: true,
            bind_vision: true,
            bind_stt: true,
            bind_embeddings: false,
            bind_decision: true,
          }),
        })
      )
    );
  });

  it("setup: instance re-run offers the embeddings default switch", async () => {
    mocked.setupProviderPreset.mockResolvedValue({
      ok: true,
      provider: { ...systemProvider, preset_key: "openai" },
      catalog_count: 2,
      curated_missed: false,
      assigned_chat_model: null,
      assigned_vision_model: null,
      assigned_stt_model: null,
      assigned_embeddings_model: "text-embedding-3-small",
      assigned_decision_slots: null,
    });
    mocked.fetchProviderPresets.mockResolvedValue(presets);
    mocked.fetchProviders.mockResolvedValue([{ ...systemProvider, preset_key: "openai" }]);
    renderPage(["/settings/ai-admin"], "system");
    const user = userEvent.setup();
    await user.click(
      await screen.findByRole("button", { name: "Actions for Instance OpenAI" }),
    );
    fireEvent.click(await screen.findByRole("menuitem", { name: "Set up automatically" }));
    const dialog = await screen.findByRole("dialog");
    expect(
      await within(dialog).findByText("Fill the embeddings default if empty"),
    ).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Apply setup" }));
    await waitFor(() =>
      expect(mocked.setupProviderPreset).toHaveBeenCalledWith(
        "openai",
        expect.objectContaining({
          scope: "system",
          options: expect.objectContaining({ bind_embeddings: true }),
        }),
      ),
    );
  });

  it("setup: presets without decision models still send the five-bind body", async () => {
    mocked.setupProviderPreset.mockResolvedValue({
      ok: true,
      provider,
      catalog_count: 2,
      curated_missed: false,
      assigned_chat_model: null,
      assigned_vision_model: null,
      assigned_stt_model: null,
      assigned_decision_slots: null,
    });
    mocked.fetchProviderPresets.mockResolvedValue(presets);
    renderPage();
    const secondUser = userEvent.setup();
    await secondUser.click(
      await screen.findByRole("button", { name: "Actions for Org OpenAI" }),
    );
    fireEvent.click(await screen.findByRole("menuitem", { name: "Set up automatically" }));
    const dialog = await screen.findByRole("dialog");
    await waitFor(() => within(dialog).getByRole("button", { name: "Apply setup" }));
    expect(within(dialog).queryByText("Set the default decision model")).not.toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Apply setup" }));
    await waitFor(() =>
      expect(mocked.setupProviderPreset).toHaveBeenCalledWith(
        "openai",
        expect.objectContaining({
          options: expect.objectContaining({ bind_decision: false }),
        })
      )
    );
  });

  it("shows hosting and country badges on provider cards", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("Org OpenAI")).toBeInTheDocument());
    expect(screen.getByTestId("provider-hosting-p1")).toHaveTextContent("cloud");
    expect(screen.getByTestId("provider-country-p1")).toHaveTextContent("🇺🇸 US");
  });
});

describe("AIConfig models: native Gemini catalog", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({
      
      user: { id: "1", email: "a@b.c", full_name: "", is_active: true, is_admin: true },
    });
    mocked.fetchConfigSummary.mockResolvedValue({
      can_manage_global: true,
      mock_allowed: true,
      tasks: [],
    });
    mocked.fetchProviders.mockResolvedValue([
      { ...provider, id: "p-g", name: "Native Gemini", provider_type: "google" as const },
    ]);
    mocked.fetchAssignments.mockResolvedValue([]);
    mocked.fetchModels.mockResolvedValue([]);
    mocked.fetchAllModels.mockResolvedValue([]);
    mocked.fetchExternalModels.mockResolvedValue([
      { id: "gemini-2.5-flash", name: "gemini-2.5-flash", owned_by: "google" },
    ]);
  });

  it("native google providers get the live catalog picker, not the manual hint", async () => {
    renderPage(["/settings/ai?tab=models"]);
    fireEvent.click(await screen.findByRole("button", { name: /Native Gemini/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Add model" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Text" })
    );
    await waitFor(() =>
      expect(mocked.fetchExternalModels).toHaveBeenCalledWith("p-g")
    );
    fireEvent.keyDown(
      await screen.findByRole("combobox", { name: "Model" }),
      { key: "ArrowDown" }
    );
    expect(
      await screen.findByRole("option", { name: /gemini-2\.5-flash/ })
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/doesn't expose a model catalog/i)
    ).not.toBeInTheDocument();
  });
});
