import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { SettingsShell } from "@/components/SettingsShell";
import { SETTINGS_HOME, settingsNav } from "@/config/settingsNav";

function renderSettings(initialEntry: string) {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <Routes>
        <Route path="/settings" element={<SettingsShell />}>
          <Route path="general" element={<p>general body</p>} />
          <Route path="account" element={<p>account body</p>} />
        </Route>
      </Routes>
    </MemoryRouter>
  );
}

describe("settings General route and nav (plan 82 H2)", () => {
  it("General is the first personal entry and the settings landing", () => {
    expect(SETTINGS_HOME).toBe("/settings/general");
    expect(settingsNav[0]?.to).toBe(SETTINGS_HOME);
    expect(settingsNav[0]?.sectionKey).toBe("personal");
    expect(settingsNav[0]?.labelKey).toBe("settingsNav.general.label");
    expect(settingsNav[0]?.descriptionKey).toBe("settingsNav.general.description");
    // Account stays a declared surface after the split.
    expect(settingsNav.some((item) => item.to === "/settings/account")).toBe(true);
  });

  it("lands /settings/general on the General nav item", () => {
    renderSettings("/settings/general");
    expect(screen.getByText("general body")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /General/ })).toHaveAttribute(
      "aria-current",
      "page"
    );
  });

  it("keeps /settings/account on the Account nav item", () => {
    renderSettings("/settings/account");
    expect(screen.getByText("account body")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Account/ })).toHaveAttribute(
      "aria-current",
      "page"
    );
  });
});
