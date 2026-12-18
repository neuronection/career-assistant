import { readFileSync } from "node:fs";
import { join } from "node:path";
import { AxiosError, type AxiosResponse } from "axios";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ConnectedClientsSection } from "@/components/settings/ConnectedClientsSection";
import { ConnectedClientsPage } from "@/components/settings/ConnectedClientsPage";
import type {
  McpAdminAuditRow,
  McpAdminStatus,
  McpClientAuditRow,
  McpClientBindingView,
} from "@/api/mcp";
import { useAuthStore } from "@/stores/authStore";
import { expectNoA11yViolations } from "@/tests/a11y";

const mcp = vi.hoisted(() => ({
  fetchMcpClients: vi.fn(),
  createMcpClient: vi.fn(),
  pairMcpClient: vi.fn(),
  rotateMcpClient: vi.fn(),
  revokeMcpClient: vi.fn(),
  fetchMcpClientAudit: vi.fn(),
  fetchMcpAdminStatus: vi.fn(),
  updateMcpAdminSettings: vi.fn(),
  fetchMcpAdminClients: vi.fn(),
  rotateMcpAdminClient: vi.fn(),
  revokeMcpAdminClient: vi.fn(),
  fetchMcpAdminLegacyTokens: vi.fn(),
  rotateMcpAdminLegacyToken: vi.fn(),
  revokeMcpAdminLegacyToken: vi.fn(),
  fetchMcpAdminAudit: vi.fn(),
}));

const profiles = vi.hoisted(() => ({ listProfiles: vi.fn() }));
const proposals = vi.hoisted(() => ({
  fetchProfileProposals: vi.fn(),
  approveProfileProposal: vi.fn(),
  rejectProfileProposal: vi.fn(),
}));

vi.mock("@/api/mcp", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/mcp")>();
  return { ...actual, ...mcp };
});
vi.mock("@/api/profiles", () => profiles);
vi.mock("@/api/profileProposals", () => proposals);

function axiosFailure(status: number, detail: unknown, requestId?: string): AxiosError {
  const response = {
    status,
    statusText: "Error",
    data: { detail },
    headers: requestId ? { "x-request-id": requestId } : {},
    config: {},
  } as unknown as AxiosResponse;
  return new AxiosError(
    `Request failed with status code ${status}`,
    "ERR_BAD_REQUEST",
    undefined,
    undefined,
    response,
  );
}

function networkFailure(): AxiosError {
  return new AxiosError("Network Error", "ERR_NETWORK");
}

const PROFILE = { id: "p-1", name: "Default", color: null, is_default: true };

const ACTIVE: McpClientBindingView = {
  id: "bind-1",
  binding_kind: "local",
  owner_kind: "user",
  user_id: "user-1",
  profile_id: "p-1",
  label: "Claude Code",
  scopes: ["career.read"],
  allowlist: { course_ids: [], node_ids: [] },
  legacy_local_only: false,
  legacy_migrated_at: null,
  expiry_warning: false,
  migration_notice: null,
  expires_at: "2099-01-01T00:00:00Z",
  epoch: 2,
  created_at: "2026-12-01T09:00:00Z",
  last_used_at: "2026-12-10T09:00:00Z",
  rotated_at: null,
  rotated_from_id: null,
  revoked_at: null,
  active: true,
};

const EXPIRED: McpClientBindingView = {
  ...ACTIVE,
  id: "bind-expired",
  label: "Expired harness",
  expires_at: "2020-01-01T00:00:00Z",
};

const REVOKED: McpClientBindingView = {
  ...ACTIVE,
  id: "bind-revoked",
  label: "Revoked harness",
  active: false,
  revoked_at: "2026-12-11T09:00:00Z",
};

const LEGACY: McpClientBindingView = {
  ...ACTIVE,
  id: "bind-legacy",
  label: "Legacy CLI",
  legacy_local_only: true,
  expiry_warning: true,
  migration_notice: "Legacy local-only token — rotate it to clear the migration warning.",
};

const WRONG_PROFILE: McpClientBindingView = {
  ...ACTIVE,
  id: "bind-foreign",
  label: "Foreign profile client",
  profile_id: "p-foreign",
};

