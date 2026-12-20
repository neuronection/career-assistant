import { beforeEach, describe, expect, it, vi } from "vitest";

const apiMocks = vi.hoisted(() => ({ get: vi.fn() }));

vi.mock("@/api/client", () => ({
  api: { get: apiMocks.get },
  apiDetail: vi.fn(),
}));

import { fetchTasks } from "@/api/ai";

describe("AI API task-scope requests", () => {
  beforeEach(() => {
    apiMocks.get.mockReset().mockResolvedValue({ data: [] });
  });

  it("requests personal tasks with the user scope", async () => {
    await fetchTasks("user");
    expect(apiMocks.get).toHaveBeenCalledWith("/ai/tasks", {
      params: { scope: "user" },
    });
  });

  it("requests instance tasks with the system scope", async () => {
    await fetchTasks("system");
    expect(apiMocks.get).toHaveBeenCalledWith("/ai/tasks", {
      params: { scope: "system" },
    });
  });

  it("omits scope when no scope is requested", async () => {
    await fetchTasks();
    expect(apiMocks.get).toHaveBeenCalledWith("/ai/tasks", { params: undefined });
  });
});
