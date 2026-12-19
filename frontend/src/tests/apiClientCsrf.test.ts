import { afterEach, beforeEach, describe, expect, it } from "vitest";
import {
  AxiosError,
  type AxiosAdapter,
  type InternalAxiosRequestConfig,
} from "axios";

import {
  api,
  clearAppAuthStorage,
  setActiveProfile,
  UNAUTHENTICATED_EVENT,
} from "@/api/client";

const originalAdapter = api.defaults.adapter;

function ok(
  config: InternalAxiosRequestConfig,
  data: unknown = {}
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
  data: unknown
): ReturnType<AxiosAdapter> {
  const response = {
    data,
    status,
    statusText: String(status),
    headers: {},
    config,
  };
  return Promise.reject(
    new AxiosError("request failed", "ERR_BAD_REQUEST", config, undefined, response)
  );
}

function useAdapter(handler: AxiosAdapter): void {
  api.defaults.adapter = handler;
}

beforeEach(() => {
  setActiveProfile("profile-test");
});

afterEach(() => {
  api.defaults.adapter = originalAdapter;
  setActiveProfile(null);
  document.cookie = "career_csrf=; Max-Age=0; path=/";
  document.cookie = "nx_access=; Max-Age=0; path=/";
  localStorage.removeItem("ca-profile-id");
  localStorage.removeItem("career_auth");
  localStorage.removeItem("ca:chat:mode");
});

describe("api client — CSRF recovery", () => {
  it("rotates the refresh cookie and retries a CSRF 403 once", async () => {
    const calls: string[] = [];
    let cvCalls = 0;
    useAdapter(async (config) => {
      const url = String(config.url);
      calls.push(url);
      if (url === "/auth/refresh") return ok(config, { rotated: true });
      if (url === "/cv") {
        cvCalls += 1;
        return cvCalls === 1
          ? fail(config, 403, { detail: "CSRF token missing or invalid" })
          : ok(config, { recovered: true });
      }
      return ok(config);
    });

    const events: Event[] = [];
    const listener = (event: Event) => events.push(event);
    window.addEventListener(UNAUTHENTICATED_EVENT, listener);
    try {
      const response = await api.post("/cv", {});
      expect(response.data).toEqual({ recovered: true });
    } finally {
      window.removeEventListener(UNAUTHENTICATED_EVENT, listener);
    }
    expect(calls).toEqual(["/cv", "/auth/refresh", "/cv"]);
    expect(events).toHaveLength(0);
  });

  it("open-desktop local-boot CSRF loss skips exchange and clears app auth when refresh is unavailable", async () => {
    localStorage.setItem("career_auth", "junk");
    document.cookie = "career_csrf=abc; path=/";
    const calls: string[] = [];
    useAdapter(async (config) => {
      const url = String(config.url);
      calls.push(url);
      if (url === "/cv") {
        return fail(config, 403, { detail: "CSRF token missing or invalid" });
      }
      if (url === "/auth/refresh") return fail(config, 401, { detail: "no refresh" });
      return ok(config);
    });

    const events: Event[] = [];
    const listener = (event: Event) => events.push(event);
    window.addEventListener(UNAUTHENTICATED_EVENT, listener);
    try {
      await expect(api.post("/cv", {})).rejects.toBeTruthy();
    } finally {
      window.removeEventListener(UNAUTHENTICATED_EVENT, listener);
    }
    // Local-boot sessions have no refresh family: the desktop exchange is
    // never called for authenticated recovery, and the failed refresh clears
    // readable app auth and signals the auth gate to land unauthenticated
    // (a pywebview reload can then fetch a fresh bridge code).
    expect(calls).toEqual(["/cv", "/auth/refresh"]);
    expect(events).toHaveLength(1);
    expect(localStorage.getItem("career_auth")).toBeNull();
    expect(document.cookie).not.toContain("career_csrf");
  });

  it("clears only app auth artifacts and dispatches unauthenticated when recovery fails", async () => {
    localStorage.setItem("ca-profile-id", "p-keep");
    localStorage.setItem("career_auth", "junk");
    localStorage.setItem("ca:chat:mode", "docked");
    sessionStorage.setItem("ca:unrelated", "keep");
    document.cookie = "career_csrf=abc; path=/";
    document.cookie = "nx_access=def; path=/";
    useAdapter(async (config) => {
      const url = String(config.url);
      if (url === "/auth/refresh") {
        return fail(config, 401, { detail: "no refresh" });
      }
      return fail(config, 403, { detail: "CSRF token missing or invalid" });
    });

    const events: Event[] = [];
    const listener = (event: Event) => events.push(event);
    window.addEventListener(UNAUTHENTICATED_EVENT, listener);
    try {
      await expect(api.post("/cv", {})).rejects.toBeTruthy();
    } finally {
      window.removeEventListener(UNAUTHENTICATED_EVENT, listener);
    }

    expect(events).toHaveLength(1);
    expect(localStorage.getItem("ca-profile-id")).toBe("p-keep");
    expect(localStorage.getItem("ca:chat:mode")).toBe("docked");
    expect(localStorage.getItem("career_auth")).toBeNull();
    expect(sessionStorage.getItem("ca:unrelated")).toBe("keep");
    sessionStorage.removeItem("ca:unrelated");
    expect(document.cookie).not.toContain("career_csrf");
    expect(document.cookie).not.toContain("nx_access");
  });

  it("never clears user data or the profile id", () => {
    localStorage.setItem("ca-profile-id", "p-keep");
    localStorage.setItem("ca:chat:mode", "docked");
    localStorage.setItem("career_auth", "junk");
    clearAppAuthStorage();
    expect(localStorage.getItem("ca-profile-id")).toBe("p-keep");
    expect(localStorage.getItem("ca:chat:mode")).toBe("docked");
    expect(localStorage.getItem("career_auth")).toBeNull();
  });
});
