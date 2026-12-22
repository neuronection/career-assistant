import { renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const stream = vi.hoisted(() => vi.fn(() => new Promise<void>(() => {})));

vi.mock("@/api/notificationStream", () => ({ streamNotifications: stream }));
vi.mock("@/api/engagement", () => ({
  fetchUnreadCount: vi.fn().mockResolvedValue({ unread_count: 4 }),
}));

import { useNotificationStream } from "@/hooks/useNotificationStream";

type CaptureWindow = Window & { __CA_SCREENSHOT_CAPTURE__?: boolean };

beforeEach(() => {
  stream.mockClear();
});

afterEach(() => {
  delete (window as CaptureWindow).__CA_SCREENSHOT_CAPTURE__;
});

describe("useNotificationStream", () => {
  it("skips the live stream while capturing screenshots", async () => {
    (window as CaptureWindow).__CA_SCREENSHOT_CAPTURE__ = true;
    const { result } = renderHook(() => useNotificationStream());
    await waitFor(() => expect(result.current.unreadCount).toBe(4));
    expect(stream).not.toHaveBeenCalled();
  });

  it("connects the live stream normally", async () => {
    const { result } = renderHook(() => useNotificationStream());
    await waitFor(() => expect(stream).toHaveBeenCalledTimes(1));
    expect(result.current.unreadCount).toBe(4);
  });
});