const AUDIT: McpClientAuditRow = {
  id: "audit-1",
  tool: "my_applications",
  outcome: "ok",
  request_id: "SENTINEL_REQUEST_ID",
  args_redacted: { secret: "SENTINEL_AUDIT_ARGS" },
  duration_ms: 12,
  created_at: "2026-12-10T09:10:00Z",
};

const ADMIN_STATUS: McpAdminStatus = {
  endpoint: "https://career.example/api/v1/mcp-server",
  local_alias: "https://career.example/mcp",
  transport: "streamable-http",
  write_enabled: false,
  propose_enabled: false,
  tools: [
    { key: "my_applications", scope: "career.read", proposal_only: false },
    { key: "profile_update", scope: "career.propose", proposal_only: true },
  ],
  read_tools: ["my_applications"],
  write_tools: [],
  propose_tools: [],
  active_tokens: 1,
  legacy_tokens: 1,
  legacy_notice: "Legacy tokens migrated local-only",
  remote_enabled: false,
};

const ADMIN_AUDIT: McpAdminAuditRow = {
  id: "admin-audit-1",
  tool: "my_applications",
  label: "Claude Code",
  status: "ok",
  latency_ms: 9,
  request_id: "SENTINEL_ADMIN_REQUEST",
  args_redacted: { secret: "SENTINEL_ADMIN_ARGS" },
  created_at: "2026-12-10T09:10:00Z",
};

function setUser(isAdmin = false) {
  useAuthStore.setState({
    user: {
      id: "user-1",
      email: "owner@example.com",
      full_name: "Owner",
      is_admin: isAdmin,
    } as never,
    loading: false,
    status: "authenticated",
    error: null,
    loadUser: async () => {},
  } as never);
}

beforeEach(() => {
  vi.clearAllMocks();
  setUser(false);
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText: vi.fn().mockResolvedValue(undefined) },
  });
  profiles.listProfiles.mockResolvedValue([PROFILE]);
  mcp.fetchMcpClients.mockResolvedValue([ACTIVE]);
  mcp.fetchMcpClientAudit.mockResolvedValue([AUDIT]);
  mcp.createMcpClient.mockResolvedValue({
    ...ACTIVE,
    id: "bind-new",
    token: "SENTINEL_NEW_TOKEN",
  });
  mcp.pairMcpClient.mockResolvedValue({
    code: "SENTINEL_PAIR_CODE",
    expires_in: 300,
    scopes: ["career.read", "career.propose"],
    label: "Claude Code",
    expires_in_days: 30,
  });
  mcp.rotateMcpClient.mockResolvedValue({
    ...ACTIVE,
    id: "bind-rotated",
    token: "SENTINEL_ROTATED_TOKEN",
  });
  mcp.revokeMcpClient.mockResolvedValue(undefined);
  mcp.fetchMcpAdminStatus.mockResolvedValue(ADMIN_STATUS);
  mcp.updateMcpAdminSettings.mockResolvedValue({
    ...ADMIN_STATUS,
    propose_enabled: true,
    write_enabled: true,
    write_tools: ["profile_update"],
    propose_tools: ["profile_update"],
  });
  mcp.fetchMcpAdminClients.mockResolvedValue([ACTIVE, LEGACY]);
  mcp.fetchMcpAdminAudit.mockResolvedValue([ADMIN_AUDIT]);
  mcp.fetchMcpAdminLegacyTokens.mockResolvedValue([LEGACY]);
  proposals.fetchProfileProposals.mockResolvedValue({ proposals: [], pending_count: 0 });
});

