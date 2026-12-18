import { AxiosError, type AxiosResponse } from "axios";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { ExternalMcpBridgeSection } from "@/components/settings/ExternalMcpBridgeSection";
import { ToolsConfig } from "@/pages/settings/ToolsConfig";
import type { McpExternalServer } from "@/api/mcp";
import { expectNoA11yViolations } from "@/tests/a11y";

const mcp = vi.hoisted(() => ({
  fetchMcpExternalServers: vi.fn(),
  registerMcpExternalServer: vi.fn(),
  refreshMcpExternalServer: vi.fn(),
  setMcpExternalToolEnabled: vi.fn(),
  fetchMcpClients: vi.fn(),
  fetchMcpAdminLegacyTokens: vi.fn(),
}));
const ai = vi.hoisted(() => ({
  fetchWebSettings: vi.fn(),
  updateWebSettings: vi.fn(),
}));

vi.mock("@/api/mcp", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/mcp")>();
  return { ...actual, ...mcp };
});
vi.mock("@/api/ai", () => ai);

function axiosFailure(status: number, detail: string): AxiosError {
  const response = {
    status,
    statusText: "Error",
    data: { detail },
    headers: {},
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

const SERVER: McpExternalServer = {
  id: "srv-1",
  name: "Docs server",
  transport: "http",
  url: "https://mcp.example.test",
  command: "",
  token_masked: "…1234",
  enabled: true,
  discovered_tools: [{ name: "search", description: "Search docs" }],
  enabled_tools: [],
  last_synced_at: "2026-12-10T09:00:00Z",
};

beforeEach(() => {
  vi.clearAllMocks();
  mcp.fetchMcpExternalServers.mockResolvedValue([SERVER]);
  mcp.registerMcpExternalServer.mockResolvedValue({
    id: "srv-2",
    name: "New server",
    enabled: false,
  });
  mcp.refreshMcpExternalServer.mockResolvedValue({
    id: "srv-1",
    discovered_tools: [{ name: "search" }, { name: "fetch" }],
    enabled_tools: [],
    last_synced_at: "2026-12-11T09:00:00Z",
  });
  mcp.setMcpExternalToolEnabled.mockResolvedValue({
    id: "srv-1",
    enabled_tools: ["search"],
  });
  mcp.fetchMcpClients.mockResolvedValue([]);
  mcp.fetchMcpAdminLegacyTokens.mockResolvedValue([]);
  ai.fetchWebSettings.mockResolvedValue({ github_token_set: false });
  ai.updateWebSettings.mockResolvedValue({ github_token_set: true });
});

describe("external MCP client bridge (tools.connectors)", () => {
  it("lists external servers, toggles a tool and registers a server through /ai/mcp/servers", async () => {
    const user = userEvent.setup();
    const { container } = render(<ExternalMcpBridgeSection />);
    expect(await screen.findByTestId("external-mcp-server-srv-1")).toHaveTextContent(
      "Docs server",
    );
    expect(screen.getByTestId("external-mcp-server-srv-1")).toHaveTextContent(
      "https://mcp.example.test",
    );

    await user.click(screen.getByTestId("external-mcp-tool-srv-1-search"));
    await waitFor(() =>
      expect(mcp.setMcpExternalToolEnabled).toHaveBeenCalledWith("srv-1", "search", true),
    );

    await user.type(screen.getByTestId("external-mcp-name"), "New server");
    await user.type(screen.getByTestId("external-mcp-url"), "https://new.example.test");
    await user.click(screen.getByTestId("external-mcp-register"));
    await waitFor(() =>
      expect(mcp.registerMcpExternalServer).toHaveBeenCalledWith({
        name: "New server",
        transport: "http",
        url: "https://new.example.test",
      }),
    );
    expect(mcp.fetchMcpClients).not.toHaveBeenCalled();
    expect(mcp.fetchMcpAdminLegacyTokens).not.toHaveBeenCalled();
    await expectNoA11yViolations(container);
  });

  it("refreshes an external server and maps errors with retry", async () => {
    const user = userEvent.setup();
    mcp.fetchMcpExternalServers.mockRejectedValueOnce(axiosFailure(503, "down")).mockResolvedValue([SERVER]);
    render(<ExternalMcpBridgeSection />);
    expect(await screen.findByTestId("external-mcp-load-error")).toBeInTheDocument();
    await user.click(screen.getByTestId("external-mcp-retry"));
    expect(await screen.findByTestId("external-mcp-server-srv-1")).toBeInTheDocument();
    await user.click(screen.getByTestId("external-mcp-refresh-srv-1"));
    await waitFor(() =>
      expect(mcp.refreshMcpExternalServer).toHaveBeenCalledWith("srv-1"),
    );
  });

  it("renders as the tools mcp section, distinct from Connected clients and legacy tokens", async () => {
    render(
      <MemoryRouter initialEntries={["/settings/tools?section=mcp"]}>
        <ToolsConfig />
      </MemoryRouter>,
    );
    expect(await screen.findByTestId("external-mcp-bridge-section")).toBeInTheDocument();
    expect(screen.queryByTestId("connected-clients-section")).toBeNull();
    expect(screen.queryByTestId("mcp-legacy-section")).toBeNull();
  });
});
