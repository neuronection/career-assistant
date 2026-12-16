import { afterAll, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import type { AxiosAdapter, AxiosResponse, InternalAxiosRequestConfig } from "axios";

import { api } from "@/api/client";
import { PersonaEditor } from "@/components/settings/personas/PersonaEditor";
import { useAuthStore } from "@/stores/authStore";

type CapturedRequest = {
  method: string;
  path: string;
  body: Record<string, unknown> | null;
};

const AVATAR =
  "data:image/webp;base64,UklGRh4AAABXRUJQVlA4TREAAAAvAAAAAAfQ//73v/+BiOh/AAA=";

const USER_ID = "11111111-1111-1111-1111-111111111111";
const ADMIN_ID = "22222222-2222-2222-2222-222222222222";

function version(overrides: Record<string, unknown> = {}) {
  return {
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
    published_at: "2026-12-01T10:00:00Z",
    created_at: "2026-12-01T10:00:00Z",
    ...overrides,
  };
}

function personaOut(overrides: Record<string, unknown> = {}) {
  return {
    id: USER_ID,
    key: "my-coach",
    scope: "user",
    name: "My coach",
    description: "Blunt interview practice.",
    icon: "sparkles",
    accent: "ai",
    avatar: { data_url: AVATAR },
    tags: [{ label: "Interview", icon: "🎯" }],
    status: "published",
    copyable: true,
    forked_from_id: null,
    current_version_id: "v2",
    is_default: false,
    default_locked: false,
    has_draft: false,
    draft_revision: null,
    is_mine: true,
    dropped_tool_keys: [],
    created_at: "2026-12-01T10:00:00Z",
    updated_at: "2026-12-01T10:00:00Z",
    ...overrides,
  };
}

function userDetail(overrides: Record<string, unknown> = {}) {
  const v1 = version({
    id: "v1",
    version: 1,
    prompt_template: "Old prompt.",
    published_at: "2026-11-01T10:00:00Z",
  });
  const v2 = version();
  return {
    ...personaOut({ id: USER_ID, ...overrides }),
    current_version: v2,
    versions: [v1, v2],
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
    skills: [],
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
        source_hash: "sha",
        reviewed_by: null,
        reviewed_at: null,
      },
      {
        id: "loc-pt",
        locale: "pt-BR",
        revision: 1,
        name: "Coach PT",
        description: "Descrição.",
        language_notes: "",
        status: "published",
        source: "authored",
        source_hash: "sha2",
        reviewed_by: null,
        reviewed_at: null,
      },
    ],
  };
}

function adminDetail(overrides: Record<string, unknown> = {}) {
  return {
    ...personaOut({
      id: ADMIN_ID,
      key: "career-general",
      scope: "system",
      name: "Instance contract",
      is_mine: false,
      has_draft: true,
      draft_revision: 2,
      ...overrides,
    }),
    current_version: version(),
    versions: [version({ id: "v1", version: 1 }), version()],
    tools: [
      {
        tool_key: "web_search",
        mode: "deny",
        title: "Web search",
        group: "external",
        risk_class: "read-only",
        available: true,
        entitled: true,
      },
    ],
    skills: [],
    locales: [
      {
        id: "loc-de",
        locale: "de",
        revision: 1,
        name: "Basis",
        description: "",
        language_notes: "",
        status: "draft",
        source: "machine",
        source_hash: "sha",
        reviewed_by: null,
        reviewed_at: null,
      },
    ],
  };
}

const DIFF = {
  from_version: 1,
  to_version: 2,
  prompt_diff: "+ Be direct.",
  identity_diff: [],
  locale_diff: [],
  tool_diff: [],
  skill_diff: [],
  diff_hash: "diff-hash",
};

let captured: CapturedRequest[] = [];
let currentUser: Record<string, unknown> = userDetail();
let currentAdmin: Record<string, unknown> = adminDetail();
let originalAdapter: typeof api.defaults.adapter;

