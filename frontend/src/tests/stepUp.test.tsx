import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  AxiosError,
  type AxiosAdapter,
  type InternalAxiosRequestConfig,
} from "axios";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string) => key,
  }),
}));

import { api, setActiveProfile } from "@/api/client";
import { StepUpProvider } from "@/components/auth/StepUpProvider";
import {
  resetStepUpController,
  resolveStepUp,
} from "@/components/auth/stepUpController";
import { stepUpChallengeOf } from "@/lib/stepUpChallenge";
import de from "@/locales/de.json";
import el from "@/locales/el.json";
import en from "@/locales/en.json";
import es from "@/locales/es.json";
import fr from "@/locales/fr.json";
import zhHans from "@/locales/zh-Hans.json";

const originalAdapter = api.defaults.adapter;

function ok(
  config: InternalAxiosRequestConfig,
  data: unknown = {},
): ReturnType<AxiosAdapter> {
  return Promise.resolve({
    data,
    status: 200,
    statusText: "OK",
    headers: {},
    config,
  });
}

function fail(
  config: InternalAxiosRequestConfig,
  status: number,
  data: unknown,
): ReturnType<AxiosAdapter> {
  const response = {
    data,
    status,
    statusText: String(status),
    headers: {},
    config,
  };
  return Promise.reject(
    new AxiosError("request failed", "ERR_BAD_REQUEST", config, undefined, response),
  );
}

function useAdapter(handler: AxiosAdapter): void {
  api.defaults.adapter = handler;
}

function Gate({ onResult }: { onResult: (result: "ok" | "error") => void }) {
  return (
    <button
      type="button"
      onClick={async () => {
        try {
          await api.patch("/admin/users/u-1", { is_admin: false });
          onResult("ok");
        } catch {
          onResult("error");
        }
      }}
    >
      run action
    </button>
  );
}

beforeEach(() => {
  resetStepUpController();
  setActiveProfile("profile-test");
});

afterEach(() => {
  api.defaults.adapter = originalAdapter;
  resetStepUpController();
  setActiveProfile(null);
});

describe("step-up provider and 403 interceptor", () => {
  it("prompts for the password and retries the gated request once", async () => {
    const calls: string[] = [];
    const bodies: unknown[] = [];
    let adminCalls = 0;
    useAdapter(async (config) => {
      const url = String(config.url);
      calls.push(url);
      if (url === "/auth/step-up") {
        bodies.push(JSON.parse(String(config.data)));
        return ok(config, {
          action: "role_change",
          expires_at: "2026-12-13T12:00:00Z",
        });
      }
      if (url === "/admin/users/u-1") {
        adminCalls += 1;
        return adminCalls === 1
          ? fail(config, 403, {
              detail: { code: "step_up_required", action: "role_change" },
            })
          : ok(config, { id: "u-1", is_admin: false });
      }
      return ok(config);
    });

    let settle: (result: "ok" | "error") => void = () => undefined;
    const result = new Promise<"ok" | "error">((resolve) => {
      settle = resolve;
    });
    const user = userEvent.setup();
    render(
      <StepUpProvider>
        <Gate onResult={settle} />
      </StepUpProvider>,
    );

    await user.click(screen.getByRole("button", { name: "run action" }));
    expect(await screen.findByTestId("step-up-modal")).toBeInTheDocument();
    await user.type(screen.getByLabelText("step_up.passwordLabel"), "correct-horse");
    await user.click(screen.getByRole("button", { name: "step_up.submit" }));

    await expect(result).resolves.toBe("ok");
    expect(calls).toEqual([
      "/admin/users/u-1",
      "/auth/step-up",
      "/admin/users/u-1",
    ]);
    expect(bodies[0]).toEqual({
      action: "role_change",
      password: "correct-horse",
    });
    await waitFor(() =>
      expect(screen.queryByTestId("step-up-modal")).not.toBeInTheDocument(),
    );
  });

  it("cancelling leaves the action untouched and does not retry", async () => {
    const calls: string[] = [];
    useAdapter(async (config) => {
      const url = String(config.url);
      calls.push(url);
      return fail(config, 403, {
        detail: { code: "step_up_required", action: "reset_credential" },
      });
    });

    let settle: (result: "ok" | "error") => void = () => undefined;
    const result = new Promise<"ok" | "error">((resolve) => {
      settle = resolve;
    });
    const user = userEvent.setup();
    render(
      <StepUpProvider>
        <Gate onResult={settle} />
      </StepUpProvider>,
    );

    await user.click(screen.getByRole("button", { name: "run action" }));
    expect(await screen.findByTestId("step-up-modal")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "common.cancel" }));

    await expect(result).resolves.toBe("error");
    expect(calls).toEqual(["/admin/users/u-1"]);
  });

  it("treats a typed denial as a challenge and anything else as a normal error", () => {
    expect(
      stepUpChallengeOf({
        response: {
          status: 403,
          data: {
            detail: { code: "step_up_required", action: "role_change" },
          },
        },
      }),
    ).toEqual({ code: "step_up_required", action: "role_change" });
    expect(
      stepUpChallengeOf({ response: { status: 403, data: { detail: "forbidden" } } }),
    ).toBeNull();
    expect(
      stepUpChallengeOf({ response: { status: 500, data: { detail: "boom" } } }),
    ).toBeNull();
  });

  it("ships the step_up keys in all six locales", () => {
    for (const catalog of [en, de, el, es, fr, zhHans]) {
      expect(catalog.step_up.title).toBeTruthy();
      expect(catalog.step_up.passwordLabel).toBeTruthy();
      expect(catalog.step_up.submit).toBeTruthy();
      expect(catalog.step_up.actionRoleChange).toBeTruthy();
      expect(catalog.step_up.actionForceLogout).toBeTruthy();
    }
  });

  it("resolves false when no provider is mounted (never hangs)", async () => {
    resetStepUpController();
    await expect(
      resolveStepUp({ code: "step_up_required", action: "role_change" }),
    ).resolves.toBe(false);
  });
});
