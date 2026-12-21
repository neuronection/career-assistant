import axios from "axios";
import { api } from "@/api/client";
import type { Job } from "@/types/wire";

/** `PublicUser` (identity-auth §12) — what `/auth/me` and
 * `PATCH /me/password` return. Never hashes/counters/stamps. */
export interface PublicUser {
  id: string;
  email: string;
  full_name: string;
  is_admin: boolean;
  is_active: boolean;
}

/** Admin row shape of `GET /admin/users` (identity-auth §12). */
export interface AdminUser {
  id: string;
  email: string;
  full_name: string;
  is_admin: boolean;
  is_active: boolean;
  created_at: string;
  activity_count: number;
}

export interface AdminUserPatch {
  is_active?: boolean;
  is_admin?: boolean;
}

/** Entry of `GET /me/sessions` (identity-auth §12) — one row per
 * refresh family ("device"); `current` marks the caller's own session. */
export interface UserSession {
  id: string;
  client_label: string;
  ip: string | null;
  user_agent: string | null;
  last_seen_at: string | null;
  created_at: string | null;
  expires_at: string;
  /** Optional absolute family expiry, tolerated if the server exposes it. */
  absolute_expires_at?: string | null;
  revoked_at: string | null;
  current: boolean;
}

/** Guard-rail rejection shaped for the shared `AdminUserTable`'s error
 * mapping (`describeAdminUserError` reads `{status, detail}`): 403s with
 * "themselves"/"last admin" become friendly messages, anything else falls
 * back to its detail or the generic one. Axios errors are normalized to
 * this shape on the way out of the admin calls. */
export class AdminApiError extends Error {
  constructor(
    readonly status: number,
    readonly detail: string,
  ) {
    super(detail);
    this.name = "AdminApiError";
  }
}

function toAdminApiError(error: unknown): unknown {
  if (axios.isAxiosError(error)) {
    const detail = (error.response?.data as { detail?: string } | undefined)?.detail;
    return new AdminApiError(error.response?.status ?? 0, detail ?? "");
  }
  return error;
}

export async function fetchModerationQueue(status = "draft", limit = 50): Promise<Job[]> {
  const { data } = await api.get<Job[]>("/admin/jobs", { params: { status, limit } });
  return data;
}

export async function bulkJobAction(
  ids: string[],
  action: "publish" | "reject",
): Promise<{ published: number; rejected: number; skipped: number }> {
  const { data } = await api.post("/admin/jobs/bulk", { ids, action });
  return data;
}

// --- Admin users (identity-auth §12) — the shared AdminUserTable's data
// layer. Rejections normalize to AdminApiError so guard-rail 403s map to
// the table's friendly messages.

export async function fetchUsers(): Promise<AdminUser[]> {
  try {
    const { data } = await api.get<AdminUser[]>("/admin/users");
    return data;
  } catch (error) {
    throw toAdminApiError(error);
  }
}

export async function patchUser(
  id: string,
  body: AdminUserPatch,
): Promise<AdminUser> {
  try {
    const { data } = await api.patch<AdminUser>(`/admin/users/${id}`, body);
    return data;
  } catch (error) {
    throw toAdminApiError(error);
  }
}

export async function resetUserPassword(id: string, newPassword: string): Promise<void> {
  try {
    await api.post(`/admin/users/${id}/reset-password`, { new_password: newPassword });
  } catch (error) {
    throw toAdminApiError(error);
  }
}

export async function forceLogout(id: string): Promise<void> {
  try {
    await api.post(`/admin/users/${id}/force-logout`);
  } catch (error) {
    throw toAdminApiError(error);
  }
}

// --- Account self-service (identity-auth §12, `/api/v1/me`): own
// sessions, password change and account deletion. Wrong-password 403s
// are mapped by the callers (the Account settings page).

export type InstanceAuthMode = "open" | "authenticated";

/** `PATCH /api/v1/admin/instance` (identity-auth §4.5): the audited
 * `auth_mode` transition — admin + password; `open → authenticated` sets
 * the owner credentials in the same call, `authenticated → open` is
 * refused while other accounts exist. */
export async function updateInstanceMode(
  authMode: InstanceAuthMode,
  password: string,
): Promise<void> {
  await api.patch("/admin/instance", { auth_mode: authMode, password });
}

export async function listMySessions(): Promise<UserSession[]> {
  const { data } = await api.get<UserSession[]>("/me/sessions");
  return data;
}

export async function revokeMySession(familyId: string): Promise<void> {
  await api.delete(`/me/sessions/${familyId}`);
}

/** Sign out every session family except the caller's. Unlike
 * `/auth/logout-all` this keeps the current session active and does not
 * bump `users.token_version`. */
export async function revokeOtherSessions(): Promise<{ revoked: number }> {
  const { data } = await api.post<Record<string, number>>(
    "/me/sessions/revoke-others",
  );
  return { revoked: data.revoked ?? 0 };
}

/** Identity-auth §12: revoke every session row + `ver` bump — the
 * caller ends up signed out everywhere, this device included. */
export async function logoutAllDevices(): Promise<void> {
  await api.post("/auth/logout-all");
}

/** Changes the password and rotates the caller's session cookies — the
 * caller stays signed in, every other session is signed out. */
export async function changeMyPassword(
  currentPassword: string,
  newPassword: string,
): Promise<PublicUser> {
  const { data } = await api.patch<PublicUser>("/me/password", {
    current_password: currentPassword,
    new_password: newPassword,
  });
  return data;
}

export async function deleteMyAccount(password: string): Promise<void> {
  await api.delete("/me", { data: { password } });
}
