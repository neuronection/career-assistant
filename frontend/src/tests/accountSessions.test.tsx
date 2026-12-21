import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as adminApi from "@/api/admin";
import * as backgroundJobsApi from "@/api/backgroundJobs";
import * as profilesApi from "@/api/profiles";
import { Account } from "@/pages/settings/Account";
import { useAuthStore } from "@/stores/authStore";
import { useProfilesStore } from "@/stores/profilesStore";

vi.mock("@/api/admin", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/admin")>();
  return {
    ...actual,
    listMySessions: vi.fn(),
    revokeMySession: vi.fn(),
    revokeOtherSessions: vi.fn(),
    changeMyPassword: vi.fn(),
    deleteMyAccount: vi.fn(),
    logoutAllDevices: vi.fn(),
  };
});

vi.mock("@/api/backgroundJobs", () => ({
  requestExport: vi.fn(),
  fetchBackgroundJob: vi.fn(),
  downloadExport: vi.fn(),
  cancelBackgroundJob: vi.fn(),
  isTerminal: (job: { status: string }) =>
    ["succeeded", "failed", "cancelled"].includes(job.status),
}));

vi.mock("@/api/profiles", () => ({
  listProfiles: vi.fn(),
  createProfile: vi.fn(),
  patchProfile: vi.fn(),
  deleteProfile: vi.fn(),
}));

const mocked = vi.mocked(adminApi);

const SESSIONS: adminApi.UserSession[] = [
  {
    id: "fam-1",
    client_label: "Firefox on Linux",
    ip: "203.0.113.9",
    user_agent: "Mozilla/5.0 (X11; Linux x86_64) Firefox/128.0",
    last_seen_at: "2026-09-05T10:00:00Z",
    created_at: "2026-09-01T10:00:00Z",
    expires_at: "2026-10-01T10:00:00Z",
    revoked_at: null,
    current: true,
  },
  {
    id: "fam-2",
    client_label: "Phone",
    ip: null,
    user_agent: null,
    last_seen_at: null,
    created_at: null,
    expires_at: "2026-10-01T10:00:00Z",
    revoked_at: null,
    current: false,
  },
];

const ME = {
  id: "u-admin",
  email: "ada@example.com",
  full_name: "Ada Lovelace",
  is_active: true,
  is_admin: true,
};

const PROFILES = [{ id: "p-1", name: "Default", color: null, is_default: true }];

describe("Account sessions device facts (rc.3)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({
      user: ME,
      loading: false,
      status: "authenticated",
      error: null,
    });
    useProfilesStore.setState({
      profiles: PROFILES,
      currentId: "p-1",
      epoch: 1,
    } as never);
    mocked.listMySessions.mockResolvedValue(SESSIONS);
    mocked.revokeMySession.mockResolvedValue(undefined);
    mocked.revokeOtherSessions.mockResolvedValue({ revoked: 1 });
    mocked.changeMyPassword.mockResolvedValue(ME);
    mocked.deleteMyAccount.mockResolvedValue(undefined);
    mocked.logoutAllDevices.mockResolvedValue(undefined);
    vi.mocked(profilesApi.listProfiles).mockResolvedValue(PROFILES);
    vi.mocked(profilesApi.createProfile).mockResolvedValue(PROFILES[0]);
    vi.mocked(profilesApi.patchProfile).mockResolvedValue(PROFILES[0]);
    vi.mocked(backgroundJobsApi.requestExport).mockResolvedValue("job-1");
    vi.mocked(backgroundJobsApi.downloadExport).mockResolvedValue(undefined);
  });

  it("renders last seen, IP and client for a session", async () => {
    render(<Account />);
    await screen.findByText("Firefox on Linux");
    const rows = document.querySelectorAll('[data-as="account-session-row"]');
    const row = within(rows[0] as HTMLElement);
    expect(row.getByText(/^Last seen /)).toBeInTheDocument();
    expect(row.getByText("IP 203.0.113.9")).toBeInTheDocument();
    expect(
      row.getByText("Client Mozilla/5.0 (X11; Linux x86_64) Firefox/128.0"),
    ).toBeInTheDocument();
  });

  it("renders the unknown state for a pre-device-facts session", async () => {
    render(<Account />);
    await screen.findByText("Phone");
    const rows = document.querySelectorAll('[data-as="account-session-row"]');
    const row = within(rows[1] as HTMLElement);
    expect(row.getByText("Last seen Unknown")).toBeInTheDocument();
    expect(row.getByText("IP Unknown")).toBeInTheDocument();
    expect(row.getByText("Client Unknown")).toBeInTheDocument();
  });

  it("sign-out-everywhere still targets the API", async () => {
    render(<Account />);
    fireEvent.click(await screen.findByTestId("logout-all"));
    const modal = screen.getByRole("dialog", { name: "Sign out on every device?" });
    fireEvent.click(within(modal).getByRole("button", { name: "Sign out everywhere" }));
    await waitFor(() => expect(mocked.logoutAllDevices).toHaveBeenCalled());
    expect(mocked.revokeOtherSessions).not.toHaveBeenCalled();
  });

  it("revokes other sessions through the dedicated endpoint and keeps this device signed in", async () => {
    const after = SESSIONS.map((session) =>
      session.current
        ? session
        : { ...session, revoked_at: "2026-09-06T10:00:00Z" },
    );
    mocked.listMySessions
      .mockResolvedValueOnce(SESSIONS)
      .mockResolvedValueOnce(after);
    render(<Account />);
    const trigger = await screen.findByTestId("logout-others");
    expect(trigger).toBeEnabled();
    fireEvent.click(trigger);
    const modal = screen.getByRole("dialog", { name: "Sign out other devices?" });
    expect(mocked.revokeOtherSessions).not.toHaveBeenCalled();
    fireEvent.click(within(modal).getByRole("button", { name: "Sign out other devices" }));
    await waitFor(() => expect(mocked.revokeOtherSessions).toHaveBeenCalledTimes(1));
    expect(mocked.logoutAllDevices).not.toHaveBeenCalled();
    await waitFor(() => expect(mocked.listMySessions).toHaveBeenCalledTimes(2));
    expect(useAuthStore.getState().status).toBe("authenticated");
    const message = await screen.findByTestId("sessions-message");
    expect(message).toHaveTextContent("Other devices signed out.");
    expect(message).toHaveAttribute("role", "status");
    expect(message).toHaveFocus();
    const rows = document.querySelectorAll('[data-as="account-session-row"]');
    expect(rows[0]).toHaveAttribute("data-current", "true");
    expect(rows[0]).not.toHaveAttribute("data-revoked");
    expect(rows[1]).toHaveAttribute("data-revoked", "true");
    expect(screen.getByTestId("logout-others")).toBeDisabled();
    expect(screen.getByTestId("sessions-no-others")).toHaveTextContent(
      "No other active devices to sign out.",
    );
  });

  it("disables sign-out-other-sessions when only this device is signed in", async () => {
    mocked.listMySessions.mockResolvedValue([SESSIONS[0]]);
    render(<Account />);
    await screen.findByText("Firefox on Linux");
    expect(screen.getByTestId("logout-others")).toBeDisabled();
    expect(screen.getByTestId("sessions-no-others")).toHaveTextContent(
      "No other active devices to sign out.",
    );
    expect(screen.getByTestId("logout-all")).toBeEnabled();
  });
});
