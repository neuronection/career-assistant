import axios from "axios";

import { api } from "@/api/client";
import type { components } from "@/types/api.gen";

/**
 * Career MCP client API client (plan 258 T3.3c).
 *
 * Canonical surfaces only:
 * - `/api/v1/me/mcp-clients*` — browser-only user Connected clients management
 *   (the browser never calls `/exchange`; a local harness exchanges the
 *   one-time pairing code).
 * - `/api/v1/admin/mcp-server*` — system admin policy/status/tools/clients,
 *   deprecated legacy-token migration panel and redacted audit.
 * - `/api/v1/ai/mcp/servers*` — the separate external MCP client bridge.
 *
 * Tokens/codes are returned plaintext exactly once and never hashed or logged
 * here. The generated OpenAPI types stay the source of truth for request
 * bodies; response DTOs mirror the backend public projection.
 */

export type McpScope = "career.read" | "career.propose";

export type McpClientCreateInput = components["schemas"]["McpClientIn"];
export type McpPairInput = components["schemas"]["McpPairIn"];
export type McpSettingsInput = components["schemas"]["McpSettingsIn"];

export interface McpBindingAllowlist {
  course_ids?: string[];
  node_ids?: string[];
}

export interface McpClientBindingView {
  id: string;
  binding_kind: string;
  owner_kind: string;
  user_id: string | null;
  profile_id: string | null;
  label: string;
  scopes: string[];
  allowlist: McpBindingAllowlist;
  legacy_local_only: boolean;
  legacy_migrated_at: string | null;
  expiry_warning: boolean;
  migration_notice: string | null;
  expires_at: string | null;
  epoch: number;
  created_at: string | null;
  last_used_at: string | null;
  rotated_at: string | null;
  rotated_from_id: string | null;
  revoked_at: string | null;
  active: boolean;
}

export interface McpClientMinted extends McpClientBindingView {
  /** Shown exactly once — create/rotate response only. */
  token: string;
}

export interface McpPairCode {
  /** One-time local pairing code — shown once, never put in a URL. */
  code: string;
  expires_in: number;
  scopes: string[];
  label: string;
  expires_in_days: number | null;
}

export interface McpClientAuditRow {
  id: string;
  tool: string | null;
  outcome: string;
  request_id: string | null;
  args_redacted?: unknown;
  duration_ms: number | null;
  created_at: string;
}

export interface McpAdminToolRow {
  key: string;
  scope: string;
  proposal_only: boolean;
}

export interface McpAdminStatus {
  endpoint: string;
  local_alias: string;
  transport: string;
  write_enabled: boolean;
  propose_enabled: boolean;
  tools: McpAdminToolRow[];
  read_tools: string[];
  write_tools: string[];
  propose_tools: string[];
  active_tokens: number;
  legacy_tokens: number;
  legacy_notice: string | null;
  remote_enabled: boolean;
}

export interface McpAdminAuditRow {
  id: string;
  tool: string | null;
  label: string;
  status: string;
  latency_ms: number | null;
  request_id: string | null;
  args_redacted?: unknown;
  created_at: string;
}

export interface McpExternalTool {
  name: string;
  description?: string;
}

export interface McpExternalServer {
  id: string;
  name: string;
  transport: string;
  url: string;
  command: string;
  token_masked: string | null;
  enabled: boolean;
  discovered_tools: McpExternalTool[];
  enabled_tools: string[];
  last_synced_at: string | null;
}

export interface McpExternalServerInput {
  name: string;
  transport: "http" | "stdio";
  url?: string;
  command?: string;
  token?: string;
}

export type McpErrorCode =
  | "offline"
  | "unauthenticated"
  | "forbidden"
  | "not_found"
  | "unsupported"
  | "wrong_profile"
  | "admin_disabled"
  | "expired"
  | "revoked"
  | "rate_limited"
  | "validation"
  | "conflict"
  | "server"
  | "unknown";

// `admin_disabled` and `wrong_profile` are forward-compatible API-contract
// states: the shipped T3.2 backend infers profile denial from 403 messages
// and does not yet emit a structured `admin_disabled` error. A backend
// follow-up should emit both codes; the frontend keeps the states ready.
const SERVER_CODE_MAP: Record<string, McpErrorCode> = {
  offline: "offline",
  network: "offline",
  unauthenticated: "unauthenticated",
  forbidden: "forbidden",
  not_found: "not_found",
  unsupported: "unsupported",
  wrong_profile: "wrong_profile",
  admin_disabled: "admin_disabled",
  expired: "expired",
  revoked: "revoked",
  rate_limited: "rate_limited",
  validation: "validation",
  conflict: "conflict",
  server: "server",
};

