/**
 * Step-up re-authentication API (auth-kit 0.8).
 *
 * `POST /auth/step-up` proves presence with the account's own password and
 * registers a proof bound to the sign-in family and one action. The caller
 * retries the gated request once it succeeds.
 */
import { api } from "@/api/client";

export interface StepUpProof {
  action: string;
  expires_at: string;
}

export async function requestStepUp(
  action: string,
  password: string,
): Promise<StepUpProof> {
  const { data } = await api.post<StepUpProof>("/auth/step-up", {
    action,
    password,
  });
  return data;
}
