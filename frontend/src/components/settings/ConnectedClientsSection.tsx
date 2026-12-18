import { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Check,
  Copy,
  KeyRound,
  Loader2,
  Plus,
  RefreshCw,
  RotateCw,
  ScrollText,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import { SecretOnceBlock } from "@neuronection/assistant-ui/secret-once-block";

import * as mcpApi from "@/api/mcp";
import type {
  McpClientBindingView,
  McpClientAuditRow,
  McpErrorCode,
  McpPairCode,
} from "@/api/mcp";
import { asMcpApiError } from "@/api/mcp";
import { listProfiles, type ProfileSummary } from "@/api/profiles";
import { Badge, Button, ConfirmationModal, Modal, ModalContent, ModalDescription, ModalFooter, ModalHeader, ModalTitle } from "@/components/ui";
import { SettingsSectionCard } from "@/components/settings/SettingsSectionCard";
import { copyText } from "@/lib/clipboard";
import { formatDateTime } from "@/lib/format";

const MCP_ENDPOINT = "/api/v1/mcp-server";

type ErrorStateKind =
  | "offline"
  | "unsupported"
  | "wrong_profile"
  | "admin_disabled"
  | "forbidden"
  | "error";

interface LoadError {
  kind: ErrorStateKind;
  error: ReturnType<typeof asMcpApiError>;
}

// Forward-compatible contract states: `admin_disabled` and `wrong_profile`
// are mapped from structured 403 details / status messages. The shipped T3.2
// backend does not yet emit a structured admin_disabled error (profile denial
// is inferred from a 403 message); a backend follow-up should emit both codes.
function loadErrorKind(error: ReturnType<typeof asMcpApiError>): ErrorStateKind {
  if (error.code === "offline") return "offline";
  if (
    error.code === "unsupported" ||
    error.code === "not_found" ||
    error.status === 404 ||
    error.status === 405 ||
    error.status === 501
  ) {
    return "unsupported";
  }
  if (error.code === "wrong_profile") return "wrong_profile";
  if (error.code === "admin_disabled") return "admin_disabled";
  if (error.code === "forbidden" || error.code === "unauthenticated") return "forbidden";
  return "error";
}

function errorKey(kind: ErrorStateKind): string {
  return `toolsSettings.connectedClients.states.${kind}`;
}

function actionErrorKey(code: McpErrorCode): string {
  if (code === "admin_disabled") return "toolsSettings.connectedClients.errors.adminDisabled";
  if (code === "wrong_profile") return "toolsSettings.connectedClients.errors.wrongProfile";
  if (code === "offline") return "toolsSettings.connectedClients.errors.offline";
  if (code === "rate_limited") return "toolsSettings.connectedClients.errors.rateLimited";
  if (code === "expired") return "toolsSettings.connectedClients.errors.expired";
  if (code === "revoked") return "toolsSettings.connectedClients.errors.revoked";
  return "toolsSettings.connectedClients.errors.generic";
}

function endpointText(): string {
  if (typeof window === "undefined") return MCP_ENDPOINT;
  return `${window.location.origin}${MCP_ENDPOINT}`;
}

function clientSnippet(endpoint: string): string {
  return JSON.stringify(
    {
      mcpServers: {
        "career-assistant": {
          command: "npx",
          args: [
            "-y",
            "mcp-remote",
            endpoint,
            "--header",
            "Authorization: Bearer YOUR_MCP_TOKEN",
          ],
        },
      },
    },
    null,
    2,
  );
}

const EXCHANGE_SNIPPET = [
  "POST /api/v1/me/mcp-clients/exchange",
  "Content-Type: application/json",
  "",
  '{"code": "<one-time pairing code>"}',
].join("\n");

function parseExpiryDays(raw: string): { days: number | null; valid: boolean } {
  const trimmed = raw.trim();
  // Only an explicitly blank field means "no expiry" (documented in the
  // field hint). Any non-empty value must be a whole number in 1..365, so a
  // typo like 0/500/abc can never silently create a non-expiring credential.
  if (!trimmed) return { days: null, valid: true };
  if (!/^\d+$/.test(trimmed)) return { days: null, valid: false };
  const value = Number.parseInt(trimmed, 10);
  if (!Number.isFinite(value) || value < 1 || value > 365) {
    return { days: null, valid: false };
  }
  return { days: value, valid: true };
}

function isExpired(expiresAt: string | null): boolean {
  if (!expiresAt) return false;
  const time = Date.parse(expiresAt);
  return Number.isFinite(time) && time <= Date.now();
}

function formatDateOrDash(value: string | null): string {
  return value ? formatDateTime(value) : "—";
}

function allowlistSummary(client: McpClientBindingView): string {
  const courses = client.allowlist?.course_ids ?? [];
  const nodes = client.allowlist?.node_ids ?? [];
  const parts: string[] = [];
  if (courses.length > 0) parts.push(`courses:${courses.join(",")}`);
  if (nodes.length > 0) parts.push(`nodes:${nodes.join(",")}`);
  return parts.join(" · ");
}

function ClientAuditPanel({
  client,
}: {
  client: McpClientBindingView;
}) {
  const { t } = useTranslation();
  const [rows, setRows] = useState<McpClientAuditRow[] | null>(null);
  const [error, setError] = useState<ReturnType<typeof asMcpApiError> | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const next = await mcpApi.fetchMcpClientAudit(client.id);
      setRows(next);
      setError(null);
    } catch (err) {
      setError(asMcpApiError(err));
    } finally {
      setLoading(false);
    }
  }, [client.id]);

  useEffect(() => {
    void load();
  }, [load]);

  const label = client.label || t("toolsSettings.connectedClients.untitled");
  return (
    <div
      className="mt-2 rounded-lg border border-[var(--as-border)] bg-[var(--as-muted)] p-2 text-xs"
      data-testid={`connected-audit-${client.id}`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="font-medium text-[var(--as-fg)]">
          {t("toolsSettings.connectedClients.audit.title")}
        </span>
        <Button
          size="sm"
          variant="ghost"
          className="min-h-11"
          onClick={() => void load()}
          data-testid={`connected-audit-refresh-${client.id}`}
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden />
          {t("toolsSettings.connectedClients.audit.refresh")}
        </Button>
      </div>
      {loading ? (
        <p className="mt-2 flex items-center gap-1.5 text-[var(--as-muted-fg)]" role="status">
          <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
          {t("toolsSettings.connectedClients.audit.loading")}
        </p>
      ) : error ? (
        <div className="mt-2 space-y-1" role="alert">
          <p className="text-[var(--as-danger)]" data-testid={`connected-audit-error-${client.id}`}>
            {t(actionErrorKey(error.code))}
          </p>
          {error.requestId ? (
            <p className="text-[var(--as-muted-fg)]">
              {t("toolsSettings.connectedClients.errors.requestId", { id: error.requestId })}
            </p>
          ) : null}
        </div>
      ) : !rows || rows.length === 0 ? (
        <p className="mt-2 text-[var(--as-muted-fg)]" data-testid={`connected-audit-empty-${client.id}`}>
          {t("toolsSettings.connectedClients.audit.empty")}
        </p>
      ) : (
        <ul className="mt-2 space-y-1" data-testid={`connected-audit-rows-${client.id}`}>
          {rows.map((row) => (
            <li
              key={row.id}
              className="flex flex-wrap items-center gap-2 rounded bg-[var(--as-surface-raised)] px-2 py-1"
              data-testid={`connected-audit-row-${row.id}`}
            >
              <code className="text-[var(--as-fg)]" dir="ltr">
                <bdi>{row.tool ?? "—"}</bdi>
              </code>
              <Badge variant={row.outcome === "ok" ? "success" : "outline"}>
                <bdi>{row.outcome}</bdi>
              </Badge>
              <span className="text-[var(--as-muted-fg)]">
                <bdi>{label}</bdi>
              </span>
              <span className="ms-auto text-[var(--as-muted-fg)]">
                {formatDateOrDash(row.created_at)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function ConnectDialog({
  open,
  onOpenChange,
  onChanged,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onChanged: () => void;
}) {
  const { t } = useTranslation();
  const [label, setLabel] = useState("");
  const [propose, setPropose] = useState(false);
  const [expiresDays, setExpiresDays] = useState("");
  const [busy, setBusy] = useState<"pair" | "create" | "">("");
  const [error, setError] = useState<ReturnType<typeof asMcpApiError> | null>(null);
  const [result, setResult] = useState<
    | { kind: "pair"; pair: McpPairCode }
    | { kind: "token"; token: string; label: string }
    | null
  >(null);
  const [copied, setCopied] = useState("");
  const endpoint = useMemo(() => endpointText(), []);
  const snippetText = useMemo(() => clientSnippet(endpoint), [endpoint]);
  const expiry = useMemo(() => parseExpiryDays(expiresDays), [expiresDays]);

  const close = () => {
    setResult(null);
    setError(null);
    setLabel("");
    setPropose(false);
    setExpiresDays("");
    onOpenChange(false);
  };

  const resetResult = () => {
    setResult(null);
    setCopied("");
  };

  const payload = () => ({
    label: label.trim(),
    scopes: propose ? ["career.read", "career.propose"] : ["career.read"],
    expires_in_days: expiry.days,
  });

  const submit = async (kind: "pair" | "create") => {
    if (!expiry.valid) return;
    setBusy(kind);
    setError(null);
    setResult(null);
    try {
      if (kind === "pair") {
        const pair = await mcpApi.pairMcpClient(payload());
        setResult({ kind: "pair", pair });
      } else {
        const minted = await mcpApi.createMcpClient(payload());
        setResult({
          kind: "token",
          token: minted.token,
          label: minted.label || label.trim(),
        });
      }
      onChanged();
    } catch (err) {
      setError(asMcpApiError(err));
    } finally {
      setBusy("");
    }
  };

  const copy = async (key: string, text: string) => {
    await copyText(text);
    setCopied(key);
  };

  return (
    <Modal open={open} onOpenChange={(next) => (next ? onOpenChange(true) : close())}>
      <ModalContent size="md" aria-describedby={undefined} closeLabel={t("toolsSettings.connectedClients.connect.close")}>
        <ModalHeader>
          <ModalTitle>{t("toolsSettings.connectedClients.connect.title")}</ModalTitle>
          <ModalDescription>{t("toolsSettings.connectedClients.connect.description")}</ModalDescription>
        </ModalHeader>
        <div className="space-y-4 p-6 pt-2" data-testid="connected-connect-dialog">
          {result ? (
            <div className="space-y-3">
              {result.kind === "pair" ? (
                <div data-testid="connected-pair-result">
                  <SecretOnceBlock
                    secret={result.pair.code}
                    warning={t("toolsSettings.connectedClients.connect.pairWarning", {
                      minutes: Math.ceil(result.pair.expires_in / 60),
                    })}
                    copyLabel={t("toolsSettings.connectedClients.connect.copyCode")}
                    copiedLabel={t("toolsSettings.connectedClients.copied")}
                    testId="connected-pairing-secret"
                  />
                </div>
              ) : (
                <div data-testid="connected-token-result">
                  <SecretOnceBlock
                    secret={result.token}
                    warning={t("toolsSettings.connectedClients.connect.tokenWarning")}
                    copyLabel={t("toolsSettings.connectedClients.connect.copyToken")}
                    copiedLabel={t("toolsSettings.connectedClients.copied")}
                    testId="connected-minted-secret"
                  />
                </div>
              )}
              {result.kind === "pair" ? (
                <div className="space-y-1" data-testid="connected-pairing-guidance">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-medium text-[var(--as-fg)]">
                      {t("toolsSettings.connectedClients.connect.pairExchangeTitle")}
                    </span>
                    <Button
                      size="sm"
                      variant="outline"
                      className="min-h-11"
                      data-testid="connected-copy-exchange-snippet"
                      onClick={() => void copy("exchange", EXCHANGE_SNIPPET)}
                    >
                      {copied === "exchange" ? (
                        <Check className="h-4 w-4" aria-hidden />
                      ) : (
                        <Copy className="h-4 w-4" aria-hidden />
                      )}
                      {t("toolsSettings.connectedClients.connect.copySnippet")}
                    </Button>
                  </div>
                  <pre
                    className="overflow-x-auto rounded-lg bg-[var(--as-muted)] p-3 text-[11px] text-[var(--as-fg)]"
                    data-testid="connected-exchange-snippet"
                    dir="ltr"
                  >
                    {EXCHANGE_SNIPPET}
                  </pre>
                  <p className="text-[11px] text-[var(--as-muted-fg)]">
                    {t("toolsSettings.connectedClients.connect.pairExchangeHint")}
                  </p>
                </div>
              ) : (
                <div className="space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-medium text-[var(--as-fg)]">
                      {t("toolsSettings.connectedClients.connect.snippetTitle")}
                    </span>
                    <Button
                      size="sm"
                      variant="outline"
                      className="min-h-11"
                      data-testid="connected-copy-snippet"
                      onClick={() => void copy("snippet", snippetText)}
                    >
                      {copied === "snippet" ? (
                        <Check className="h-4 w-4" aria-hidden />
                      ) : (
                        <Copy className="h-4 w-4" aria-hidden />
                      )}
                      {t("toolsSettings.connectedClients.connect.copySnippet")}
                    </Button>
                  </div>
                  <pre
                    className="overflow-x-auto rounded-lg bg-[var(--as-muted)] p-3 text-[11px] text-[var(--as-fg)]"
                    data-testid="connected-snippet"
                    dir="ltr"
                  >
                    {snippetText}
                  </pre>
                  <p className="text-[11px] text-[var(--as-muted-fg)]">
                    {t("toolsSettings.connectedClients.connect.snippetHint")}
                  </p>
                </div>
              )}
              <p className="text-xs text-[var(--as-muted-fg)]">
                {t("toolsSettings.connectedClients.connect.disclosure")}
              </p>
              <ModalFooter className="p-0">
                <Button variant="outline" className="min-h-11" onClick={resetResult}>
                  {t("toolsSettings.connectedClients.connect.createAnother")}
                </Button>
                <Button className="min-h-11" onClick={close} data-testid="connected-connect-done">
                  {t("toolsSettings.connectedClients.connect.done")}
                </Button>
              </ModalFooter>
            </div>
          ) : (
            <>
              <div
                className="flex flex-wrap items-center gap-2"
                role="group"
                aria-label={t("toolsSettings.connectedClients.connect.tabsAria")}
              >
                <Button
                  size="sm"
                  variant="default"
                  className="min-h-11"
                  aria-pressed="true"
                  data-testid="connected-local-tab"
                >
                  {t("toolsSettings.connectedClients.connect.localTab")}
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  className="min-h-11"
                  disabled
                  aria-disabled="true"
                  data-testid="connected-remote-tab"
                >
                  {t("toolsSettings.connectedClients.connect.remoteTab")}
                </Button>
              </div>
              <p className="text-xs text-[var(--as-muted-fg)]" data-testid="connected-remote-disabled">
                {t("toolsSettings.connectedClients.connect.remoteDisabled")}
              </p>
              <p className="rounded-lg border border-[var(--as-border)] bg-[var(--as-muted)] p-2 text-xs text-[var(--as-muted-fg)]">
                {t("toolsSettings.connectedClients.connect.disclosure")}
              </p>
              <label className="block text-xs font-medium text-[var(--as-fg)]">
                <span>{t("toolsSettings.connectedClients.connect.labelLabel")}</span>
                <input
                  value={label}
                  onChange={(event) => setLabel(event.target.value)}
                  placeholder={t("toolsSettings.connectedClients.connect.labelPlaceholder")}
                  className="mt-1 min-h-11 w-full rounded-lg border border-[var(--as-border)] bg-[var(--as-surface-raised)] px-3 py-2 text-sm text-[var(--as-fg)]"
                  data-testid="connected-client-label"
                  autoComplete="off"
                />
              </label>
              <fieldset className="space-y-2">
                <legend className="text-xs font-medium text-[var(--as-fg)]">
                  {t("toolsSettings.connectedClients.connect.scopesLabel")}
                </legend>
                <label className="flex min-h-11 items-center gap-2 rounded border border-[var(--as-border)] px-3 text-sm text-[var(--as-fg)]">
                  <input
                    type="checkbox"
                    checked
                    disabled
                    readOnly
                    data-testid="connected-scope-read"
                  />
                  <code dir="ltr">career.read</code>
                  <span className="text-xs text-[var(--as-muted-fg)]">
                    {t("toolsSettings.connectedClients.scope.readHint")}
                  </span>
                </label>
                <label className="flex min-h-11 items-center gap-2 rounded border border-[var(--as-border)] px-3 text-sm text-[var(--as-fg)]">
                  <input
                    type="checkbox"
                    checked={propose}
                    onChange={(event) => setPropose(event.target.checked)}
                    data-testid="connected-scope-propose"
                  />
                  <code dir="ltr">career.propose</code>
                  <span className="text-xs text-[var(--as-muted-fg)]">
                    {t("toolsSettings.connectedClients.scope.proposeHint")}
                  </span>
                </label>
              </fieldset>
              <label className="block text-xs font-medium text-[var(--as-fg)]">
                <span>{t("toolsSettings.connectedClients.connect.expiryLabel")}</span>
                <input
                  type="text"
                  inputMode="numeric"
                  value={expiresDays}
                  onChange={(event) => setExpiresDays(event.target.value)}
                  placeholder={t("toolsSettings.connectedClients.connect.expiryPlaceholder")}
                  className="mt-1 min-h-11 w-full rounded-lg border border-[var(--as-border)] bg-[var(--as-surface-raised)] px-3 py-2 text-sm text-[var(--as-fg)]"
                  data-testid="connected-expires"
                  aria-invalid={!expiry.valid}
                  aria-describedby={
                    expiry.valid
                      ? "connected-expiry-hint"
                      : "connected-expiry-hint connected-expiry-error"
                  }
                />
              </label>
              <p
                id="connected-expiry-hint"
                className="text-[11px] text-[var(--as-muted-fg)]"
                data-testid="connected-expiry-hint"
              >
                {t("toolsSettings.connectedClients.connect.expiryHint")}
              </p>
              {!expiry.valid ? (
                <p
                  id="connected-expiry-error"
                  role="alert"
                  className="text-xs text-[var(--as-danger)]"
                  data-testid="connected-expiry-error"
                >
                  {t("toolsSettings.connectedClients.connect.expiryError")}
                </p>
              ) : null}
              <p className="text-[11px] text-[var(--as-muted-fg)]">
                {t("toolsSettings.connectedClients.connect.pairingHint")}
              </p>
              {error ? (
                <div className="space-y-1 rounded border border-[var(--as-border)] p-2" role="alert">
                  <p
                    className="text-xs text-[var(--as-danger)]"
                    data-testid="connected-connect-error"
                    data-error-code={error.code}
                  >
                    {t(actionErrorKey(error.code))}
                  </p>
                  {error.requestId ? (
                    <p className="text-[11px] text-[var(--as-muted-fg)]">
                      {t("toolsSettings.connectedClients.errors.requestId", { id: error.requestId })}
                    </p>
                  ) : null}
                </div>
              ) : null}
              <ModalFooter className="p-0">
                <Button variant="outline" className="min-h-11" onClick={close} disabled={busy !== ""}>
                  {t("toolsSettings.connectedClients.connect.cancel")}
                </Button>
                <Button
                  variant="outline"
                  className="min-h-11"
                  loading={busy === "create"}
                  disabled={busy !== "" || !expiry.valid}
                  onClick={() => void submit("create")}
                  data-testid="connected-create-token"
                >
                  {t("toolsSettings.connectedClients.connect.createToken")}
                </Button>
                <Button
                  className="min-h-11"
                  loading={busy === "pair"}
                  disabled={busy !== "" || !expiry.valid}
                  onClick={() => void submit("pair")}
                  data-testid="connected-pair-button"
                >
                  {t("toolsSettings.connectedClients.connect.pairButton")}
                </Button>
              </ModalFooter>
            </>
          )}
        </div>
      </ModalContent>
    </Modal>
  );
}

export function ConnectedClientsSection() {
  const { t } = useTranslation();
  const [clients, setClients] = useState<McpClientBindingView[]>([]);
  const [profiles, setProfiles] = useState<ProfileSummary[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<LoadError | null>(null);
  const [actionError, setActionError] = useState<ReturnType<typeof asMcpApiError> | null>(null);
  const [busy, setBusy] = useState("");
  const [connectOpen, setConnectOpen] = useState(false);
  const [expandedAudit, setExpandedAudit] = useState<string | null>(null);
  const [confirmAction, setConfirmAction] = useState<
    { kind: "rotate" | "revoke"; client: McpClientBindingView } | null
  >(null);
  const [rotateResult, setRotateResult] = useState<{ token: string; label: string } | null>(null);
  const [revokedNotice, setRevokedNotice] = useState<string>("");

  const reload = useCallback(async () => {
    setLoading(true);
    try {
      const [nextClients, nextProfiles] = await Promise.all([
        mcpApi.fetchMcpClients(),
        listProfiles().catch(() => null),
      ]);
      setClients(nextClients);
      setProfiles(nextProfiles);
      setLoadError(null);
    } catch (err) {
      const mapped = asMcpApiError(err);
      setLoadError({ kind: loadErrorKind(mapped), error: mapped });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  const endpoint = useMemo(() => endpointText(), []);
  const snippetText = useMemo(() => clientSnippet(endpoint), [endpoint]);
  const [copied, setCopied] = useState("");

  const copy = async (key: string, text: string) => {
    await copyText(text);
    setCopied(key);
  };

  const profileName = (profileId: string | null): string | null => {
    if (!profileId) return null;
    return profiles?.find((profile) => profile.id === profileId)?.name ?? null;
  };

  const profileMissing = (profileId: string | null): boolean => {
    if (!profileId || profiles === null) return false;
    return !profiles.some((profile) => profile.id === profileId);
  };

  const performConfirmed = async () => {
    if (!confirmAction) return;
    const { kind, client } = confirmAction;
    const key = `${kind}-${client.id}`;
    setBusy(key);
    setActionError(null);
    setRevokedNotice("");
    try {
      if (kind === "rotate") {
        const minted = await mcpApi.rotateMcpClient(client.id);
        setRotateResult({
          token: minted.token,
          label: minted.label || client.label || t("toolsSettings.connectedClients.untitled"),
        });
        await reload();
      } else {
        await mcpApi.revokeMcpClient(client.id);
        const now = new Date().toISOString();
        setClients((rows) =>
          rows.map((row) =>
            row.id === client.id
              ? { ...row, active: false, revoked_at: row.revoked_at ?? now }
              : row,
          ),
        );
        setRevokedNotice(client.label || t("toolsSettings.connectedClients.untitled"));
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
    <div data-testid="connected-clients-section">
      <SettingsSectionCard
        name="connected-clients"
        title={t("toolsSettings.connectedClients.title")}
        description={t("toolsSettings.connectedClients.hint")}
        icon={KeyRound}
        actions={
          <Button
            size="sm"
            variant="ghost"
            className="min-h-11"
            onClick={() => void reload()}
            data-testid="connected-refresh"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden />
            {t("toolsSettings.connectedClients.refresh")}
          </Button>
        }
      >
        <div className="min-h-[12rem] space-y-3">
          <div className="space-y-2 rounded-lg border border-[var(--as-border)] bg-[var(--as-muted)] p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-medium text-[var(--as-fg)]">
                {t("toolsSettings.connectedClients.endpoint")}
              </span>
              <Button
                size="sm"
                variant="outline"
                className="min-h-11"
                data-testid="connected-copy-endpoint"
                onClick={() => void copy("endpoint", endpoint)}
              >
                {copied === "endpoint" ? (
                  <Check className="h-4 w-4" aria-hidden />
                ) : (
                  <Copy className="h-4 w-4" aria-hidden />
                )}
                {t("toolsSettings.connectedClients.copy")}
              </Button>
            </div>
            <code
              className="block min-w-0 truncate rounded bg-[var(--as-surface-raised)] px-2 py-1 text-xs text-[var(--as-fg)]"
              data-testid="connected-endpoint"
              dir="ltr"
            >
              <bdi>{endpoint}</bdi>
            </code>
            <details className="group">
              <summary className="flex min-h-11 cursor-pointer items-center gap-1.5 text-xs font-semibold text-[var(--as-muted-fg)] hover:text-[var(--as-fg)]">
                {t("toolsSettings.connectedClients.connect.snippetTitle")}
              </summary>
              <div className="mt-2 space-y-2">
                <div className="flex justify-end">
                  <Button
                    size="sm"
                    variant="outline"
                    className="min-h-11"
                    data-testid="connected-copy-setup-snippet"
                    onClick={() => void copy("setup-snippet", snippetText)}
                  >
                    {copied === "setup-snippet" ? (
                      <Check className="h-4 w-4" aria-hidden />
                    ) : (
                      <Copy className="h-4 w-4" aria-hidden />
                    )}
                    {t("toolsSettings.connectedClients.connect.copySnippet")}
                  </Button>
                </div>
                <pre
                  className="overflow-x-auto rounded-lg bg-[var(--as-muted)] p-3 text-[11px] text-[var(--as-fg)]"
                  data-testid="connected-setup-snippet"
                  dir="ltr"
                >
                  {snippetText}
                </pre>
              </div>
            </details>
            <p className="text-[11px] text-[var(--as-muted-fg)]">
              {t("toolsSettings.connectedClients.remoteOff")}
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                className="min-h-11"
                onClick={() => setConnectOpen(true)}
                data-testid="connected-connect-button"
              >
                <Plus className="h-4 w-4" aria-hidden />
                {t("toolsSettings.connectedClients.connectButton")}
              </Button>
            </div>
          </div>

          {actionError ? (
            <div
              className="space-y-1 rounded-lg border border-[color-mix(in_srgb,var(--as-danger)_40%,var(--as-border))] p-2"
              role="alert"
              data-testid="connected-action-error"
              data-error-code={actionError.code}
            >
              <p className="text-xs text-[var(--as-danger)]">
                {t(actionErrorKey(actionError.code))}
              </p>
              {actionError.requestId ? (
                <p className="text-[11px] text-[var(--as-muted-fg)]">
                  {t("toolsSettings.connectedClients.errors.requestId", { id: actionError.requestId })}
                </p>
              ) : null}
            </div>
          ) : null}

          {revokedNotice ? (
            <p className="text-xs text-[var(--as-success)]" role="status" data-testid="connected-revoked-notice">
              {t("toolsSettings.connectedClients.revokedNotice", { label: revokedNotice })}
            </p>
          ) : null}

          {rotateResult ? (
            <div
              className="space-y-2 rounded-lg border border-[color-mix(in_srgb,var(--as-warning)_45%,var(--as-border))] bg-[color-mix(in_srgb,var(--as-warning)_14%,var(--as-surface-raised))] p-3"
              data-testid="connected-rotate-result"
            >
              <SecretOnceBlock
                secret={rotateResult.token}
                warning={t("toolsSettings.connectedClients.connect.tokenWarning")}
                copyLabel={t("toolsSettings.connectedClients.connect.copyToken")}
                copiedLabel={t("toolsSettings.connectedClients.copied")}
                testId="connected-rotate-secret"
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
            <div
              className="flex min-h-[8rem] items-center justify-center gap-2 text-xs text-[var(--as-muted-fg)]"
              role="status"
              aria-busy="true"
              data-testid="connected-loading"
            >
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
              {t("toolsSettings.connectedClients.loading")}
            </div>
          ) : loadError ? (
            <div
              className="space-y-2 rounded-lg border border-[var(--as-border)] p-3"
              role="alert"
              data-testid="connected-error"
              data-state={loadError.kind}
            >
              <p className="text-sm text-[var(--as-danger)]">
                {t(errorKey(loadError.kind))}
              </p>
              {loadError.error.requestId ? (
                <p className="text-[11px] text-[var(--as-muted-fg)]" data-testid="connected-error-request">
                  {t("toolsSettings.connectedClients.errors.requestId", {
                    id: loadError.error.requestId,
                  })}
                </p>
              ) : null}
              {loadError.kind === "wrong_profile" ? (
                <p className="text-xs text-[var(--as-muted-fg)]">
                  {t("toolsSettings.connectedClients.states.wrongProfileHint")}
                </p>
              ) : null}
              {loadError.kind === "admin_disabled" ? (
                <p className="text-xs text-[var(--as-muted-fg)]">
                  {t("toolsSettings.connectedClients.states.adminDisabledHint")}
                </p>
              ) : null}
              <Button
                size="sm"
                variant="outline"
                className="min-h-11"
                onClick={() => void reload()}
                data-testid="connected-retry"
              >
                {t("toolsSettings.connectedClients.retry")}
              </Button>
            </div>
          ) : clients.length === 0 ? (
            <div
              className="space-y-2 rounded-lg border border-dashed border-[var(--as-border)] p-4 text-center"
              data-testid="connected-empty"
            >
              <p className="text-sm font-medium text-[var(--as-fg)]">
                {t("toolsSettings.connectedClients.emptyTitle")}
              </p>
              <p className="text-xs text-[var(--as-muted-fg)]">
                {t("toolsSettings.connectedClients.emptyBody")}
              </p>
              <Button className="min-h-11" onClick={() => setConnectOpen(true)}>
                <Plus className="h-4 w-4" aria-hidden />
                {t("toolsSettings.connectedClients.connectButton")}
              </Button>
            </div>
          ) : (
            <ul className="space-y-2" data-testid="connected-list">
              {clients.map((client) => {
                const expired = isExpired(client.expires_at);
                const revoked = !client.active || Boolean(client.revoked_at);
                const missingProfile = profileMissing(client.profile_id);
                const label = client.label || t("toolsSettings.connectedClients.untitled");
                const auditOpen = expandedAudit === client.id;
                const limits = allowlistSummary(client);
                return (
                  <li
                    key={client.id}
                    className="rounded-lg border border-[var(--as-border)] px-3 py-2 text-xs"
                    data-testid={`connected-client-${client.id}`}
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <KeyRound className="h-4 w-4 text-[var(--as-muted-fg)]" aria-hidden />
                      <span className="min-w-0 truncate font-medium text-[var(--as-fg)]">
                        <bdi>{label}</bdi>
                      </span>
                      {revoked ? (
                        <Badge variant="outline" data-testid={`connected-status-revoked-${client.id}`}>
                          {t("toolsSettings.connectedClients.status.revoked")}
                        </Badge>
                      ) : expired ? (
                        <Badge variant="warning" data-testid={`connected-status-expired-${client.id}`}>
                          {t("toolsSettings.connectedClients.status.expired")}
                        </Badge>
                      ) : (
                        <Badge variant="success" data-testid={`connected-status-active-${client.id}`}>
                          {t("toolsSettings.connectedClients.status.active")}
                        </Badge>
                      )}
                      {client.legacy_local_only || client.expiry_warning ? (
                        <Badge variant="warning" data-testid={`connected-status-legacy-${client.id}`}>
                          {t("toolsSettings.connectedClients.status.legacy")}
                        </Badge>
                      ) : null}
                      {missingProfile ? (
                        <Badge variant="danger" data-testid={`connected-wrong-profile-${client.id}`}>
                          {t("toolsSettings.connectedClients.status.wrongProfile")}
                        </Badge>
                      ) : null}
                      <span className="ms-auto flex items-center gap-1">
                        <Button
                          size="sm"
                          variant="ghost"
                          className="min-h-11"
                          aria-expanded={auditOpen}
                          data-testid={`connected-audit-toggle-${client.id}`}
                          onClick={() =>
                            setExpandedAudit((current) => (current === client.id ? null : client.id))
                          }
                        >
                          <ScrollText className="h-4 w-4" aria-hidden />
                          {t("toolsSettings.connectedClients.actions.audit")}
                        </Button>
                        {!revoked ? (
                          <>
                            <Button
                              size="sm"
                              variant="ghost"
                              className="min-h-11"
                              disabled={busy === `rotate-${client.id}`}
                              data-testid={`connected-rotate-${client.id}`}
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
                              data-testid={`connected-revoke-${client.id}`}
                              onClick={() => setConfirmAction({ kind: "revoke", client })}
                            >
                              <Trash2 className="h-4 w-4" aria-hidden />
                              {t("toolsSettings.connectedClients.actions.revoke")}
                            </Button>
                          </>
                        ) : null}
                      </span>
                    </div>
                    <dl className="mt-1.5 grid gap-x-4 gap-y-1 text-[11px] text-[var(--as-muted-fg)] sm:grid-cols-2">
                      <div className="flex gap-1">
                        <dt>{t("toolsSettings.connectedClients.fields.kind")}</dt>
                        <dd className="text-[var(--as-fg)]">
                          <bdi>{client.binding_kind}</bdi>
                        </dd>
                      </div>
                      <div className="flex gap-1">
                        <dt>{t("toolsSettings.connectedClients.fields.profile")}</dt>
                        <dd className="text-[var(--as-fg)]">
                          <bdi>{profileName(client.profile_id) ?? client.profile_id ?? t("toolsSettings.connectedClients.noProfile")}</bdi>
                        </dd>
                      </div>
                      <div className="flex flex-wrap gap-1">
                        <dt>{t("toolsSettings.connectedClients.fields.scopes")}</dt>
                        <dd className="flex flex-wrap gap-1">
                          {client.scopes.length > 0 ? (
                            client.scopes.map((scope) => (
                              <span
                                key={scope}
                                className="rounded bg-[var(--as-muted)] px-1.5 py-0.5 text-[10px] text-[var(--as-fg)]"
                                dir="ltr"
                                data-testid={`connected-scope-${client.id}-${scope}`}
                              >
                                <bdi>{scope}</bdi>
                              </span>
                            ))
                          ) : (
                            <span>{t("toolsSettings.connectedClients.noScopes")}</span>
                          )}
                        </dd>
                      </div>
                      <div className="flex gap-1">
                        <dt>{t("toolsSettings.connectedClients.fields.lastUsed")}</dt>
                        <dd>{formatDateOrDash(client.last_used_at)}</dd>
                      </div>
                      <div className="flex gap-1">
                        <dt>{t("toolsSettings.connectedClients.fields.expires")}</dt>
                        <dd>{formatDateOrDash(client.expires_at)}</dd>
                      </div>
                      <div className="flex gap-1">
                        <dt>{t("toolsSettings.connectedClients.fields.limits")}</dt>
                        <dd>
                          {limits ? <bdi>{limits}</bdi> : t("toolsSettings.connectedClients.noLimits")}
                        </dd>
                      </div>
                    </dl>
                    {client.expiry_warning || client.legacy_local_only ? (
                      <p
                        className="mt-1.5 flex items-start gap-1.5 text-[11px] text-[var(--as-warning)]"
                        data-testid={`connected-legacy-warning-${client.id}`}
                      >
                        <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
                        <span>
                          {client.migration_notice ?? t("toolsSettings.connectedClients.legacyWarning")}
                        </span>
                      </p>
                    ) : null}
                    {missingProfile ? (
                      <p
                        className="mt-1.5 text-[11px] text-[var(--as-danger)]"
                        data-testid={`connected-wrong-profile-hint-${client.id}`}
                      >
                        {t("toolsSettings.connectedClients.states.wrongProfileRow")}
                      </p>
                    ) : null}
                    {auditOpen ? <ClientAuditPanel client={client} /> : null}
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </SettingsSectionCard>

      <ConnectDialog open={connectOpen} onOpenChange={setConnectOpen} onChanged={() => void reload()} />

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

export default ConnectedClientsSection;
