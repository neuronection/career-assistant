import { AxiosError, type AxiosResponse } from "axios";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { McpServerSection } from "@/components/settings/McpServerSection";
import type { McpClientBindingView } from "@/api/mcp";
import { expectNoA11yViolations } from "@/tests/a11y";

const api = vi.hoisted(() => ({
  fetchMcpAdminLegacyTokens: vi.fn(),
  rotateMcpAdminLegacyToken: vi.fn(),
  revokeMcpAdminLegacyToken: vi.fn(),
}));

vi.mock("@/api/mcp", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/mcp")>();
  return { ...actual, ...api };
});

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

const LEGACY: McpClientBindingView = {
  id: "legacy-1",
  binding_kind: "local",
  owner_kind: "user",
  user_id: "user-1",
  profile_id: "p-1",
  label: "Old CLI",
  scopes: ["career.read"],
  allowlist: { course_ids: [], node_ids: [] },
  legacy_local_only: true,
  legacy_migrated_at: "2026-12-01T09:00:00Z",
  expiry_warning: true,
  migration_notice: "Legacy local-only token — rotate it to clear the migration warning.",
  expires_at: "2027-01-01T00:00:00Z",
  epoch: 2,
  created_at: "2026-10-01T09:00:00Z",
  last_used_at: "2026-12-10T09:00:00Z",
  rotated_at: null,
  rotated_from_id: null,
  revoked_at: null,
  active: true,
};

beforeEach(() => {
  vi.clearAllMocks();
  api.fetchMcpAdminLegacyTokens.mockResolvedValue([LEGACY]);
  api.rotateMcpAdminLegacyToken.mockResolvedValue({
    ...LEGACY,
    id: "legacy-2",
    label: "Old CLI",
    legacy_local_only: false,
    expiry_warning: false,
    migration_notice: null,
    token: "SENTINEL_ROTATED_SECRET",
  });
  api.revokeMcpAdminLegacyToken.mockResolvedValue(undefined);
});

describe("deprecated legacy MCP token panel (plan 258 T3.3c)", () => {
  it("renders the migration notice and legacy tokens without a legacy mint action", async () => {
    const { container } = render(<McpServerSection />);
    expect(await screen.findByTestId("mcp-legacy-token-legacy-1")).toHaveTextContent("Old CLI");
    const notice = screen.getByTestId("mcp-legacy-migration-notice");
    expect(notice).toHaveTextContent(/Legacy tokens are local-only and never eligible for remote OAuth/i);
    expect(notice).toHaveTextContent(/no longer offers minting/i);
    expect(notice).toHaveTextContent(/legacy compatibility API remains present/i);
    expect(screen.getByTestId("mcp-legacy-status-active-legacy-1")).toBeInTheDocument();
    expect(screen.getByTestId("mcp-legacy-status-legacy-legacy-1")).toBeInTheDocument();
    expect(screen.queryByTestId("mcp-mint-token")).toBeNull();
    expect(screen.queryByText(/Mint token/i)).toBeNull();
    expect(api.fetchMcpAdminLegacyTokens).toHaveBeenCalledTimes(1);
    await expectNoA11yViolations(container);
  });

  it("rotates a legacy token only after an explicit confirmation and shows the new token once", async () => {
    const user = userEvent.setup();
    render(<McpServerSection />);
    await screen.findByTestId("mcp-legacy-token-legacy-1");

    await user.click(screen.getByTestId("mcp-legacy-rotate-legacy-1"));
    expect(api.rotateMcpAdminLegacyToken).not.toHaveBeenCalled();
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Rotate" }));

    expect(api.rotateMcpAdminLegacyToken).toHaveBeenCalledWith("legacy-1");
    const result = await screen.findByTestId("mcp-legacy-rotated-secret");
    expect(result).toHaveTextContent("SENTINEL_ROTATED_SECRET");
    expect(result).toHaveTextContent(/shown exactly once/i);
  });

  it("revokes a legacy token only after confirmation and marks the row revoked", async () => {
    const user = userEvent.setup();
    render(<McpServerSection />);
    await screen.findByTestId("mcp-legacy-token-legacy-1");

    await user.click(screen.getByTestId("mcp-legacy-revoke-legacy-1"));
    expect(api.revokeMcpAdminLegacyToken).not.toHaveBeenCalled();
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Revoke" }));

    expect(api.revokeMcpAdminLegacyToken).toHaveBeenCalledWith("legacy-1");
    await waitFor(() =>
      expect(screen.getByTestId("mcp-legacy-status-revoked-legacy-1")).toBeInTheDocument(),
    );
    expect(screen.getByTestId("mcp-legacy-revoked-notice")).toHaveTextContent("Old CLI");
  });

  it("maps errors with the request id and retries", async () => {
    const user = userEvent.setup();
    api.fetchMcpAdminLegacyTokens
      .mockRejectedValueOnce(axiosFailure(503, "store unavailable", "req-legacy-503"))
      .mockResolvedValueOnce([LEGACY]);
    render(<McpServerSection />);
    expect(await screen.findByTestId("mcp-error")).toHaveTextContent(/MCP request failed/i);
    expect(screen.getByText(/req-legacy-503/)).toBeInTheDocument();
    await user.click(screen.getByTestId("mcp-legacy-retry"));
    expect(await screen.findByTestId("mcp-legacy-token-legacy-1")).toBeInTheDocument();
  });

  it("shows the empty state when no legacy tokens remain", async () => {
    api.fetchMcpAdminLegacyTokens.mockResolvedValue([]);
    render(<McpServerSection />);
    expect(await screen.findByTestId("mcp-legacy-empty")).toBeInTheDocument();
  });
});
