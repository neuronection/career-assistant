import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Bot,
  KeyRound,
  Loader2,
  RefreshCw,
  RotateCw,
  ScrollText,
  Trash2,
} from "lucide-react";

import * as mcpApi from "@/api/mcp";
import type {
  McpAdminAuditRow,
  McpAdminStatus,
  McpClientBindingView,
} from "@/api/mcp";
import { asMcpApiError } from "@/api/mcp";
import {
  approveProfileProposal,
  fetchProfileProposals,
  rejectProfileProposal,
} from "@/api/profileProposals";
import { Badge, Button, ConfirmationModal } from "@/components/ui";
import { SwitchRow } from "@/components/ui/switch-row";
import { SecretOnceBlock } from "@neuronection/assistant-ui/secret-once-block";
import { SettingsSectionCard } from "@/components/settings/SettingsSectionCard";
import { McpServerSection } from "@/components/settings/McpServerSection";
import { formatDateTime } from "@/lib/format";
import type { ProfileProposalCardData } from "@/types";

function errorKey(code: string): string {
  if (code === "offline") return "toolsSettings.connectedClients.errors.offline";
  if (code === "rate_limited") return "toolsSettings.connectedClients.errors.rateLimited";
  if (code === "admin_disabled") return "toolsSettings.connectedClients.errors.adminDisabled";
  if (code === "wrong_profile") return "toolsSettings.connectedClients.errors.wrongProfile";
  return "toolsSettings.connectedClients.errors.generic";
}

/**
 * System admin MCP server policy/status/tools/audit + all-client management
 * (plan 258 T3.3c). Rendered inside the single Connected clients page for
 * admins; the deprecated legacy-token panel stays its own section
 * (`McpServerSection`) and the external `/api/v1/ai/mcp/servers*` bridge is
 * the separate `ExternalMcpBridgeSection`.
 */
