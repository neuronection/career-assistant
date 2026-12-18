import { AxiosError, type AxiosResponse } from "axios";
import { describe, expect, it } from "vitest";

import { McpApiError, asMcpApiError } from "@/api/mcp";

function axiosError(
  status: number,
  data: unknown,
  headers: Record<string, string> = {},
): AxiosError {
  const response = {
    status,
    statusText: "Error",
    data,
    headers,
    config: {},
  } as unknown as AxiosResponse;
  return new AxiosError(
    `Request failed with status code ${status}`,
    "ERR_BAD_REQUEST",
    undefined,
    undefined,
    response,
  );
}

describe("MCP API error mapping (plan 258 T3.3c)", () => {
  it("maps a network failure to offline and marks it retryable", () => {
    const error = asMcpApiError(new AxiosError("Network Error", "ERR_NETWORK"));
    expect(error).toBeInstanceOf(McpApiError);
    expect(error.code).toBe("offline");
    expect(error.retryable).toBe(true);
    expect(error.requestId).toBeNull();
  });

  it("preserves server detail codes and messages", () => {
    const error = asMcpApiError(
      axiosError(403, {
        detail: { code: "admin_disabled", message: "Proposal tools are disabled" },
      }),
      );
    expect(error.code).toBe("admin_disabled");
    expect(error.status).toBe(403);
    expect(error.message).toBe("Proposal tools are disabled");
  });

  it("maps profile and status failures onto the closed codes", () => {
    expect(asMcpApiError(axiosError(403, { detail: "profile not allowed" })).code).toBe(
      "wrong_profile",
    );
    expect(asMcpApiError(axiosError(404, { detail: "Not Found" })).code).toBe("not_found");
    expect(asMcpApiError(axiosError(405, { detail: "Method Not Allowed" })).code).toBe(
      "unsupported",
    );
    expect(asMcpApiError(axiosError(501, { detail: "Not Implemented" })).code).toBe(
      "unsupported",
    );
    expect(asMcpApiError(axiosError(409, { detail: "conflict" })).code).toBe("conflict");
    expect(asMcpApiError(axiosError(422, { detail: "bad body" })).code).toBe("validation");
    expect(asMcpApiError(axiosError(429, { detail: "slow down" })).code).toBe("rate_limited");
    expect(asMcpApiError(axiosError(503, { detail: "down" })).code).toBe("server");
  });

  it("extracts the request id from the x-request-id header or detail", () => {
    const header = asMcpApiError(
      axiosError(503, { detail: "down" }, { "x-request-id": "req-header-1" }),
    );
    expect(header.requestId).toBe("req-header-1");
    expect(header.retryable).toBe(true);

    const detail = asMcpApiError(
      axiosError(409, { detail: { code: "conflict", request_id: "req-detail-2" } }),
    );
    expect(detail.requestId).toBe("req-detail-2");
    expect(detail.retryable).toBe(false);
  });

  it("renders pydantic error arrays as readable messages and returns the same typed error", () => {
    const error = asMcpApiError(
      axiosError(422, {
        detail: [{ loc: ["body", "label"], msg: "too long" }],
      }),
    );
    expect(error.message).toBe("body.label: too long");
    expect(asMcpApiError(error)).toBe(error);
  });
});
