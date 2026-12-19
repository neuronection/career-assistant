import { describe, expect, it, vi, beforeEach } from "vitest";
import { AxiosError } from "axios";
import { useAuthStore } from "@/stores/authStore";
import * as authApi from "@/api/auth";
import * as apiClient from "@/api/client";
import * as desktopBridge from "@/lib/desktop";

vi.mock("@/api/auth", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/auth")>();
  return {
    ...actual,
    fetchMe: vi.fn(),
    login: vi.fn(),
    register: vi.fn(),
    logout: vi.fn(),
  };
});

vi.mock("@/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/client")>();
  return {
    ...actual,
    api: { post: vi.fn().mockResolvedValue({ status: 200 }), get: vi.fn() },
    tryRefreshSession: vi.fn(),
  };
});

vi.mock("@/lib/desktop", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/desktop")>();
  return { ...actual, fetchShellBootstrapCode: vi.fn() };
});

const mocked = vi.mocked(authApi);
const mockedClient = vi.mocked(apiClient);
const mockedDesktop = vi.mocked(desktopBridge);

const USER = {
  id: "1",
  email: "a@b.c",
  full_name: "A",
  is_active: true,
  is_admin: true,
};

describe("authStore", () => {
  beforeEach(() => {
    useAuthStore.setState({ user: null, loading: false, status: "checking", error: null });
    vi.clearAllMocks();
    vi.mocked(apiClient.api.post).mockResolvedValue({ status: 200 } as never);
    mockedClient.tryRefreshSession.mockResolvedValue(false);
    mockedDesktop.fetchShellBootstrapCode.mockResolvedValue(null);
    sessionStorage.clear();
    localStorage.clear();
  });

  it("loadUser stores the user", async () => {
    mocked.fetchMe.mockResolvedValue(USER);
    const ok = await useAuthStore.getState().loadUser();
    expect(ok).toBe(true);
    expect(useAuthStore.getState().user?.email).toBe("a@b.c");
    expect(useAuthStore.getState().loading).toBe(false);
    expect(useAuthStore.getState().status).toBe("authenticated");
    expect(useAuthStore.getState().error).toBeNull();
  });

  it("loadUser records an error on failure", async () => {
    mocked.fetchMe.mockRejectedValue(new Error("boom"));
    const ok = await useAuthStore.getState().loadUser();
    expect(ok).toBe(false);
    expect(useAuthStore.getState().user).toBeNull();
    expect(useAuthStore.getState().error).toBe("not-authenticated");
    expect(useAuthStore.getState().status).toBe("anonymous");
  });

  it("boot accepts a live session cookie", async () => {
    mocked.fetchMe.mockResolvedValue(USER);
    expect(await useAuthStore.getState().boot()).toBe(true);
    expect(useAuthStore.getState().status).toBe("authenticated");
    expect(mockedClient.tryRefreshSession).not.toHaveBeenCalled();
  });

  it("boot rotates an expired session via the refresh cookie", async () => {
    mocked.fetchMe
      .mockRejectedValueOnce(new Error("expired"))
      .mockResolvedValueOnce(USER);
    mockedClient.tryRefreshSession.mockResolvedValue(true);
    expect(await useAuthStore.getState().boot()).toBe(true);
    expect(useAuthStore.getState().status).toBe("authenticated");
  });

  it("boot lands anonymous without any session", async () => {
    mocked.fetchMe.mockRejectedValue(new Error("nope"));
    expect(await useAuthStore.getState().boot()).toBe(false);
    expect(useAuthStore.getState().status).toBe("anonymous");
  });

  it("boot exchanges a one-time desktop bridge code (DIM)", async () => {
    mockedDesktop.fetchShellBootstrapCode.mockResolvedValue("one-time-code");
    mocked.fetchMe
      .mockRejectedValueOnce(new Error("anon"))
      .mockResolvedValueOnce(USER);
    expect(await useAuthStore.getState().boot()).toBe(true);
    expect(mocked.fetchMe).toHaveBeenCalledTimes(2);
    expect(apiClient.api.post).toHaveBeenCalledWith(
      "/auth/desktop/exchange",
      { code: "one-time-code" },
      { withCredentials: true }
    );
    expect(sessionStorage.length).toBe(0);
    expect(localStorage.length).toBe(0);
  });

  it("boot skips desktop exchange without a native bridge code", async () => {
    mockedDesktop.fetchShellBootstrapCode.mockResolvedValue(null);
    mocked.fetchMe.mockRejectedValue(new Error("anon"));
    expect(await useAuthStore.getState().boot()).toBe(false);
    expect(apiClient.api.post).not.toHaveBeenCalled();
    expect(useAuthStore.getState().status).toBe("anonymous");
  });

  it("boot falls through to login when the code exchange fails", async () => {
    mockedDesktop.fetchShellBootstrapCode.mockResolvedValue("spent-code");
    mocked.fetchMe.mockRejectedValue(new Error("anon"));
    vi.mocked(apiClient.api.post).mockRejectedValueOnce(new Error("rejected"));
    expect(await useAuthStore.getState().boot()).toBe(false);
    expect(useAuthStore.getState().status).toBe("anonymous");
  });

  it("login and register set the user; logout clears it", async () => {
    mocked.login.mockResolvedValue(USER);
    expect(await useAuthStore.getState().login("a@b.c", "pw")).toBe(true);
    expect(useAuthStore.getState().status).toBe("authenticated");

    mocked.logout.mockResolvedValue(undefined);
    await useAuthStore.getState().logout();
    expect(useAuthStore.getState().user).toBeNull();
    expect(useAuthStore.getState().status).toBe("anonymous");
  });

  it("register reports ok / disabled / failed outcomes", async () => {
    mocked.register.mockResolvedValue(USER);
    expect(await useAuthStore.getState().register("a@b.c", "pw", "A")).toBe("ok");
    expect(useAuthStore.getState().status).toBe("authenticated");

    useAuthStore.setState({ user: null, loading: false, status: "anonymous", error: null });
    const forbidden = new AxiosError("Request failed", "ERR_BAD_REQUEST", undefined, undefined, {
      status: 403,
      statusText: "Forbidden",
      data: { detail: "Registration is disabled" },
      headers: {},
      config: {},
    } as never);
    mocked.register.mockRejectedValue(forbidden);
    expect(await useAuthStore.getState().register("a@b.c", "pw")).toBe("disabled");

    useAuthStore.setState({ user: null, loading: false, status: "anonymous", error: null });
    mocked.register.mockRejectedValue(new Error("boom"));
    expect(await useAuthStore.getState().register("a@b.c", "pw")).toBe("failed");
    expect(useAuthStore.getState().status).toBe("anonymous");
  });

  it("dropToLogin lands anonymous without an API call", async () => {
    useAuthStore.setState({
      user: { ...USER },
      loading: false,
      status: "authenticated",
      error: null,
    });
    useAuthStore.getState().dropToLogin();
    expect(useAuthStore.getState().status).toBe("anonymous");
    expect(useAuthStore.getState().user).toBeNull();
    expect(mocked.logout).not.toHaveBeenCalled();
  });

  it("reset clears user state", () => {
    useAuthStore.setState({ user: { ...USER } });
    useAuthStore.getState().reset();
    expect(useAuthStore.getState().user).toBeNull();
  });
});