function requestPath(config: InternalAxiosRequestConfig): string {
  const raw = String(config.url ?? "");
  if (raw.startsWith("http")) {
    return new URL(raw).pathname.replace(/^\/api\/v1/, "");
  }
  return raw.startsWith("/api/v1") ? raw.slice("/api/v1".length) : raw;
}

function respond<T>(
  config: InternalAxiosRequestConfig,
  data: T,
  status = 200,
): AxiosResponse<T> {
  return {
    data,
    status,
    statusText: "OK",
    headers: {},
    config,
  };
}

beforeAll(() => {
  originalAdapter = api.defaults.adapter;
  const adapter: AxiosAdapter = async (config) => {
    const method = (config.method ?? "get").toUpperCase();
    const path = requestPath(config);
    const rawBody = config.data;
    const body =
      typeof rawBody === "string" && rawBody.length > 0
        ? (JSON.parse(rawBody) as Record<string, unknown>)
        : rawBody && typeof rawBody === "object"
          ? (rawBody as Record<string, unknown>)
          : null;
    captured.push({ method, path, body });

    if (path === "/profiles" && method === "GET") {
      return respond(config, [{ id: "profile-1", is_default: true }]);
    }
    if (path === "/tools/skills" && method === "GET") return respond(config, []);
    if (path === "/personas/bootstrap" && method === "GET") {
      return respond(config, {
        enabled: true,
        personas: [personaOut()],
        default: null,
        pinned: null,
        tool_catalog: [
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
        ],
        unavailable_tools: [],
      });
    }
    if (path === "/personas/default" && method === "GET") {
      return respond(config, { persona_id: null, scope: null, locked: false });
    }
    if (path === "/personas/media" && method === "POST") {
      const assetId = "a".repeat(64);
      return respond(
        config,
        {
          asset_id: assetId,
          kind: config.params?.kind === "tag" ? "tag" : "avatar",
          url: `/api/v1/personas/media/${assetId}`,
          thumb_url: `/api/v1/personas/media/${assetId}/thumb`,
          width: 512,
          height: 512,
          bytes: 1234,
          content_type: "image/webp",
          sha256: assetId,
        },
        201,
      );
    }
    if (path === "/personas" && method === "GET") return respond(config, [personaOut()]);
    if (path === "/personas" && method === "POST") {
      const created = userDetail({
        id: "33333333-3333-3333-3333-333333333333",
        name: String(body?.name ?? "Created"),
        description: String(body?.description ?? ""),
        avatar: body?.avatar ?? null,
        tags: body?.tags ?? [],
      });
      currentUser = created;
      return respond(config, created, 201);
    }
    if (
      method === "GET" &&
      path.startsWith("/personas/") &&
      path.split("/").length === 3
    ) {
      return respond(config, currentUser);
    }
    if (path === `/personas/${USER_ID}` && method === "PATCH") {
      currentUser = {
        ...currentUser,
        name: String(body?.name ?? currentUser.name),
        description: String(body?.description ?? currentUser.description),
        avatar: body?.avatar ?? currentUser.avatar,
        tags: body?.tags ?? currentUser.tags,
      };
      return respond(config, currentUser);
    }
    if (path === `/admin/personas` && method === "GET") {
      return respond(config, [personaOut({ ...currentAdmin, is_mine: false })]);
    }
    if (path === "/admin/personas/default" && method === "GET") {
      return respond(config, { persona_id: null, scope: "system", locked: false });
    }
    if (path === `/admin/personas/${ADMIN_ID}` && method === "GET") {
      return respond(config, currentAdmin);
    }
    if (path === `/admin/personas/${ADMIN_ID}` && method === "PATCH") {
      currentAdmin = {
        ...currentAdmin,
        name: String(body?.name ?? currentAdmin.name),
        has_draft: true,
        draft_revision: Number(currentAdmin.draft_revision ?? 0) + 1,
      };
      return respond(config, currentAdmin);
    }
    if (path === `/admin/personas/${ADMIN_ID}/preview` && method === "POST") {
      return respond(config, {
        rendered_persona_layer: "Preview",
        token_estimate: 1,
        unknown_variables: [],
        fallback: false,
      });
    }
    if (path.endsWith("/diff") && method === "GET") return respond(config, DIFF);
    if (path === `/admin/personas/${ADMIN_ID}/publish` && method === "POST") {
      currentAdmin = {
        ...currentAdmin,
        status: "published",
        has_draft: false,
        draft_revision: null,
      };
      return respond(config, currentAdmin);
    }
    throw new Error(`Unhandled contract request: ${method} ${path}`);
  };
  api.defaults.adapter = adapter;
});

