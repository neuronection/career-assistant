import { type FormEvent, type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { KeyRound, Loader2, ShieldAlert } from "lucide-react";

import {
  Modal,
  ModalBody,
  ModalContent,
  ModalHeader,
  ModalTitle,
} from "@/components/ui/Modal";
import { requestStepUp } from "@/api/stepUp";
import type { StepUpChallenge } from "@/lib/stepUpChallenge";
import { registerStepUpPresenter } from "@/components/auth/stepUpController";

function actionLabel(t: TFunction, action: string): string {
  switch (action) {
    case "role_change":
      return t("step_up.actionRoleChange");
    case "grant_admin":
      return t("step_up.actionGrantAdmin");
    case "reset_credential":
      return t("step_up.actionResetCredential");
    case "force_logout":
      return t("step_up.actionForceLogout");
    case "delete":
      return t("step_up.actionDelete");
    case "bulk":
      return t("step_up.actionBulk");
    default:
      return action;
  }
}

/**
 * Global step-up prompt (plan 89). The axios interceptor calls the
 * registered presenter when a gated request answers `403 step_up_required`;
 * a successful password proof resolves `true` and the request is replayed
 * once. The proof is a ten-minute window bound to the sign-in family and
 * the action, so cancelling leaves the action untouched.
 */
export function StepUpProvider({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const [challenge, setChallenge] = useState<StepUpChallenge | null>(null);
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const resolver = useRef<((ok: boolean) => void) | null>(null);

  useEffect(() => {
    registerStepUpPresenter(
      (next) =>
        new Promise<boolean>((resolve) => {
          resolver.current = resolve;
          setChallenge(next);
          setPassword("");
          setError(null);
          setBusy(false);
        }),
    );
    return () => registerStepUpPresenter(null);
  }, []);

  const settle = useCallback((ok: boolean) => {
    resolver.current?.(ok);
    resolver.current = null;
    setChallenge(null);
    setPassword("");
    setError(null);
    setBusy(false);
  }, []);

  if (!challenge) return <>{children}</>;

  const unavailable = challenge.code === "step_up_unavailable";

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (busy || !password) return;
    setBusy(true);
    setError(null);
    try {
      await requestStepUp(challenge.action, password);
      settle(true);
    } catch (err) {
      const status = (err as { response?: { status?: number } })?.response?.status;
      if (status === 401) {
        setError(t("step_up.invalid"));
      } else if (status === 423) {
        setError(t("step_up.locked"));
      } else {
        setError(t("step_up.failed"));
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      {children}
      <Modal
        open
        onOpenChange={(open) => {
          if (!open) settle(false);
        }}
      >
        <ModalContent size="md" aria-describedby={undefined} data-testid="step-up-modal">
          <ModalHeader>
            <ModalTitle>{t("step_up.title")}</ModalTitle>
          </ModalHeader>
          <ModalBody className="space-y-5">
          <div className="flex items-start gap-3">
            <div className="p-2 rounded-xl bg-blue-50 dark:bg-blue-900/20 text-blue-600 dark:text-blue-400">
              <ShieldAlert className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <p className="text-sm font-bold text-gray-900 dark:text-dark-text">
                {t("step_up.heading")}
              </p>
              <p className="text-sm text-gray-500 dark:text-dark-muted mt-1">
                {t("step_up.description")}
              </p>
              {!unavailable && challenge.action && (
                <p className="text-xs text-gray-500 dark:text-dark-muted mt-1">
                  {actionLabel(t, challenge.action)}
                </p>
              )}
            </div>
          </div>

          {unavailable ? (
            <>
              <p className="text-sm text-amber-700 dark:text-amber-400 bg-amber-50 dark:bg-amber-900/10 border border-amber-200 dark:border-amber-900/40 rounded-xl px-3 py-2">
                {t("step_up.unavailable")}
              </p>
              <button
                type="button"
                onClick={() => settle(false)}
                className="w-full px-4 py-2 border border-gray-300 dark:border-dark-border rounded-lg text-sm font-bold text-gray-700 dark:text-dark-text hover:bg-gray-50 dark:hover:bg-dark-border"
              >
                {t("common.close")}
              </button>
            </>
          ) : (
            <form onSubmit={submit} className="space-y-4">
              <div>
                <label
                  htmlFor="step-up-password"
                  className="block text-sm font-medium text-gray-700 dark:text-dark-muted mb-1"
                >
                  {t("step_up.passwordLabel")}
                </label>
                <input
                  id="step-up-password"
                  type="password"
                  autoComplete="current-password"
                  autoFocus
                  value={password}
                  onChange={(event) => {
                    setPassword(event.target.value);
                    setError(null);
                  }}
                  className="w-full px-4 py-2 border border-gray-300 dark:border-dark-border rounded-lg dark:bg-dark-border dark:text-dark-text"
                  placeholder="••••••••"
                />
              </div>

              {error && (
                <p className="text-sm text-red-600 dark:text-red-400" role="alert">
                  {error}
                </p>
              )}

              <div className="flex flex-col gap-2">
                <button
                  type="submit"
                  disabled={busy || !password}
                  className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 font-bold text-sm disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  {busy ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <KeyRound className="w-4 h-4" />
                  )}
                  {t("step_up.submit")}
                </button>
                <button
                  type="button"
                  onClick={() => settle(false)}
                  className="w-full px-4 py-2 text-sm text-gray-500 dark:text-dark-muted hover:text-gray-700 dark:hover:text-dark-text"
                >
                  {t("common.cancel")}
                </button>
              </div>
            </form>
          )}
          </ModalBody>
        </ModalContent>
      </Modal>
    </>
  );
}