/** Typed MCP API failure: status, closed code, request id, retry hint. */
export class McpApiError extends Error {
  readonly status: number;
  readonly code: McpErrorCode;
  readonly requestId: string | null;
  readonly retryable: boolean;

  constructor(
    status: number,
    code: McpErrorCode,
    message: string,
    options: { requestId?: string | null; retryable?: boolean } = {},
  ) {
    super(message);
    this.name = "McpApiError";
    this.status = status;
    this.code = code;
    this.requestId = options.requestId ?? null;
    this.retryable = options.retryable ?? false;
  }
}

interface ErrorEnvelope {
  detail?: unknown;
  request_id?: unknown;
}

function isRetryable(code: McpErrorCode, status: number): boolean {
  return code === "offline" || code === "rate_limited" || code === "server" || status >= 500;
}

function classifyStatus(status: number, detailText: string): McpErrorCode {
  const lowered = detailText.toLowerCase();
  if (status === 0) return "offline";
  if (status === 401) return "unauthenticated";
  if (status === 403) {
    if (lowered.includes("admin") && lowered.includes("disabled")) return "admin_disabled";
    if (lowered.includes("profile")) return "wrong_profile";
    return "forbidden";
  }
  if (status === 404) return "not_found";
  if (status === 405 || status === 410 || status === 501) return "unsupported";
  if (status === 409) return "conflict";
  if (status === 422) return "validation";
  if (status === 429) return "rate_limited";
  if (status >= 500) return "server";
  return "unknown";
}

function stringField(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

function normalizeDetail(detail: unknown): {
  serverCode: string | null;
  message: string | null;
  requestId: string | null;
} {
  if (typeof detail === "string") {
    return { serverCode: null, message: detail, requestId: null };
  }
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    const record = detail as {
      code?: unknown;
      message?: unknown;
      detail?: unknown;
      request_id?: unknown;
    };
    const message =
      stringField(record.message) ??
      stringField(record.detail) ??
      null;
    return {
      serverCode: stringField(record.code),
      message,
      requestId: stringField(record.request_id),
    };
  }
  if (Array.isArray(detail)) {
    const message = detail
      .map((item) => {
        const entry = item as { loc?: unknown[]; msg?: string };
        const loc = Array.isArray(entry.loc) ? entry.loc.join(".") : "";
        return loc ? `${loc}: ${entry.msg ?? ""}` : (entry.msg ?? "");
      })
      .filter(Boolean)
      .join("; ");
    return { serverCode: null, message: message || null, requestId: null };
  }
  return { serverCode: null, message: null, requestId: null };
}

/** Normalize any rejection into a typed `McpApiError`. */
export function asMcpApiError(error: unknown): McpApiError {
  if (error instanceof McpApiError) return error;
  if (!axios.isAxiosError(error)) {
    const message = error instanceof Error ? error.message : String(error ?? "");
    const offline = /network error|failed to fetch|offline/i.test(message);
    const code: McpErrorCode = offline ? "offline" : "unknown";
    return new McpApiError(0, code, message, {
      retryable: isRetryable(code, 0),
    });
  }
  const status = error.response?.status ?? 0;
  const envelope = (error.response?.data ?? {}) as ErrorEnvelope;
  const detail = normalizeDetail(envelope.detail);
  const headers = (error.response?.headers ?? {}) as Record<string, unknown>;
  const headerRequestId =
    stringField(headers["x-request-id"]) ??
    stringField((headers as Record<string, unknown>)["X-Request-Id"]);
  const requestId = headerRequestId ?? detail.requestId ?? stringField(envelope.request_id);
  const message = detail.message ?? error.message;
  const serverCode = detail.serverCode
    ? SERVER_CODE_MAP[detail.serverCode.toLowerCase()] ?? null
    : null;
  const code =
    serverCode ??
    (detail.message && /profile/i.test(detail.message) && status === 403
      ? "wrong_profile"
      : null) ??
    classifyStatus(status, message);
  return new McpApiError(status, code, message, {
    requestId,
    retryable: isRetryable(code, status),
  });
}

// ------------------------------------------------------------ user clients

export async function fetchMcpClients(): Promise<McpClientBindingView[]> {
  const { data } = await api.get<McpClientBindingView[]>("/me/mcp-clients");
  return data;
}

