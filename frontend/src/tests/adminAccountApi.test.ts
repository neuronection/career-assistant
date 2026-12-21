import { beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "@/api/client";
import { revokeOtherSessions } from "@/api/admin";

vi.mock("@/api/client", () => ({
  api: { post: vi.fn() },
}));

const mockedPost = vi.mocked(api.post);

describe("revokeOtherSessions API wrapper", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("posts to the dedicated revoke-others route and returns the revoked count", async () => {
    mockedPost.mockResolvedValue({ data: { revoked: 2 } });
    await expect(revokeOtherSessions()).resolves.toEqual({ revoked: 2 });
    expect(mockedPost).toHaveBeenCalledWith("/me/sessions/revoke-others");
  });

  it("defaults a missing count to zero", async () => {
    mockedPost.mockResolvedValue({ data: {} });
    await expect(revokeOtherSessions()).resolves.toEqual({ revoked: 0 });
  });
});
