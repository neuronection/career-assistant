/**
 * Step-up denial contract (auth-kit 0.8). Kept dependency-free so the
 * axios interceptor can parse a denial without importing the API client
 * (which would be a cycle). The wire shape is
 * `403 {detail: {code: "step_up_required" | "step_up_unavailable", action}}`.
 */

export type StepUpCode = "step_up_required" | "step_up_unavailable";

export interface StepUpChallenge {
  code: StepUpCode;
  action: string;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object";
}

/** The typed step-up denial carried by a 403, or null for any other error. */
export function stepUpChallengeOf(error: unknown): StepUpChallenge | null {
  const response = (error as { response?: { status?: number; data?: unknown } })
    ?.response;
  if (response?.status !== 403 || !isRecord(response.data)) return null;
  const detail = response.data.detail;
  if (!isRecord(detail)) return null;
  const code = detail.code;
  if (code !== "step_up_required" && code !== "step_up_unavailable") return null;
  return {
    code,
    action: typeof detail.action === "string" ? detail.action : "",
  };
}
