import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  dismissNotifications,
  fetchNotifications,
  markNotificationsRead,
} from "@/api/engagement";
import { NotificationsInbox } from "@/pages/NotificationsInbox";
import type { NotificationItem } from "@/types/wire";

vi.mock("@/api/engagement", async (importOriginal) => {
  const mod = await importOriginal<typeof import("@/api/engagement")>();
  return {
    ...mod,
    fetchNotifications: vi.fn(),
    markNotificationsRead: vi.fn().mockResolvedValue({ marked: 1 }),
    dismissNotifications: vi.fn().mockResolvedValue({ marked: 1 }),
  };
});

const mockFetch = vi.mocked(fetchNotifications);
const mockMarkRead = vi.mocked(markNotificationsRead);
const mockDismiss = vi.mocked(dismissNotifications);

function item(overrides: Partial<NotificationItem> = {}): NotificationItem {
  return {
    id: "r1",
    notification_id: "n1",
    kind: "new_posting_match",
    severity: "info",
    status: "unread",
    title: "New match",
    body: "A role you may like.",
    payload: { link: "/jobs/42" },
    source_ref: {},
    thread_key: null,
    read_at: null,
    dismissed_at: null,
    created_at: "2026-09-01T00:00:00Z",
    ...overrides,
  };
}

function renderInbox() {
  return render(
    <MemoryRouter initialEntries={["/notifications"]}>
      <Routes>
        <Route path="/notifications" element={<NotificationsInbox />} />
        <Route path="/jobs/42" element={<div>job detail page</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("NotificationsInbox (rc.3 failure paths)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockFetch.mockResolvedValue({ items: [item()], unread_count: 1 });
    mockMarkRead.mockResolvedValue({ marked: 1 });
    mockDismiss.mockResolvedValue({ marked: 1 });
  });

  it("dismisses a row and it stays gone after a refetch", async () => {
    const first = renderInbox();
    await screen.findByText("New match");
    fireEvent.click(screen.getByLabelText("Dismiss notification"));
    await waitFor(() => expect(mockDismiss).toHaveBeenCalledWith(["r1"]));
    expect(screen.queryByText("New match")).toBeNull();
    first.unmount();

    mockFetch.mockResolvedValue({ items: [], unread_count: 0 });
    renderInbox();
    await waitFor(() => expect(screen.queryByText("New match")).toBeNull());
  });

  it("still navigates when mark-read rejects", async () => {
    mockMarkRead.mockRejectedValue(new Error("offline"));
    renderInbox();
    fireEvent.click(await screen.findByText("New match"));
    expect(await screen.findByText("job detail page")).toBeInTheDocument();
  });

  it("shows a non-blocking error when a linkless row's mark-read fails", async () => {
    mockMarkRead.mockRejectedValue(new Error("offline"));
    mockFetch.mockResolvedValue({
      items: [item({ payload: {} })],
      unread_count: 1,
    });
    renderInbox();
    fireEvent.click(await screen.findByText("New match"));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Couldn't update notifications — try again.",
    );
    expect(screen.getByText("New match")).toBeInTheDocument();
  });

  it("mark-all read updates the unread count", async () => {
    mockFetch.mockResolvedValue({
      items: [
        item({ id: "r1", notification_id: "n1" }),
        item({ id: "r2", notification_id: "n2", title: "Second match" }),
      ],
      unread_count: 2,
    });
    renderInbox();
    await screen.findByText("2 unread");
    fireEvent.click(screen.getByRole("button", { name: "Mark all read" }));
    await waitFor(() => expect(mockMarkRead).toHaveBeenCalledWith([]));
    expect(await screen.findByText("0 unread")).toBeInTheDocument();
  });

  it("shows an alert with retry when loading fails and recovers", async () => {
    mockFetch.mockRejectedValueOnce(new Error("offline"));
    renderInbox();
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load notifications.");
    expect(screen.queryByText("Nothing yet — fit alerts land here.")).toBeNull();
    mockFetch.mockResolvedValueOnce({ items: [item()], unread_count: 1 });
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("New match")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("restores a dismissed row and alerts when dismiss fails", async () => {
    mockDismiss.mockRejectedValueOnce(new Error("offline"));
    renderInbox();
    await screen.findByText("New match");
    fireEvent.click(screen.getByLabelText("Dismiss notification"));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Couldn't update notifications — try again.",
    );
    expect(screen.getByText("New match")).toBeInTheDocument();
  });

  it("restores the unread count and alerts when mark-all fails", async () => {
    mockMarkRead.mockRejectedValueOnce(new Error("offline"));
    renderInbox();
    await screen.findByText("1 unread");
    fireEvent.click(screen.getByRole("button", { name: "Mark all read" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Couldn't update notifications — try again.",
    );
    expect(screen.getByText("1 unread")).toBeInTheDocument();
    expect(screen.getByText("New match")).toBeInTheDocument();
  });
});
