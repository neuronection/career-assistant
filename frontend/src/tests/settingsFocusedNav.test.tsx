import { beforeEach, describe, expect, it } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link, MemoryRouter, Route, Routes } from "react-router-dom";
import { createMemoryRouter, RouterProvider } from "react-router-dom";

import { Layout } from "@/components/Layout";
import { SettingsShell } from "@/components/SettingsShell";
import { useAuthStore } from "@/stores/authStore";
import { useBootstrapStore } from "@/stores/bootstrapStore";
import { useChatStore } from "@/stores/chatStore";
import { expectNoA11yViolations } from "@/tests/a11y";

function setAppState(admin = false) {
  useAuthStore.setState({
    user: {
      id: "user-1",
      email: "owner@example.com",
      full_name: "Owner",
      is_admin: admin,
    } as never,
    loading: false,
    status: "authenticated",
    error: null,
    loadUser: async () => {},
  } as never);
  useChatStore.setState({
    chatMode: "bubble",
    chatModeChosen: true,
    sessions: [],
    loadSessions: async () => {},
  } as never);
  useBootstrapStore.setState({
    bootstrap: {
      onboarding_path: "explore",
      auth_mode: "open",
      ai: { configured: true, setup_dismissed: true },
      features: {},
    } as never,
    loaded: true,
  } as never);
}

function AppRoutes() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route
          path="/"
          element={
            <div>
              <p>home page</p>
              <Link to="/settings/account">Open settings</Link>
            </div>
          }
        />
        <Route
          path="/rankings"
          element={
            <div>
              <p>rankings page</p>
              <Link to="/settings/account">Open settings</Link>
            </div>
          }
        />
        <Route path="/settings" element={<SettingsShell />}>
          <Route path="account" element={<p>account body</p>} />
          <Route path="general" element={<p>general body</p>} />
        </Route>
      </Route>
    </Routes>
  );
}

describe("focused settings navigation (plan 251 / ADR-0086)", () => {
  beforeEach(() => {
    setAppState(false);
  });

  it("renders exactly one settings nav and no primary app nav on settings routes", async () => {
    const { container } = render(
      <MemoryRouter initialEntries={["/settings/account"]}>
        <AppRoutes />
      </MemoryRouter>,
    );
    expect(await screen.findByText("account body")).toBeInTheDocument();
    expect(container.querySelectorAll("nav")).toHaveLength(1);
    expect(container.querySelector('[data-focused-settings]')).not.toBeNull();
    expect(
      container.querySelector('[data-as="focused-settings-header"]'),
    ).not.toBeNull();
    expect(screen.queryByRole("button", { name: "Open navigation" })).toBeNull();
    // The trigger is still in the focused settings nav, not the app sidebar.
    expect(
      container.querySelector('[data-testid="settings-nav"]'),
    ).not.toBeNull();
    await expectNoA11yViolations(container);
  });

  it("moves focus into settings on enter and Back returns to the previous non-settings route", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/rankings"]}>
        <AppRoutes />
      </MemoryRouter>,
    );
    expect(await screen.findByText("rankings page")).toBeInTheDocument();
    await user.click(
      screen.getAllByRole("link", { name: "Open settings" })[0]!,
    );
    expect(await screen.findByText("account body")).toBeInTheDocument();
    await waitFor(() => {
      const active = document.activeElement as HTMLElement | null;
      expect(active?.closest("nav")).not.toBeNull();
    });

    await user.click(screen.getByRole("button", { name: "Back to app" }));
    expect(await screen.findByText("rankings page")).toBeInTheDocument();
    await waitFor(() =>
      expect(document.getElementById("main")).toHaveFocus(),
    );
  });

  it("Back falls back to the app home for direct deep links", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/settings/account"]}>
        <AppRoutes />
      </MemoryRouter>,
    );
    expect(await screen.findByText("account body")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Back to app" }));
    expect(await screen.findByText("home page")).toBeInTheDocument();
  });

  it("keeps browser history working across settings routes", async () => {
    const router = createMemoryRouter(
      [
        {
          element: <Layout />,
          children: [
            { path: "/rankings", element: <p>rankings page</p> },
            {
              path: "/settings",
              element: <SettingsShell />,
              children: [{ path: "account", element: <p>account body</p> }],
            },
          ],
        },
      ],
      { initialEntries: ["/rankings"] },
    );
    render(<RouterProvider router={router} />);
    expect(await screen.findByText("rankings page")).toBeInTheDocument();
    await router.navigate("/settings/account");
    expect(await screen.findByText("account body")).toBeInTheDocument();
    await router.navigate(-1);
    expect(await screen.findByText("rankings page")).toBeInTheDocument();
  });

  it("hides admin-only settings entries for non-admin users", async () => {
    render(
      <MemoryRouter initialEntries={["/settings/account"]}>
        <AppRoutes />
      </MemoryRouter>,
    );
    expect(await screen.findByText("account body")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Instance personas/i }),
    ).not.toBeInTheDocument();
  });
});
