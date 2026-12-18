import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Loader2,
  Plug,
  Plus,
  RefreshCw,
  Save,
  Server,
} from "lucide-react";

import * as aiApi from "@/api/ai";
import * as mcpApi from "@/api/mcp";
import type { McpExternalServer } from "@/api/mcp";
import { asMcpApiError } from "@/api/mcp";
import { Badge, Button, EmptyState } from "@/components/ui";
import { Input } from "@neuronection/assistant-ui";
import { SettingsSectionCard } from "@/components/settings/SettingsSectionCard";
import { formatDateTime } from "@/lib/format";

function errorKey(code: string): string {
  if (code === "offline") return "toolsSettings.connectedClients.errors.offline";
  if (code === "rate_limited") return "toolsSettings.connectedClients.errors.rateLimited";
  if (code === "validation") return "toolsSettings.externalMcp.errors.validation";
  return "toolsSettings.connectedClients.errors.generic";
}

/**
 * External MCP client bridge admin panel (`/api/v1/ai/mcp/servers*`).
 *
 * This is the `tools.connectors` surface (external MCP client instances
 * registered for the assistant to call). It stays a separate admin panel
 * from the product-as-server Connected clients page (`tools.mcp-server`) and
 * from the deprecated legacy-token migration panel.
 */
export function ExternalMcpBridgeSection() {
  const { t } = useTranslation();
  const [servers, setServers] = useState<McpExternalServer[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ReturnType<typeof asMcpApiError> | null>(null);
  const [actionError, setActionError] = useState<ReturnType<typeof asMcpApiError> | null>(null);
  const [busy, setBusy] = useState("");
  const [name, setName] = useState("");
  const [transport, setTransport] = useState<"http" | "stdio">("http");
  const [url, setUrl] = useState("");
  const [command, setCommand] = useState("");
  const [token, setToken] = useState("");
  const [githubToken, setGithubToken] = useState("");
  const [githubSet, setGithubSet] = useState<boolean | null>(null);

  const reload = useCallback(async () => {
    setLoading(true);
    try {
      const rows = await mcpApi.fetchMcpExternalServers();
      setServers(rows);
      setError(null);
    } catch (err) {
      setError(asMcpApiError(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
    aiApi
      .fetchWebSettings()
      .then((settings) => setGithubSet(settings.github_token_set))
      .catch(() => setGithubSet(null));
  }, [reload]);

  const register = async () => {
    setBusy("register");
    setActionError(null);
    try {
      await mcpApi.registerMcpExternalServer({
        name: name.trim(),
        transport,
        ...(transport === "http" ? { url: url.trim() } : { command: command.trim() }),
        ...(token.trim() ? { token: token.trim() } : {}),
      });
      setName("");
      setUrl("");
      setCommand("");
      setToken("");
      await reload();
    } catch (err) {
      setActionError(asMcpApiError(err));
    } finally {
      setBusy("");
    }
  };

  const refresh = async (serverId: string) => {
    setBusy(`refresh-${serverId}`);
    setActionError(null);
    try {
      const updated = await mcpApi.refreshMcpExternalServer(serverId);
      setServers((rows) =>
        rows.map((row) =>
          row.id === serverId
            ? {
                ...row,
                discovered_tools: updated.discovered_tools,
                enabled_tools: updated.enabled_tools,
                last_synced_at: updated.last_synced_at,
              }
            : row,
        ),
      );
    } catch (err) {
      setActionError(asMcpApiError(err));
    } finally {
      setBusy("");
    }
  };

  const toggleTool = async (serverId: string, toolName: string, enabled: boolean) => {
    setBusy(`tool-${serverId}-${toolName}`);
    setActionError(null);
    try {
      const updated = await mcpApi.setMcpExternalToolEnabled(serverId, toolName, enabled);
      setServers((rows) =>
        rows.map((row) =>
          row.id === serverId ? { ...row, enabled_tools: updated.enabled_tools } : row,
        ),
      );
    } catch (err) {
      setActionError(asMcpApiError(err));
    } finally {
      setBusy("");
    }
  };

  const saveGithubToken = async () => {
    setBusy("github");
    setActionError(null);
    try {
      const data = await aiApi.updateWebSettings({ github_token: githubToken });
      setGithubSet(data.github_token_set);
      setGithubToken("");
    } catch (err) {
      setActionError(asMcpApiError(err));
    } finally {
      setBusy("");
    }
  };

  return (
    <div data-testid="external-mcp-bridge-section">
      <SettingsSectionCard
        name="external-mcp-bridge"
        title={t("toolsSettings.externalMcp.title")}
        description={t("toolsSettings.externalMcp.hint")}
        icon={Server}
        adminOnly
        actions={
          <Button
            size="sm"
            variant="ghost"
            className="min-h-11"
            onClick={() => void reload()}
            data-testid="external-mcp-refresh-list"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden />
            {t("toolsSettings.externalMcp.refresh")}
          </Button>
        }
      >
        <div className="min-h-[8rem] space-y-3">
          {actionError ? (
            <div role="alert" className="space-y-1" data-testid="external-mcp-error">
              <p className="text-xs text-[var(--as-danger)]">
                {t(errorKey(actionError.code))}
              </p>
              {actionError.requestId ? (
                <p className="text-[11px] text-[var(--as-muted-fg)]">
                  {t("toolsSettings.connectedClients.errors.requestId", {
                    id: actionError.requestId,
                  })}
                </p>
              ) : null}
            </div>
          ) : null}

          {loading ? (
            <p
              className="flex items-center gap-2 text-xs text-[var(--as-muted-fg)]"
              role="status"
              data-testid="external-mcp-loading"
            >
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
              {t("toolsSettings.externalMcp.loading")}
            </p>
          ) : error ? (
            <div role="alert" className="space-y-2" data-testid="external-mcp-load-error">
              <p className="text-xs text-[var(--as-danger)]">{t(errorKey(error.code))}</p>
              {error.requestId ? (
                <p className="text-[11px] text-[var(--as-muted-fg)]">
                  {t("toolsSettings.connectedClients.errors.requestId", { id: error.requestId })}
                </p>
              ) : null}
              <Button
                size="sm"
                variant="outline"
                className="min-h-11"
                onClick={() => void reload()}
                data-testid="external-mcp-retry"
              >
                {t("toolsSettings.connectedClients.retry")}
              </Button>
            </div>
          ) : servers.length === 0 ? (
            <EmptyState
              icon={Plug}
              title={t("toolsSettings.externalMcp.emptyTitle")}
              description={t("toolsSettings.externalMcp.emptyBody")}
            />
          ) : (
            <ul className="space-y-2" data-testid="external-mcp-servers">
              {servers.map((server) => {
                const enabledSet = new Set(server.enabled_tools);
                return (
                  <li
                    key={server.id}
                    className="space-y-1.5 rounded-lg border border-[var(--as-border)] px-3 py-2 text-xs"
                    data-testid={`external-mcp-server-${server.id}`}
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-[var(--as-fg)]">
                        <bdi>{server.name}</bdi>
                      </span>
                      <Badge variant="secondary">
                        <bdi>{server.transport}</bdi>
                      </Badge>
                      <Badge variant={server.enabled ? "success" : "outline"}>
                        {server.enabled
                          ? t("toolsSettings.externalMcp.enabled")
                          : t("toolsSettings.externalMcp.disabled")}
                      </Badge>
                      <span className="ms-auto flex items-center gap-1">
                        <Button
                          size="sm"
                          variant="ghost"
                          className="min-h-11"
                          disabled={busy === `refresh-${server.id}`}
                          data-testid={`external-mcp-refresh-${server.id}`}
                          onClick={() => void refresh(server.id)}
                        >
                          <RefreshCw className="h-4 w-4" aria-hidden />
                          {t("toolsSettings.externalMcp.refresh")}
                        </Button>
                      </span>
                    </div>
                    <p className="truncate text-[11px] text-[var(--as-muted-fg)]" dir="ltr">
                      <bdi>{server.transport === "http" ? server.url : server.command}</bdi>
                    </p>
                    <p className="text-[11px] text-[var(--as-muted-fg)]">
                      {t("toolsSettings.externalMcp.lastSynced")}:{" "}
                      {server.last_synced_at ? formatDateTime(server.last_synced_at) : "—"}
                    </p>
                    {server.discovered_tools.length > 0 ? (
                      <ul className="mt-1 space-y-1">
                        {server.discovered_tools.map((tool) => {
                          const checked = enabledSet.has(tool.name);
                          const toggleBusy = busy === `tool-${server.id}-${tool.name}`;
                          return (
                            <li key={tool.name}>
                              <label className="flex min-h-11 items-center gap-2 rounded border border-[var(--as-border)] px-2">
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  disabled={toggleBusy}
                                  onChange={(event) =>
                                    void toggleTool(server.id, tool.name, event.target.checked)
                                  }
                                  data-testid={`external-mcp-tool-${server.id}-${tool.name}`}
                                />
                                <code className="text-[var(--as-fg)]" dir="ltr">
                                  <bdi>{tool.name}</bdi>
                                </code>
                                {tool.description ? (
                                  <span className="truncate text-[11px] text-[var(--as-muted-fg)]">
                                    <bdi>{tool.description}</bdi>
                                  </span>
                                ) : null}
                              </label>
                            </li>
                          );
                        })}
                      </ul>
                    ) : (
                      <p className="text-[11px] text-[var(--as-muted-fg)]">
                        {t("toolsSettings.externalMcp.noTools")}
                      </p>
                    )}
                  </li>
                );
              })}
            </ul>
          )}

          <form
            className="space-y-2 rounded-lg border border-[var(--as-border)] p-3"
            onSubmit={(event) => {
              event.preventDefault();
              void register();
            }}
            data-testid="external-mcp-register-form"
          >
            <p className="text-xs font-semibold text-[var(--as-fg)]">
              {t("toolsSettings.externalMcp.registerTitle")}
            </p>
            <div className="grid gap-2 sm:grid-cols-2">
              <label className="block text-xs text-[var(--as-muted-fg)]">
                <span>{t("toolsSettings.externalMcp.name")}</span>
                <input
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  className="mt-1 min-h-11 w-full rounded-lg border border-[var(--as-border)] bg-[var(--as-surface-raised)] px-3 py-2 text-sm text-[var(--as-fg)]"
                  data-testid="external-mcp-name"
                  required
                />
              </label>
              <label className="block text-xs text-[var(--as-muted-fg)]">
                <span>{t("toolsSettings.externalMcp.transport")}</span>
                <select
                  value={transport}
                  onChange={(event) => setTransport(event.target.value as "http" | "stdio")}
                  className="mt-1 min-h-11 w-full rounded-lg border border-[var(--as-border)] bg-[var(--as-surface-raised)] px-3 py-2 text-sm text-[var(--as-fg)]"
                  data-testid="external-mcp-transport"
                >
                  <option value="http">{t("toolsSettings.externalMcp.transportHttp")}</option>
                  <option value="stdio">{t("toolsSettings.externalMcp.transportStdio")}</option>
                </select>
              </label>
              {transport === "http" ? (
                <label className="block text-xs text-[var(--as-muted-fg)] sm:col-span-2">
                  <span>{t("toolsSettings.externalMcp.url")}</span>
                  <input
                    value={url}
                    onChange={(event) => setUrl(event.target.value)}
                    className="mt-1 min-h-11 w-full rounded-lg border border-[var(--as-border)] bg-[var(--as-surface-raised)] px-3 py-2 text-sm text-[var(--as-fg)]"
                    data-testid="external-mcp-url"
                    dir="ltr"
                    required
                  />
                </label>
              ) : (
                <label className="block text-xs text-[var(--as-muted-fg)] sm:col-span-2">
                  <span>{t("toolsSettings.externalMcp.command")}</span>
                  <input
                    value={command}
                    onChange={(event) => setCommand(event.target.value)}
                    className="mt-1 min-h-11 w-full rounded-lg border border-[var(--as-border)] bg-[var(--as-surface-raised)] px-3 py-2 text-sm text-[var(--as-fg)]"
                    data-testid="external-mcp-command"
                    dir="ltr"
                    required
                  />
                </label>
              )}
              <label className="block text-xs text-[var(--as-muted-fg)] sm:col-span-2">
                <span>{t("toolsSettings.externalMcp.token")}</span>
                <input
                  type="password"
                  value={token}
                  onChange={(event) => setToken(event.target.value)}
                  className="mt-1 min-h-11 w-full rounded-lg border border-[var(--as-border)] bg-[var(--as-surface-raised)] px-3 py-2 text-sm text-[var(--as-fg)]"
                  data-testid="external-mcp-token"
                  autoComplete="off"
                />
              </label>
            </div>
            <Button
              type="submit"
              size="sm"
              className="min-h-11"
              loading={busy === "register"}
              disabled={busy !== ""}
              data-testid="external-mcp-register"
            >
              <Plus className="h-4 w-4" aria-hidden />
              {t("toolsSettings.externalMcp.register")}
            </Button>
          </form>

          <details className="group rounded-lg border border-[var(--as-border)] p-2" data-testid="github-token-field">
            <summary className="flex min-h-11 cursor-pointer items-center gap-1.5 text-xs font-semibold text-[var(--as-muted-fg)] hover:text-[var(--as-fg)]">
              {t("toolsSettings.connectors.mcpTitle")}
            </summary>
            <div className="mt-2 space-y-2">
              <p className="text-xs text-[var(--as-muted-fg)]">
                {t("toolsSettings.connectors.mcpHint")}
              </p>
              <label className="block text-xs text-[var(--as-muted-fg)]">
                {t("toolsSettings.connectors.githubToken")}{" "}
                {githubSet
                  ? `(${t("toolsSettings.connectors.tokenSet")})`
                  : `(${t("toolsSettings.connectors.tokenOptional")})`}
                <Input
                  value={githubToken}
                  data-testid="github-token-input"
                  type="password"
                  placeholder={t("toolsSettings.connectors.sources.githubTokenPlaceholder")}
                  autoComplete="off"
                  onChange={(event) => setGithubToken(event.target.value)}
                  className="mt-1 w-full"
                />
              </label>
              <Button
                size="sm"
                className="min-h-11"
                disabled={busy === "github" || githubToken.length === 0}
                data-testid="save-github-token"
                onClick={() => void saveGithubToken()}
              >
                {busy === "github" ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
                ) : (
                  <Save className="h-3.5 w-3.5" aria-hidden />
                )}
                {t("toolsSettings.connectors.saveToken")}
              </Button>
            </div>
          </details>
        </div>
      </SettingsSectionCard>
    </div>
  );
}

export default ExternalMcpBridgeSection;