export async function createMcpClient(
  payload: McpClientCreateInput,
): Promise<McpClientMinted> {
  const { data } = await api.post<McpClientMinted>("/me/mcp-clients", payload);
  return data;
}

export async function pairMcpClient(payload: McpPairInput): Promise<McpPairCode> {
  const { data } = await api.post<McpPairCode>("/me/mcp-clients/pair", payload);
  return data;
}

export async function rotateMcpClient(bindingId: string): Promise<McpClientMinted> {
  const { data } = await api.post<McpClientMinted>(
    `/me/mcp-clients/${encodeURIComponent(bindingId)}/rotate`,
  );
  return data;
}

export async function revokeMcpClient(bindingId: string): Promise<void> {
  await api.delete(`/me/mcp-clients/${encodeURIComponent(bindingId)}`);
}

export async function fetchMcpClientAudit(
  bindingId: string,
  limit = 25,
): Promise<McpClientAuditRow[]> {
  const { data } = await api.get<McpClientAuditRow[]>(
    `/me/mcp-clients/${encodeURIComponent(bindingId)}/audit`,
    { params: { limit } },
  );
  return data;
}

// ------------------------------------------------------------- admin server

export async function fetchMcpAdminStatus(): Promise<McpAdminStatus> {
  const { data } = await api.get<McpAdminStatus>("/admin/mcp-server/status");
  return data;
}

export async function updateMcpAdminSettings(
  payload: McpSettingsInput,
): Promise<McpAdminStatus> {
  const { data } = await api.put<McpAdminStatus>("/admin/mcp-server/settings", payload);
  return data;
}

export async function fetchMcpAdminClients(): Promise<McpClientBindingView[]> {
  const { data } = await api.get<McpClientBindingView[]>("/admin/mcp-server/clients");
  return data;
}

export async function rotateMcpAdminClient(bindingId: string): Promise<McpClientMinted> {
  const { data } = await api.post<McpClientMinted>(
    `/admin/mcp-server/clients/${encodeURIComponent(bindingId)}/rotate`,
  );
  return data;
}

export async function revokeMcpAdminClient(bindingId: string): Promise<void> {
  await api.delete(`/admin/mcp-server/clients/${encodeURIComponent(bindingId)}`);
}

export async function fetchMcpAdminLegacyTokens(): Promise<McpClientBindingView[]> {
  const { data } = await api.get<McpClientBindingView[]>("/admin/mcp-server/legacy-tokens");
  return data;
}

export async function rotateMcpAdminLegacyToken(bindingId: string): Promise<McpClientMinted> {
  const { data } = await api.post<McpClientMinted>(
    `/admin/mcp-server/legacy-tokens/${encodeURIComponent(bindingId)}/rotate`,
  );
  return data;
}

export async function revokeMcpAdminLegacyToken(bindingId: string): Promise<void> {
  await api.delete(`/admin/mcp-server/legacy-tokens/${encodeURIComponent(bindingId)}`);
}

export async function fetchMcpAdminAudit(limit = 25): Promise<McpAdminAuditRow[]> {
  const { data } = await api.get<McpAdminAuditRow[]>("/admin/mcp-server/audit", {
    params: { limit },
  });
  return data;
}

// ----------------------------------------------------- external MCP bridge

export async function fetchMcpExternalServers(): Promise<McpExternalServer[]> {
  const { data } = await api.get<McpExternalServer[]>("/ai/mcp/servers");
  return data;
}

export async function registerMcpExternalServer(
  payload: McpExternalServerInput,
): Promise<{ id: string; name: string; enabled: boolean }> {
  const { data } = await api.post<{ id: string; name: string; enabled: boolean }>(
    "/ai/mcp/servers",
    payload,
  );
  return data;
}

export async function refreshMcpExternalServer(
  serverId: string,
): Promise<Pick<McpExternalServer, "id" | "discovered_tools" | "enabled_tools" | "last_synced_at">> {
  const { data } = await api.post<
    Pick<McpExternalServer, "id" | "discovered_tools" | "enabled_tools" | "last_synced_at">
  >(`/ai/mcp/servers/${encodeURIComponent(serverId)}/refresh`);
  return data;
}

export async function setMcpExternalToolEnabled(
  serverId: string,
  toolName: string,
  enabled: boolean,
): Promise<{ id: string; enabled_tools: string[] }> {
  const { data } = await api.post<{ id: string; enabled_tools: string[] }>(
    `/ai/mcp/servers/${encodeURIComponent(serverId)}/tools/${encodeURIComponent(toolName)}`,
    { enabled },
  );
  return data;
}