export function McpServerAdminSection() {
  const { t } = useTranslation();
  const [status, setStatus] = useState<McpAdminStatus | null>(null);
  const [clients, setClients] = useState<McpClientBindingView[]>([]);
  const [audit, setAudit] = useState<McpAdminAuditRow[]>([]);
  const [proposals, setProposals] = useState<ProfileProposalCardData[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ReturnType<typeof asMcpApiError> | null>(null);
  const [actionError, setActionError] = useState<ReturnType<typeof asMcpApiError> | null>(null);
  const [busy, setBusy] = useState("");
  const [confirmAction, setConfirmAction] = useState<
    { kind: "rotate" | "revoke"; client: McpClientBindingView } | null
  >(null);
  const [rotateResult, setRotateResult] = useState<{ token: string; label: string } | null>(null);

  const reload = useCallback(async () => {
    setLoading(true);
    try {
      const [nextStatus, nextClients, nextAudit] = await Promise.all([
        mcpApi.fetchMcpAdminStatus(),
        mcpApi.fetchMcpAdminClients(),
        mcpApi.fetchMcpAdminAudit(),
      ]);
      setStatus(nextStatus);
      setClients(nextClients);
      setAudit(nextAudit);
      setError(null);
    } catch (err) {
      setError(asMcpApiError(err));
    } finally {
      try {
        const { proposals: rows } = await fetchProfileProposals("pending");
        setProposals(rows.filter((row) => row.source === "mcp"));
      } catch {
        setProposals([]);
      }
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  const togglePropose = async (enabled: boolean) => {
    setBusy("policy");
    setActionError(null);
    try {
      const next = await mcpApi.updateMcpAdminSettings({ propose_enabled: enabled });
      setStatus(next);
    } catch (err) {
      setActionError(asMcpApiError(err));
    } finally {
      setBusy("");
    }
  };

  const performConfirmed = async () => {
    if (!confirmAction) return;
    const { kind, client } = confirmAction;
    setBusy(`${kind}-${client.id}`);
    setActionError(null);
    try {
      if (kind === "rotate") {
        const minted = await mcpApi.rotateMcpAdminClient(client.id);
        setRotateResult({
          token: minted.token,
          label: minted.label || client.label || t("toolsSettings.connectedClients.untitled"),
        });
        await reload();
      } else {
        await mcpApi.revokeMcpAdminClient(client.id);
        const now = new Date().toISOString();
        setClients((rows) =>
          rows.map((row) =>
            row.id === client.id ? { ...row, active: false, revoked_at: row.revoked_at ?? now } : row,
          ),
        );
      }
      setConfirmAction(null);
    } catch (err) {
      setActionError(asMcpApiError(err));
      setConfirmAction(null);
    } finally {
      setBusy("");
    }
  };

  const resolveProposal = async (id: string, action: "approve" | "reject") => {
    setBusy(`${action}-${id}`);
    setActionError(null);
    try {
      if (action === "approve") await approveProfileProposal(id);
      else await rejectProfileProposal(id);
      await reload();
    } catch (err) {
      setActionError(asMcpApiError(err));
    } finally {
      setBusy("");
    }
  };

  const confirmTitle = confirmAction
    ? t(
        confirmAction.kind === "rotate"
          ? "toolsSettings.connectedClients.confirm.rotateTitle"
          : "toolsSettings.connectedClients.confirm.revokeTitle",
        { label: confirmAction.client.label || t("toolsSettings.connectedClients.untitled") },
      )
    : "";
  const confirmDescription = confirmAction
    ? t(
        confirmAction.kind === "rotate"
          ? "toolsSettings.connectedClients.confirm.rotateBody"
          : "toolsSettings.connectedClients.confirm.revokeBody",
      )
    : "";

  return (
    <div className="space-y-4" data-testid="mcp-server-section">
      <SettingsSectionCard
        name="mcp-server-admin"
        title={t("toolsSettings.mcpAdmin.title")}
        description={t("toolsSettings.mcpAdmin.hint")}
        icon={Bot}
        adminOnly
        actions={
          <Button
            size="sm"
            variant="ghost"
            className="min-h-11"
            onClick={() => void reload()}
            data-testid="mcp-admin-refresh"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden />
            {t("toolsSettings.mcpAdmin.refresh")}
          </Button>
        }
      >
        <div className="min-h-[10rem] space-y-3">
          {actionError ? (
            <div role="alert" className="space-y-1" data-testid="mcp-admin-action-error">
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
              aria-busy="true"
              data-testid="mcp-admin-loading"
            >
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
              {t("toolsSettings.mcpAdmin.loading")}
            </p>
          ) : error ? (
            <div role="alert" className="space-y-2" data-testid="mcp-admin-error">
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
                data-testid="mcp-admin-retry"
              >
                {t("toolsSettings.connectedClients.retry")}
              </Button>
            </div>
          ) : status ? (
            <>
              <div className="space-y-2 rounded-lg border border-[var(--as-border)] bg-[var(--as-muted)] p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-medium text-[var(--as-fg)]">
                    {t("toolsSettings.mcpAdmin.endpoint")}
                  </span>
                  <Badge variant="secondary">{status.transport}</Badge>
                </div>
                <code
                  className="block min-w-0 truncate rounded bg-[var(--as-surface-raised)] px-2 py-1 text-xs text-[var(--as-fg)]"
                  data-testid="mcp-admin-endpoint"
                  dir="ltr"
                >
                  <bdi>{status.endpoint}</bdi>
                </code>
                <p className="text-[11px] text-[var(--as-muted-fg)]">
                  {t("toolsSettings.mcpAdmin.alias", { alias: status.local_alias })}
                </p>
                <div
                  className="flex flex-wrap items-center gap-2 text-xs"
                  data-testid="mcp-remote-status"
                  data-remote-enabled={status.remote_enabled ? "true" : "false"}
                >
                  <Badge variant={status.remote_enabled ? "warning" : "outline"}>
                    {status.remote_enabled
                      ? t("toolsSettings.mcpAdmin.remoteOnBadge")
                      : t("toolsSettings.mcpAdmin.remoteOffBadge")}
                  </Badge>
                  <span className="text-[var(--as-muted-fg)]">
                    {status.remote_enabled
                      ? t("toolsSettings.mcpAdmin.remoteOnHint")
                      : t("toolsSettings.mcpAdmin.remoteOffHint")}
                  </span>
                </div>
                <SwitchRow
                  label={t("toolsSettings.mcpAdmin.proposeTitle")}
                  checked={status.propose_enabled}
                  disabled={busy === "policy"}
                  currentValue={t(
                    status.propose_enabled
                      ? "toolsSettings.mcpAdmin.proposeOn"
                      : "toolsSettings.mcpAdmin.proposeOff",
                  )}
                  onCheckedChange={(next) => void togglePropose(next)}
                  data-testid="mcp-propose-toggle"
                />
                {!status.propose_enabled ? (
                  <p className="text-[11px] text-[var(--as-warning)]" data-testid="mcp-admin-disabled-note">
                    {t("toolsSettings.mcpAdmin.adminDisabledNote")}
                  </p>
                ) : null}
                <p className="text-[11px] text-[var(--as-muted-fg)]">
                  {t("toolsSettings.mcpAdmin.counts", {
                    active: status.active_tokens,
                    legacy: status.legacy_tokens,
                  })}
                </p>
              </div>

              {rotateResult ? (
                <div
                  className="space-y-2 rounded-lg border border-[color-mix(in_srgb,var(--as-warning)_45%,var(--as-border))] bg-[color-mix(in_srgb,var(--as-warning)_14%,var(--as-surface-raised))] p-3"
                  data-testid="mcp-admin-rotate-result"
                >
                  <SecretOnceBlock
                    secret={rotateResult.token}
                    warning={t("toolsSettings.connectedClients.connect.tokenWarning")}
                    copyLabel={t("toolsSettings.connectedClients.connect.copyToken")}
                    copiedLabel={t("toolsSettings.connectedClients.copied")}
                    testId="mcp-admin-rotated-secret"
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

              <details className="group rounded-lg border border-[var(--as-border)] p-2">
                <summary className="flex min-h-11 cursor-pointer items-center gap-1.5 text-xs font-semibold text-[var(--as-muted-fg)] hover:text-[var(--as-fg)]">
                  {t("toolsSettings.mcpAdmin.toolsTitle", { count: status.tools.length })}
                </summary>
                <ul className="mt-2 grid gap-1 sm:grid-cols-2" data-testid="mcp-admin-tools">
                  {status.tools.map((tool) => (
                    <li
                      key={tool.key}
                      className="flex items-center gap-2 rounded border border-[var(--as-border)] bg-[var(--as-surface-raised)] px-2 py-1.5 text-[11px]"
                      data-testid={`mcp-admin-tool-${tool.key}`}
                    >
                      <code className="truncate text-[var(--as-fg)]" dir="ltr">
                        <bdi>{tool.key}</bdi>
                      </code>
                      <Badge variant={tool.proposal_only ? "warning" : "secondary"}>
                        <bdi>{tool.scope}</bdi>
                      </Badge>
                    </li>
                  ))}
                </ul>
                <p className="mt-2 text-[11px] text-[var(--as-muted-fg)]">
                  {t("toolsSettings.mcpAdmin.toolsHint")}
                </p>
              </details>

              <details className="group rounded-lg border border-[var(--as-border)] p-2">
                <summary className="flex min-h-11 cursor-pointer items-center gap-1.5 text-xs font-semibold text-[var(--as-muted-fg)] hover:text-[var(--as-fg)]">
                  {t("toolsSettings.mcpAdmin.clientsTitle", { count: clients.length })}
                </summary>
                {clients.length === 0 ? (
                  <p className="mt-2 text-xs text-[var(--as-muted-fg)]" data-testid="mcp-admin-clients-empty">
                    {t("toolsSettings.mcpAdmin.noClients")}
                  </p>
                ) : (
                  <ul className="mt-2 space-y-1" data-testid="mcp-admin-clients">
                    {clients.map((client) => {
                      const revoked = !client.active || Boolean(client.revoked_at);
                      const label = client.label || t("toolsSettings.connectedClients.untitled");
                      return (
                        <li
                          key={client.id}
                          className="flex flex-wrap items-center gap-2 rounded border border-[var(--as-border)] px-2 py-1.5 text-[11px]"
                          data-testid={`mcp-admin-client-${client.id}`}
                        >
                          <KeyRound className="h-3.5 w-3.5 text-[var(--as-muted-fg)]" aria-hidden />
                          <span className="font-medium text-[var(--as-fg)]">
                            <bdi>{label}</bdi>
                          </span>
                          <Badge variant={revoked ? "outline" : "success"}>
                            {revoked
                              ? t("toolsSettings.connectedClients.status.revoked")
                              : t("toolsSettings.connectedClients.status.active")}
                          </Badge>
                          {client.legacy_local_only ? (
                            <Badge variant="warning">
                              {t("toolsSettings.mcpLegacy.legacyBadge")}
                            </Badge>
                          ) : null}
                          <span className="ms-auto flex items-center gap-1">
                            {!revoked ? (
                              <>
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  className="min-h-11"
                                  disabled={busy === `rotate-${client.id}`}
                                  data-testid={`mcp-admin-rotate-${client.id}`}
                                  onClick={() => setConfirmAction({ kind: "rotate", client })}
                                >
                                  <RotateCw className="h-4 w-4" aria-hidden />
                                  {t("toolsSettings.connectedClients.actions.rotate")}
                                </Button>
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  className="min-h-11"
                                  disabled={busy === `revoke-${client.id}`}
                                  data-testid={`mcp-admin-revoke-${client.id}`}
                                  onClick={() => setConfirmAction({ kind: "revoke", client })}
                                >
                                  <Trash2 className="h-4 w-4" aria-hidden />
                                  {t("toolsSettings.connectedClients.actions.revoke")}
                                </Button>
                              </>
                            ) : null}
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </details>

              {proposals.length > 0 ? (
                <div className="space-y-2" data-testid="mcp-pending-proposals">
                  <h4 className="text-xs font-semibold text-[var(--as-fg)]">
                    {t("toolsSettings.mcpAdmin.pendingTitle", { count: proposals.length })}
                  </h4>
                  <ul className="space-y-1">
                    {proposals.map((proposal) => (
                      <li
                        key={proposal.id}
                        className="rounded border border-[var(--as-border)] bg-[var(--as-surface-raised)] px-3 py-2 text-xs"
                        data-testid={`mcp-proposal-${proposal.id}`}
                      >
                        <div className="flex items-center gap-2">
                          <span className="font-medium text-[var(--as-fg)]">{proposal.title}</span>
                          <span className="ms-auto text-[10px] text-[var(--as-muted-fg)]">
                            {proposal.origin?.token_label
                              ? t("toolsSettings.mcpAdmin.origin", {
                                  token: proposal.origin.token_label,
                                  request: proposal.origin.request_id?.slice(0, 8) ?? "—",
                                })
                              : t("toolsSettings.mcpAdmin.originUnknown")}
                          </span>
                        </div>
                        <div className="mt-1 flex gap-2">
                          <Button
                            size="sm"
                            className="min-h-11"
                            disabled={busy === `approve-${proposal.id}`}
                            onClick={() => void resolveProposal(proposal.id, "approve")}
                            data-testid={`mcp-approve-${proposal.id}`}
                          >
                            {t("toolsSettings.mcpAdmin.approve")}
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            className="min-h-11"
                            disabled={busy === `reject-${proposal.id}`}
                            onClick={() => void resolveProposal(proposal.id, "reject")}
                            data-testid={`mcp-reject-${proposal.id}`}
                          >
                            {t("toolsSettings.mcpAdmin.reject")}
                          </Button>
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              <details className="group rounded-lg border border-[var(--as-border)] p-2">
                <summary className="flex min-h-11 cursor-pointer items-center gap-1.5 text-xs font-semibold text-[var(--as-muted-fg)] hover:text-[var(--as-fg)]">
                  {t("toolsSettings.mcpAdmin.auditTitle")}
                </summary>
                <div className="mt-2 space-y-2">
                  <p className="text-[11px] text-[var(--as-muted-fg)]">
                    {t("toolsSettings.mcpAdmin.auditHint")}
                  </p>
                  {audit.length === 0 ? (
                    <p className="text-xs text-[var(--as-muted-fg)]" data-testid="mcp-admin-audit-empty">
                      {t("toolsSettings.mcpAdmin.noAudit")}
                    </p>
                  ) : (
                    <ul
                      className="divide-y divide-[var(--as-border)] rounded-lg border border-[var(--as-border)] text-[11px]"
                      data-testid="mcp-admin-audit"
                    >
                      {audit.map((row) => (
                        <li
                          key={row.id}
                          className="flex flex-wrap items-center gap-2 px-3 py-1.5"
                          data-testid={`mcp-admin-audit-row-${row.id}`}
                        >
                          <ScrollText className="h-3.5 w-3.5 text-[var(--as-muted-fg)]" aria-hidden />
                          <code className="font-medium text-[var(--as-fg)]" dir="ltr">
                            <bdi>{row.tool ?? "—"}</bdi>
                          </code>
                          <span className="text-[var(--as-muted-fg)]">
                            <bdi>{row.label}</bdi>
                          </span>
                          <Badge variant={row.status === "ok" ? "success" : "outline"}>
                            <bdi>{row.status}</bdi>
                          </Badge>
                          <span className="ms-auto text-[var(--as-muted-fg)]">
                            {row.created_at ? formatDateTime(row.created_at) : "—"}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </details>
            </>
          ) : null}
        </div>
      </SettingsSectionCard>

      <McpServerSection />

      <ConfirmationModal
        open={confirmAction !== null}
        onOpenChange={(open) => {
          if (!open) setConfirmAction(null);
        }}
        title={confirmTitle}
        description={confirmDescription}
        confirmLabel={
          confirmAction?.kind === "rotate"
            ? t("toolsSettings.connectedClients.actions.rotate")
            : t("toolsSettings.connectedClients.actions.revoke")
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

export default McpServerAdminSection;
