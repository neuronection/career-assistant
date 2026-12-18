import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  KeyRound,
  Loader2,
  RefreshCw,
  RotateCw,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import { SecretOnceBlock } from "@neuronection/assistant-ui/secret-once-block";

import * as mcpApi from "@/api/mcp";
import type { McpClientBindingView } from "@/api/mcp";
import { asMcpApiError } from "@/api/mcp";
import { Badge, Button, ConfirmationModal } from "@/components/ui";
import { SettingsSectionCard } from "@/components/settings/SettingsSectionCard";
import { formatDateTime } from "@/lib/format";

function isExpired(expiresAt: string | null): boolean {
  if (!expiresAt) return false;
  const time = Date.parse(expiresAt);
  return Number.isFinite(time) && time <= Date.now();
}

function errorKey(code: string): string {
  if (code === "offline") return "toolsSettings.connectedClients.errors.offline";
  if (code === "rate_limited") return "toolsSettings.connectedClients.errors.rateLimited";
  if (code === "admin_disabled") return "toolsSettings.connectedClients.errors.adminDisabled";
  if (code === "wrong_profile") return "toolsSettings.connectedClients.errors.wrongProfile";
  return "toolsSettings.connectedClients.errors.generic";
}

/**
 * Deprecated legacy MCP token admin panel (plan 258 T3.3c).
 *
 * Legacy `mcp_tokens` were migrated into local-only bindings. This panel is
 * split out of the old combined MCP server section: it keeps rotate/revoke
 * for migrated legacy tokens with an explicit migration notice and never
 * offers minting a new legacy token (use Connected clients instead). The
 * legacy `/api/v1/ai/mcp/tokens` backend compatibility alias still exists
 * for the deprecation window; this UI does not expose its mint action. The
 * system policy/tools/audit surface lives in `McpServerAdminSection`; the
 * external `/api/v1/ai/mcp/servers*` client bridge stays its own panel.
 */