afterAll(() => {
  api.defaults.adapter = originalAdapter;
});

beforeEach(() => {
  captured = [];
  currentUser = userDetail();
  currentAdmin = adminDetail();
});

function renderEditor(path: string, scope: "user" | "system" = "user") {
  const prefix = scope === "system" ? "/settings/personas-admin" : "/settings/personas";
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path={`${prefix}/new`} element={<PersonaEditor scope={scope} />} />
        <Route path={`${prefix}/:id`} element={<PersonaEditor scope={scope} />} />
        <Route path={prefix} element={<p>list</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("persona API contract through the real client", () => {
  it("creates a persona with contract snake_case payload fields", async () => {
    useAuthStore.setState({ user: { is_admin: false } as never });
    const user = userEvent.setup();
    renderEditor("/settings/personas/new");
    await screen.findByRole("heading", { name: "New persona" });
    await user.type(screen.getByLabelText("Name"), "Contract created");
    await user.type(screen.getByLabelText("Description"), "Created through transport.");
    await user.click(screen.getByRole("button", { name: "Save & Create" }));

    await waitFor(() =>
      expect(captured.some((row) => row.method === "POST" && row.path === "/personas")).toBe(
        true,
      ),
    );
    const create = captured.find(
      (row) => row.method === "POST" && row.path === "/personas",
    );
    expect(create?.body).toMatchObject({
      name: "Contract created",
      description: "Created through transport.",
      icon: "sparkles",
      accent: "neutral",
      tool_rules: [],
      skill_defaults: [],
      locales: [],
    });
    const serialized = JSON.stringify(create?.body);
    expect(serialized).not.toContain("avatarUrl");
    expect(serialized).not.toContain("imageUrl");
  });

  it("uploads avatar media as multipart and creates a persona with asset references", async () => {
    useAuthStore.setState({ user: { is_admin: false } as never });
    const user = userEvent.setup();
    renderEditor("/settings/personas/new");
    await screen.findByRole("heading", { name: "New persona" });
    await user.type(screen.getByLabelText("Name"), "Asset created");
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
      expect(
        captured.some((row) => row.method === "POST" && row.path === "/personas/media"),
      ).toBe(true),
    );
    const assetId = "a".repeat(64);
    const full = `/api/v1/personas/media/${assetId}`;
    await waitFor(() =>
      expect(
        document.querySelector('[data-as="persona-avatar-preview"] img'),
      ).toHaveAttribute("src", full),
    );
    await user.click(screen.getByRole("button", { name: "Save & Create" }));
    await waitFor(() =>
      expect(
        captured.some((row) => row.method === "POST" && row.path === "/personas"),
      ).toBe(true),
    );
    const create = captured.find(
      (row) => row.method === "POST" && row.path === "/personas",
    );
    expect(create?.body).toMatchObject({
      name: "Asset created",
      avatar: { asset_id: assetId, url: full },
    });
    const serialized = JSON.stringify(create?.body);
    expect(serialized).not.toContain("data_url");
    expect(serialized).not.toContain("avatarUrl");
    expect(serialized).not.toContain("thumb_url");
  });

  it("updates a persona with deny/inherit rules and saved media, and uses the user diff route", async () => {
    useAuthStore.setState({ user: { is_admin: false } as never });
    const user = userEvent.setup();
    renderEditor(`/settings/personas/${USER_ID}#history`);
    await screen.findByDisplayValue("My coach");

    await user.type(screen.getByLabelText("Name"), "!");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(
        captured.some(
          (row) => row.method === "PATCH" && row.path === `/personas/${USER_ID}`,
        ),
      ).toBe(true),
    );
    const patch = captured.find(
      (row) => row.method === "PATCH" && row.path === `/personas/${USER_ID}`,
    );
    expect(patch?.body).toMatchObject({
      name: "My coach!",
      avatar: { data_url: AVATAR },
      tags: [{ label: "Interview", icon: "🎯" }],
      tool_rules: [
        { tool_key: "read_profile", mode: "allow" },
        { tool_key: "web_search", mode: "deny" },
        { tool_key: "set_stage", mode: "inherit" },
      ],
      locales: [
        expect.objectContaining({ locale: "de", name: "Mein Coach" }),
        expect.objectContaining({ locale: "pt-BR", name: "Coach PT" }),
      ],
    });
    expect(patch?.body).not.toHaveProperty("expected_revision");
    const serialized = JSON.stringify(patch?.body);
    expect(serialized).not.toContain("avatarUrl");
    expect(serialized).not.toContain("imageUrl");
    expect(serialized).not.toContain("toolAllow");

    await user.click(screen.getByRole("button", { name: "Compare version 1" }));
    await waitFor(() =>
      expect(
        captured.some(
          (row) =>
            row.method === "GET" &&
            row.path === `/personas/${USER_ID}/versions/1/diff`,
        ),
      ).toBe(true),
    );
    expect(
      captured.some((row) => row.path.startsWith("/admin/personas/")),
    ).toBe(false);
  });

  it("saves an admin draft and publishes with expected_revision, diff hash and change note", async () => {
    useAuthStore.setState({ user: { is_admin: true } as never });
    const user = userEvent.setup();
    renderEditor(`/settings/personas-admin/${ADMIN_ID}`, "system");
    await screen.findByDisplayValue("Instance contract");

    await user.type(screen.getByLabelText("Name"), "!");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(
        captured.some(
          (row) => row.method === "PATCH" && row.path === `/admin/personas/${ADMIN_ID}`,
        ),
      ).toBe(true),
    );
    const patch = captured.find(
      (row) => row.method === "PATCH" && row.path === `/admin/personas/${ADMIN_ID}`,
    );
    expect(patch?.body).toMatchObject({
      name: "Instance contract!",
      expected_revision: 2,
    });

    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Publish" })).toBeEnabled(),
    );
    await user.click(screen.getByRole("button", { name: "Publish" }));
    const dialog = await screen.findByRole("dialog", { name: "Publish this persona?" });
    await user.type(within(dialog).getByLabelText("Change note"), "Contract publish");
    await user.click(
      within(dialog).getByRole("checkbox", {
        name: /I understand these machine locales are unreviewed/i,
      }),
    );
    await user.click(within(dialog).getByRole("button", { name: "Publish version" }));

    await waitFor(() =>
      expect(
        captured.some(
          (row) =>
            row.method === "POST" &&
            row.path === `/admin/personas/${ADMIN_ID}/publish`,
        ),
      ).toBe(true),
    );
    const publish = captured.find(
      (row) =>
        row.method === "POST" && row.path === `/admin/personas/${ADMIN_ID}/publish`,
    );
    expect(publish?.body).toEqual({
      change_note: "Contract publish",
      confirm_diff_hash: "diff-hash",
      expected_revision: 3,
    });
    expect(
      captured.some(
        (row) =>
          row.method === "GET" &&
          row.path === `/admin/personas/${ADMIN_ID}/versions/2/diff`,
      ),
    ).toBe(true);
  });
});
