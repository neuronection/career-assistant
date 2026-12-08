import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { localeOptions, UserMenu } from "@neuronection/assistant-ui";
import * as i18nApi from "@/api/i18n";
import { General } from "@/pages/settings/General";
import { SUPPORTED_LOCALES, setAppLocale } from "@/lib/i18n";
import { useAuthStore } from "@/stores/authStore";
import { useLocaleStore } from "@/stores/localeStore";

vi.mock("@/api/i18n", () => ({
  fetchLocale: vi.fn(async () => ({
    locale: "en",
    supported: ["en", "de", "el", "es", "fr", "zh-Hans"],
  })),
  setMyLocale: vi.fn(async (locale: string) => ({
    locale,
    supported: ["en", "de", "el", "es", "fr", "zh-Hans"],
  })),
  fetchInstanceLocale: vi.fn(async () => ({
    locale: "en",
    supported: ["en", "de", "el", "es", "fr", "zh-Hans"],
  })),
  setInstanceLocale: vi.fn(async (locale: string) => ({
    locale,
    supported: ["en", "de", "el", "es", "fr", "zh-Hans"],
  })),
}));

const mocked = vi.mocked(i18nApi);

const state = (locale: string) => ({ locale, supported: [...SUPPORTED_LOCALES] });

beforeEach(async () => {
  vi.clearAllMocks();
  await setAppLocale("en");
  useLocaleStore.setState({
    locale: "en",
    instanceLocale: "en",
    busy: false,
    error: null,
  });
  useAuthStore.setState({
    user: { id: "u1", email: "a@b.c", full_name: "A", is_active: true, is_admin: false },
    loading: false,
    status: "authenticated",
    error: null,
  } as never);
});

afterEach(async () => {
  await setAppLocale("en");
});

describe("Settings → General (plan 82 H2)", () => {
  it("renders the General scaffold, interface language and no fake theme control", async () => {
    render(<General />);

    expect(await screen.findByTestId("general-page")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "General" })).toBeInTheDocument();
    expect(screen.getByTestId("settings-section-appearance")).toBeInTheDocument();
    expect(await screen.findByRole("combobox", { name: "English" })).toBeInTheDocument();
    // Career has no theme surface: nothing is invented for it.
    expect(screen.queryByTestId("settings-section-theme")).toBeNull();
    // Non-admins never see the instance-default control.
    expect(screen.queryByText("Instance default")).toBeNull();
  });

  it("reads the same store value the account menu writes", async () => {
    await act(async () => {
      await useLocaleStore.getState().setLocale("de");
    });
    render(<General />);

    // Both surfaces are now German, and the card shows the store value.
    expect(
      await screen.findByRole("heading", { level: 1, name: "Allgemein" })
    ).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "German — Deutsch" })).toBeInTheDocument();
  });

  it("a change from the account menu updates the General card", async () => {
    mocked.setMyLocale.mockResolvedValue(state("de"));

    function MenuAndGeneral() {
      const locale = useLocaleStore((s) => s.locale);
      const setLocale = useLocaleStore((s) => s.setLocale);
      return (
        <>
          <UserMenu
            user={{ email: "ada@example.com" }}
            language={locale}
            onLanguageChange={(next) => void setLocale(next)}
            languages={localeOptions([...SUPPORTED_LOCALES]).map(({ value, label }) => ({
              id: value,
              label,
            }))}
            items={[{ id: "settings", label: "Settings" }]}
            onItemSelect={() => undefined}
            onLogout={() => undefined}
            logoutLabel="Sign out"
          />
          <General />
        </>
      );
    }

    const user = userEvent.setup();
    render(<MenuAndGeneral />);
    await user.click(screen.getByRole("button", { name: "Open user menu" }));
    await user.click(screen.getByRole("menuitem", { name: /Language/ }));
    fireEvent.click(screen.getByRole("menuitemcheckbox", { name: /Deutsch/ }));

    await waitFor(() => expect(mocked.setMyLocale).toHaveBeenCalledWith("de"));
    await waitFor(() =>
      expect(screen.getByRole("combobox", { name: "German — Deutsch" })).toBeInTheDocument()
    );
    expect(useLocaleStore.getState().locale).toBe("de");
  });

  it("admins get the instance default without changing their own locale", async () => {
    useAuthStore.setState({
      user: { id: "u1", email: "a@b.c", full_name: "A", is_active: true, is_admin: true },
      loading: false,
      status: "authenticated",
      error: null,
    } as never);
    mocked.fetchInstanceLocale.mockResolvedValue(state("fr"));

    render(<General />);

    expect(await screen.findByText("Instance default")).toBeInTheDocument();
    expect(
      await screen.findByRole("combobox", { name: "French — français" })
    ).toBeInTheDocument();
    // The user's own locale is a separate value.
    expect(screen.getByRole("combobox", { name: "English" })).toBeInTheDocument();
    expect(useLocaleStore.getState().locale).toBe("en");
    expect(useLocaleStore.getState().instanceLocale).toBe("fr");
  });
});