describe("Connected clients page (plan 258 T3.3c)", () => {
  it("shows the loading state then lists bindings, closed scopes, profile, last use and status", async () => {
    let resolveClients: (rows: McpClientBindingView[]) => void = () => {};
    mcp.fetchMcpClients.mockReturnValue(
      new Promise<McpClientBindingView[]>((resolve) => {
        resolveClients = resolve;
      }),
    );
    const { container } = render(<ConnectedClientsSection />);
    expect(screen.getByTestId("connected-loading")).toBeInTheDocument();
    resolveClients([ACTIVE]);
    expect(await screen.findByTestId("connected-client-bind-1")).toHaveTextContent("Claude Code");
    expect(screen.getByTestId("connected-status-active-bind-1")).toBeInTheDocument();
    expect(screen.getByTestId("connected-scope-bind-1-career.read")).toBeInTheDocument();
    expect(screen.getByTestId("connected-client-bind-1")).toHaveTextContent("Default");
    expect(screen.getByTestId("connected-client-bind-1")).toHaveTextContent("local");
    expect(screen.getByTestId("connected-client-bind-1")).toHaveTextContent("career.read");
    expect(screen.queryByText("career.write")).toBeNull();
    expect(screen.getByTestId("connected-endpoint")).toHaveTextContent("/api/v1/mcp-server");
    expect(screen.getByText(/Remote MCP is off by default/i)).toBeInTheDocument();
    await expectNoA11yViolations(container);
  });

  it("renders the empty state with a connect action", async () => {
    mcp.fetchMcpClients.mockResolvedValue([]);
    render(<ConnectedClientsSection />);
    expect(await screen.findByTestId("connected-empty")).toBeInTheDocument();
    expect(screen.getByTestId("connected-connect-button")).toBeInTheDocument();
  });

  it("shows the offline state and recovers with retry", async () => {
    const user = userEvent.setup();
    mcp.fetchMcpClients
      .mockRejectedValueOnce(networkFailure())
      .mockResolvedValueOnce([ACTIVE]);
    render(<ConnectedClientsSection />);
    const error = await screen.findByTestId("connected-error");
    expect(error.getAttribute("data-state")).toBe("offline");
    expect(error).toHaveTextContent(/offline/i);
    await user.click(screen.getByTestId("connected-retry"));
    expect(await screen.findByTestId("connected-client-bind-1")).toBeInTheDocument();
  });

  it("shows the unsupported state on a missing management route", async () => {
    mcp.fetchMcpClients.mockRejectedValue(axiosFailure(404, "Not Found"));
    render(<ConnectedClientsSection />);
    const error = await screen.findByTestId("connected-error");
    expect(error.getAttribute("data-state")).toBe("unsupported");
    expect(error).toHaveTextContent(/does not support Connected clients/i);
  });

  it("treats 405 and 501 as unsupported states", async () => {
    for (const status of [405, 501]) {
      mcp.fetchMcpClients.mockRejectedValueOnce(axiosFailure(status, "Not supported"));
      const { unmount } = render(<ConnectedClientsSection />);
      const error = await screen.findByTestId("connected-error");
      expect(error.getAttribute("data-state")).toBe("unsupported");
      unmount();
    }
  });

  it("shows wrong-profile and admin-disabled errors with request ids", async () => {
    mcp.fetchMcpClients.mockRejectedValueOnce(
      axiosFailure(403, { code: "wrong_profile", message: "profile not allowed" }, "req-wrong"),
    );
    const { unmount } = render(<ConnectedClientsSection />);
    const wrong = await screen.findByTestId("connected-error");
    expect(wrong.getAttribute("data-state")).toBe("wrong_profile");
    expect(screen.getByTestId("connected-error-request")).toHaveTextContent("req-wrong");
    unmount();

    mcp.fetchMcpClients.mockRejectedValueOnce(
      axiosFailure(403, { code: "admin_disabled", message: "admin disabled" }),
    );
    render(<ConnectedClientsSection />);
    const disabled = await screen.findByTestId("connected-error");
    expect(disabled.getAttribute("data-state")).toBe("admin_disabled");
    expect(disabled).toHaveTextContent(/instance admin has disabled/i);
  });

  it("marks expired, revoked, legacy and missing-profile rows", async () => {
    mcp.fetchMcpClients.mockResolvedValue([EXPIRED, REVOKED, LEGACY, WRONG_PROFILE]);
    render(<ConnectedClientsSection />);
    await screen.findByTestId("connected-list");
    expect(screen.getByTestId("connected-status-expired-bind-expired")).toBeInTheDocument();
    expect(screen.getByTestId("connected-status-revoked-bind-revoked")).toBeInTheDocument();
    expect(screen.getByTestId("connected-status-legacy-bind-legacy")).toBeInTheDocument();
    expect(screen.getByTestId("connected-legacy-warning-bind-legacy")).toHaveTextContent(
      /rotate it to clear the migration warning/i,
    );
    expect(screen.getByTestId("connected-wrong-profile-bind-foreign")).toBeInTheDocument();
    expect(screen.queryByTestId("connected-rotate-bind-revoked")).toBeNull();
    expect(screen.queryByTestId("connected-revoke-bind-revoked")).toBeNull();
  });

  it("keeps the remote tab disabled, pairs locally and shows the one-time code once", async () => {
    const user = userEvent.setup();
    const { container } = render(<ConnectedClientsSection />);
    await screen.findByTestId("connected-client-bind-1");
    await user.click(screen.getByTestId("connected-connect-button"));
    const dialog = await screen.findByTestId("connected-connect-dialog");
    expect(screen.getByTestId("connected-remote-tab")).toBeDisabled();
    expect(screen.getByTestId("connected-remote-disabled")).toHaveTextContent(
      /hosted OAuth is not enabled/i,
    );
    await user.type(within(dialog).getByTestId("connected-client-label"), "Laptop");
    await user.click(within(dialog).getByTestId("connected-scope-propose"));
    await user.type(within(dialog).getByTestId("connected-expires"), "30");
    await user.click(within(dialog).getByTestId("connected-pair-button"));

    expect(mcp.pairMcpClient).toHaveBeenCalledWith({
      label: "Laptop",
      scopes: ["career.read", "career.propose"],
      expires_in_days: 30,
    });
    const secret = await screen.findByTestId("connected-pairing-secret");
    expect(secret).toHaveTextContent("SENTINEL_PAIR_CODE");
    expect(secret).toHaveTextContent(/shown once and expires in 5 minutes/i);
    expect(within(dialog).queryByTestId("connected-snippet")).toBeNull();
    const exchange = within(dialog).getByTestId("connected-exchange-snippet");
    expect(exchange).toHaveTextContent("POST /api/v1/me/mcp-clients/exchange");
    expect(exchange).toHaveTextContent('"code"');
    expect(exchange).not.toHaveTextContent("SENTINEL_PAIR_CODE");
    const guidance = within(dialog).getByTestId("connected-pairing-guidance");
    expect(guidance).toHaveTextContent(/one-time pairing code, not a bearer token/i);
    expect(guidance).toHaveTextContent(/browser never exchanges it/i);
    expect(within(dialog).queryByText(/Replace the token placeholder/i)).toBeNull();
    expect(dialog).not.toHaveTextContent("Authorization: Bearer");
    expect(dialog).not.toHaveTextContent("YOUR_MCP_TOKEN");
    expect(mcp.fetchMcpClients).toHaveBeenCalledTimes(2);
    await expectNoA11yViolations(container);

    await user.click(screen.getByTestId("connected-connect-done"));
    await waitFor(() => expect(screen.queryByTestId("connected-pairing-secret")).toBeNull());
  });

  it("creates a one-time token with closed read scopes and copies it", async () => {
    const user = userEvent.setup();
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    });
    render(<ConnectedClientsSection />);
    await screen.findByTestId("connected-client-bind-1");
    await user.click(screen.getByTestId("connected-connect-button"));
    const dialog = await screen.findByTestId("connected-connect-dialog");
    await user.type(within(dialog).getByTestId("connected-client-label"), "CLI");
    await user.click(within(dialog).getByTestId("connected-create-token"));

    expect(mcp.createMcpClient).toHaveBeenCalledWith({
      label: "CLI",
      scopes: ["career.read"],
      expires_in_days: null,
    });
    const secret = await screen.findByTestId("connected-minted-secret");
    expect(secret).toHaveTextContent("SENTINEL_NEW_TOKEN");
    expect(secret).toHaveTextContent(/shown exactly once/i);
    const snippet = within(dialog).getByTestId("connected-snippet");
    expect(snippet).toHaveTextContent("Authorization: Bearer YOUR_MCP_TOKEN");
    expect(within(dialog).getByText(/Replace the token placeholder with the shown token/i)).toBeInTheDocument();
    expect(within(dialog).queryByTestId("connected-exchange-snippet")).toBeNull();
    await user.click(within(secret).getByRole("button", { name: "Copy token" }));
    expect(writeText).toHaveBeenCalledWith("SENTINEL_NEW_TOKEN");
  });

  it("rejects invalid expiry inputs instead of silently creating non-expiring clients", async () => {
    const user = userEvent.setup();
    render(<ConnectedClientsSection />);
    await screen.findByTestId("connected-client-bind-1");
    await user.click(screen.getByTestId("connected-connect-button"));
    const dialog = await screen.findByTestId("connected-connect-dialog");
    const input = within(dialog).getByTestId("connected-expires");
    expect(within(dialog).getByTestId("connected-expiry-hint")).toHaveTextContent(
      /Leave blank only if this client should never expire/i,
    );

    for (const bad of ["0", "999", "abc", "1.5", "-3"]) {
      await user.clear(input);
      await user.type(input, bad);
      expect(within(dialog).getByTestId("connected-expiry-error")).toBeInTheDocument();
      expect(input).toHaveAttribute("aria-invalid", "true");
      expect(within(dialog).getByTestId("connected-pair-button")).toBeDisabled();
      expect(within(dialog).getByTestId("connected-create-token")).toBeDisabled();
    }
    expect(mcp.pairMcpClient).not.toHaveBeenCalled();
    expect(mcp.createMcpClient).not.toHaveBeenCalled();

    await user.clear(input);
    expect(within(dialog).queryByTestId("connected-expiry-error")).toBeNull();
    expect(within(dialog).getByTestId("connected-pair-button")).not.toBeDisabled();
    expect(within(dialog).getByTestId("connected-create-token")).not.toBeDisabled();
  });

  it("gives the shared one-time secret copy control a 44px touch target", () => {
    const css = readFileSync(join(__dirname, "..", "index.css"), "utf8");
    const block = css.match(/\[data-as="secret-once-copy"\]\s*\{([^}]*)\}/)?.[1] ?? "";
    expect(block).toMatch(/min-height:\s*2\.75rem/);
    expect(block).toMatch(/min-width:\s*2\.75rem/);
  });

  it("rotates and revokes only after explicit confirmation and never leaks secret hashes", async () => {
    const user = userEvent.setup();
    render(<ConnectedClientsSection />);
    await screen.findByTestId("connected-client-bind-1");

    await user.click(screen.getByTestId("connected-rotate-bind-1"));
    expect(mcp.rotateMcpClient).not.toHaveBeenCalled();
    let dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Rotate" }));
    expect(mcp.rotateMcpClient).toHaveBeenCalledWith("bind-1");
    expect(await screen.findByTestId("connected-rotate-secret")).toHaveTextContent(
      "SENTINEL_ROTATED_TOKEN",
    );

    await user.click(screen.getByTestId("connected-revoke-bind-1"));
    expect(mcp.revokeMcpClient).not.toHaveBeenCalled();
    dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Revoke" }));
    expect(mcp.revokeMcpClient).toHaveBeenCalledWith("bind-1");
    expect(await screen.findByTestId("connected-status-revoked-bind-1")).toBeInTheDocument();
    expect(screen.getByTestId("connected-revoked-notice")).toHaveTextContent("Claude Code");
  });

  it("shows redacted audit rows only (no args/request-id sentinels)", async () => {
    const user = userEvent.setup();
    render(<ConnectedClientsSection />);
    await screen.findByTestId("connected-client-bind-1");
    await user.click(screen.getByTestId("connected-audit-toggle-bind-1"));
    const row = await screen.findByTestId("connected-audit-row-audit-1");
    expect(row).toHaveTextContent("my_applications");
    expect(row).toHaveTextContent("ok");
    expect(row).toHaveTextContent("Claude Code");
    expect(mcp.fetchMcpClientAudit).toHaveBeenCalledWith("bind-1");
    expect(document.body.textContent).not.toContain("SENTINEL_AUDIT_ARGS");
    expect(document.body.textContent).not.toContain("SENTINEL_REQUEST_ID");
  });

  it("maps action errors with request id and keeps the page recoverable", async () => {
    const user = userEvent.setup();
    mcp.revokeMcpClient.mockRejectedValue(
      axiosFailure(429, { code: "rate_limited", message: "slow down" }, "req-rate-9"),
    );
    render(<ConnectedClientsSection />);
    await screen.findByTestId("connected-client-bind-1");
    await user.click(screen.getByTestId("connected-revoke-bind-1"));
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Revoke" }));
    const alert = await screen.findByTestId("connected-action-error");
    expect(alert).toHaveTextContent(/Too many requests/i);
    expect(alert).toHaveTextContent("req-rate-9");
    expect(screen.getByTestId("connected-client-bind-1")).toBeInTheDocument();
  });

  it("opens the connect dialog from the keyboard", async () => {
    const user = userEvent.setup();
    render(<ConnectedClientsSection />);
    await screen.findByTestId("connected-client-bind-1");
    const button = screen.getByTestId("connected-connect-button");
    button.focus();
    await user.keyboard("{Enter}");
    expect(await screen.findByTestId("connected-connect-dialog")).toBeInTheDocument();
  });
});