export function McpServerSection() {
  const { t } = useTranslation();
  const [tokens, setTokens] = useState<McpClientBindingView[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ReturnType<typeof asMcpApiError> | null>(null);
  const [actionError, setActionError] = useState<ReturnType<typeof asMcpApiError> | null>(null);
  const [busy, setBusy] = useState("");
  const [confirmAction, setConfirmAction] = useState<
    { kind: "rotate" | "revoke"; token: McpClientBindingView } | null
  >(null);
  const [rotateResult, setRotateResult] = useState<{ token: string; label: string } | null>(null);
  const [revokedNotice, setRevokedNotice] = useState("");

  const reload = useCallback(async () => {
    setLoading(true);
    try {
      const rows = await mcpApi.fetchMcpAdminLegacyTokens();
      setTokens(rows);
      setError(null);
    } catch (err) {
      setError(asMcpApiError(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  const performConfirmed = async () => {
    if (!confirmAction) return;
    const { kind, token } = confirmAction;
    setBusy(`${kind}-${token.id}`);
    setActionError(null);
    setRevokedNotice("");
    try {
      if (kind === "rotate") {
        const minted = await mcpApi.rotateMcpAdminLegacyToken(token.id);
        setRotateResult({
          token: minted.token,
          label: minted.label || token.label || t("toolsSettings.mcpLegacy.untitled"),
        });
        await reload();
      } else {
        await mcpApi.revokeMcpAdminLegacyToken(token.id);
        const now = new Date().toISOString();
        setTokens((rows) =>
          rows.map((row) =>
            row.id === token.id ? { ...row, active: false, revoked_at: row.revoked_at ?? now } : row,
          ),
        );
        setRevokedNotice(token.label || t("toolsSettings.mcpLegacy.untitled"));
      }
      setConfirmAction(null);
    } catch (err) {
      setActionError(asMcpApiError(err));
      setConfirmAction(null);
    } finally {
      setBusy("");
    }
  };

  const confirmTitle = confirmAction
    ? t(
        confirmAction.kind === "rotate"
          ? "toolsSettings.mcpLegacy.confirm.rotateTitle"
          : "toolsSettings.mcpLegacy.confirm.revokeTitle",
        { label: confirmAction.token.label || t("toolsSettings.mcpLegacy.untitled") },
      )
    : "";
  const confirmDescription = confirmAction
    ? t(
        confirmAction.kind === "rotate"
          ? "toolsSettings.mcpLegacy.confirm.rotateBody"
          : "toolsSettings.mcpLegacy.confirm.revokeBody",
      )
    : "";

  return (
    <div data-testid="mcp-legacy-section">
      <SettingsSectionCard
        name="mcp-legacy"
        title={t("toolsSettings.mcpLegacy.title")}
        description={t("toolsSettings.mcpLegacy.hint")}
        icon={KeyRound}
        adminOnly
        badges={
          tokens.length > 0 ? (
            <Badge variant="warning">{tokens.length}</Badge>
          ) : null
        }
        actions={
          <Button
            size="sm"
            variant="ghost"
            className="min-h-11"
            onClick={() => void reload()}
            data-testid="mcp-legacy-refresh"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden />
            {t("toolsSettings.mcpLegacy.refresh")}
          </Button>
        }
      >
        <div className="space-y-3">
          <div
            className="flex items-start gap-2 rounded-lg border border-[color-mix(in_srgb,var(--as-warning)_45%,var(--as-border))] bg-[color-mix(in_srgb,var(--as-warning)_14%,var(--as-surface-raised))] p-3 text-xs text-[var(--as-fg)]"
            role="note"
            data-testid="mcp-legacy-migration-notice"
          >
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-[var(--as-warning)]" aria-hidden />
            <div className="space-y-1">
              <p className="font-medium">{t("toolsSettings.mcpLegacy.migrationTitle")}</p>
              <p className="text-[var(--as-muted-fg)]">
                {t("toolsSettings.mcpLegacy.migrationNotice")}
              </p>
            </div>
          </div>

          {actionError ? (
            <div role="alert" className="space-y-1" data-testid="mcp-legacy-action-error">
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

          {revokedNotice ? (
            <p className="text-xs text-[var(--as-success)]" role="status" data-testid="mcp-legacy-revoked-notice">
              {t("toolsSettings.mcpLegacy.revokedNotice", { label: revokedNotice })}
            </p>
          ) : null}

          {rotateResult ? (
            <div
              className="space-y-2 rounded-lg border border-[color-mix(in_srgb,var(--as-warning)_45%,var(--as-border))] bg-[color-mix(in_srgb,var(--as-warning)_14%,var(--as-surface-raised))] p-3"
              data-testid="mcp-legacy-rotate-result"
            >
              <SecretOnceBlock
                secret={rotateResult.token}
                warning={t("toolsSettings.connectedClients.connect.tokenWarning")}
                copyLabel={t("toolsSettings.connectedClients.connect.copyToken")}
                copiedLabel={t("toolsSettings.connectedClients.copied")}
                testId="mcp-legacy-rotated-secret"
              />
              <Button
                size="sm"
                variant="ghost"
                className="min-h-11"
                onClick={() => setRotateResult(null)}
              >
                {t("toolsSettings.connectedClients.dismiss")}
              </Button>
            </div>
          ) : null}

          {loading ? (
            <p
              className="flex items-center gap-2 text-xs text-[var(--as-muted-fg)]"
              role="status"
              data-testid="mcp-legacy-loading"
            >
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
              {t("toolsSettings.mcpLegacy.loading")}
            </p>
          ) : error ? (
            <div role="alert" className="space-y-2" data-testid="mcp-error">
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
                data-testid="mcp-legacy-retry"
              >
                {t("toolsSettings.connectedClients.retry")}
              </Button>
            </div>
          ) : tokens.length === 0 ? (
            <p className="text-xs text-[var(--as-muted-fg)]" data-testid="mcp-legacy-empty">
              {t("toolsSettings.mcpLegacy.empty")}
            </p>
          ) : (
            <ul className="divide-y divide-[var(--as-border)] rounded-lg border border-[var(--as-border)]">
              {tokens.map((token) => {
                const label = token.label || t("toolsSettings.mcpLegacy.untitled");
                const revoked = !token.active || Boolean(token.revoked_at);
                const expired = isExpired(token.expires_at);
                return (
                  <li
                    key={token.id}
                    className="flex flex-wrap items-center gap-2 px-3 py-2 text-xs"
                    data-testid={`mcp-legacy-token-${token.id}`}
                  >
                    <KeyRound className="h-4 w-4 text-[var(--as-muted-fg)]" aria-hidden />
                    <span className="font-medium text-[var(--as-fg)]">
                      <bdi>{label}</bdi>
                    </span>
                    <span className="rounded bg-[var(--as-muted)] px-1.5 py-0.5 text-[10px] text-[var(--as-fg)]" dir="ltr">
                      <bdi>{token.scopes.join(" + ") || t("toolsSettings.mcpLegacy.noScopes")}</bdi>
                    </span>
                    {revoked ? (
                      <Badge variant="outline" data-testid={`mcp-legacy-status-revoked-${token.id}`}>
                        {t("toolsSettings.mcpLegacy.statusRevoked")}
                      </Badge>
                    ) : expired ? (
                      <Badge variant="warning" data-testid={`mcp-legacy-status-expired-${token.id}`}>
                        {t("toolsSettings.mcpLegacy.statusExpired")}
                      </Badge>
                    ) : (
                      <Badge variant="success" data-testid={`mcp-legacy-status-active-${token.id}`}>
                        {t("toolsSettings.mcpLegacy.statusActive")}
                      </Badge>
                    )}
                    {token.legacy_local_only || token.expiry_warning ? (
                      <Badge variant="warning" data-testid={`mcp-legacy-status-legacy-${token.id}`}>
                        {t("toolsSettings.mcpLegacy.legacyBadge")}
                      </Badge>
                    ) : null}
                    <span className="text-[11px] text-[var(--as-muted-fg)]">
                      {t("toolsSettings.mcpLegacy.lastUsed")}:{" "}
                      {token.last_used_at ? formatDateTime(token.last_used_at) : "—"}
                    </span>
                    <span className="ms-auto flex items-center gap-1">
                      {!revoked ? (
                        <>
                          <Button
                            size="sm"
                            variant="ghost"
                            className="min-h-11"
                            disabled={busy === `rotate-${token.id}`}
                            data-testid={`mcp-legacy-rotate-${token.id}`}
                            onClick={() => setConfirmAction({ kind: "rotate", token })}
                          >
                            <RotateCw className="h-4 w-4" aria-hidden />
                            {t("toolsSettings.mcpLegacy.rotate")}
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            className="min-h-11"
                            disabled={busy === `revoke-${token.id}`}
                            data-testid={`mcp-legacy-revoke-${token.id}`}
                            onClick={() => setConfirmAction({ kind: "revoke", token })}
                          >
                            <Trash2 className="h-4 w-4" aria-hidden />
                            {t("toolsSettings.mcpLegacy.revoke")}
                          </Button>
                        </>
                      ) : null}
                    </span>
                    {token.migration_notice || token.expiry_warning ? (
                      <p className="w-full text-[11px] text-[var(--as-warning)]">
                        {token.migration_notice ?? t("toolsSettings.mcpLegacy.legacyWarning")}
                      </p>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </SettingsSectionCard>

      <ConfirmationModal
        open={confirmAction !== null}
        onOpenChange={(open) => {
          if (!open) setConfirmAction(null);
        }}
        title={confirmTitle}
        description={confirmDescription}
        confirmLabel={
          confirmAction?.kind === "rotate"
            ? t("toolsSettings.mcpLegacy.rotate")
            : t("toolsSettings.mcpLegacy.revoke")
        }
        cancelLabel={t("toolsSettings.connectedClients.confirm.cancel")}
        destructive
        busy={busy !== ""}
        icon={confirmAction?.kind === "rotate" ? RotateCw : Trash2}
        closeLabel={t("toolsSettings.connectedClients.connect.close")}
        onConfirm={() => void performConfirmed()}
      />
    </div>
  );
}

export default McpServerSection;