describe("Connected clients admin sections (plan 258 T3.3c)", () => {
  it("hides admin sections from non-admins", async () => {
    render(<ConnectedClientsPage />);
    expect(await screen.findByTestId("connected-clients-page")).toBeInTheDocument();
    expect(screen.queryByTestId("mcp-server-section")).toBeNull();
    expect(screen.queryByTestId("mcp-legacy-section")).toBeNull();
  });

  it("shows honest default-off remote status, admin policy, redacted audit and legacy notice", async () => {
    const user = userEvent.setup();
    setUser(true);
    const { container } = render(<ConnectedClientsPage />);
    expect(await screen.findByTestId("mcp-server-section")).toBeInTheDocument();
    expect(await screen.findByTestId("mcp-admin-endpoint")).toHaveTextContent(
      "https://career.example/api/v1/mcp-server",
    );
    const remote = screen.getByTestId("mcp-remote-status");
    expect(remote.getAttribute("data-remote-enabled")).toBe("false");
    expect(remote).toHaveTextContent(/Remote off/i);
    expect(remote).toHaveTextContent(/No hosted OAuth endpoints are advertised/i);
    expect(screen.getByTestId("mcp-admin-disabled-note")).toHaveTextContent(
      /Proposal tools are disabled by the admin/i,
    );
    expect(screen.getByTestId("mcp-legacy-migration-notice")).toHaveTextContent(
      /Legacy tokens are local-only/i,
    );

    await user.click(screen.getByTestId("mcp-propose-toggle"));
    await waitFor(() =>
      expect(mcp.updateMcpAdminSettings).toHaveBeenCalledWith({ propose_enabled: true }),
    );

    await user.click(screen.getByText(/Recent MCP calls \(redacted\)/i));
    const audit = await screen.findByTestId("mcp-admin-audit-row-admin-audit-1");
    expect(audit).toHaveTextContent("my_applications");
    expect(audit).toHaveTextContent("Claude Code");
    expect(document.body.textContent).not.toContain("SENTINEL_ADMIN_ARGS");
    expect(document.body.textContent).not.toContain("SENTINEL_ADMIN_REQUEST");
    await expectNoA11yViolations(container);
  });

  it("rotates and revokes admin bindings only after confirmation", async () => {
    const user = userEvent.setup();
    setUser(true);
    mcp.rotateMcpAdminClient.mockResolvedValue({
      ...ACTIVE,
      id: "bind-admin-rotated",
      token: "SENTINEL_ADMIN_ROTATED",
    });
    mcp.revokeMcpAdminClient.mockResolvedValue(undefined);
    render(<ConnectedClientsPage />);
    await screen.findByTestId("mcp-admin-clients");
    await user.click(screen.getByTestId("mcp-admin-rotate-bind-1"));
    expect(mcp.rotateMcpAdminClient).not.toHaveBeenCalled();
    let dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Rotate" }));
    expect(mcp.rotateMcpAdminClient).toHaveBeenCalledWith("bind-1");
    expect(await screen.findByTestId("mcp-admin-rotated-secret")).toHaveTextContent(
      "SENTINEL_ADMIN_ROTATED",
    );
    await user.click(screen.getByTestId("mcp-admin-revoke-bind-1"));
    dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Revoke" }));
    expect(mcp.revokeMcpAdminClient).toHaveBeenCalledWith("bind-1");
  });
});
