import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import i18next from "i18next";

import { localeOptions, UserMenu } from "@neuronection/assistant-ui";
import * as i18nApi from "@/api/i18n";
import { SUPPORTED_LOCALES, setAppLocale } from "@/lib/i18n";
import { useLocaleStore } from "@/stores/localeStore";

vi.mock("@/api/i18n", () => ({
  fetchLocale: vi.fn(),
  setMyLocale: vi.fn(),
  fetchInstanceLocale: vi.fn(),
  setInstanceLocale: vi.fn(),
}));

const mocked = vi.mocked(i18nApi);

function resetStore() {
  useLocaleStore.setState({
    locale: "en",
    instanceLocale: "en",
    busy: false,
    error: null,
  });
}

beforeEach(async () => {
  vi.clearAllMocks();
  await setAppLocale("en");
  resetStore();
});

afterEach(async () => {
  await setAppLocale("en");
  resetStore();
});

const state = (locale: string) => ({ locale, supported: [...SUPPORTED_LOCALES] });

describe("localeStore — one owner for interface language", () => {
  it("load() fetches the server locale and applies it", async () => {
    mocked.fetchLocale.mockResolvedValue(state("de"));
    await act(async () => {
      await useLocaleStore.getState().load();
    });
    expect(useLocaleStore.getState().locale).toBe("de");
    expect(i18next.language).toBe("de");
    expect(document.documentElement.lang).toBe("de");
  });

  it("setLocale() persists to the server then applies the returned locale", async () => {
    mocked.setMyLocale.mockResolvedValue(state("de"));
    await act(async () => {
      await useLocaleStore.getState().setLocale("de");
    });
    expect(mocked.setMyLocale).toHaveBeenCalledWith("de");
    expect(useLocaleStore.getState().locale).toBe("de");
    expect(useLocaleStore.getState().error).toBeNull();
    expect(i18next.language).toBe("de");
    expect(document.documentElement.lang).toBe("de");
  });

  it("a failed setLocale() keeps the previous locale and records the error", async () => {
    mocked.setMyLocale.mockRejectedValue(new Error("offline"));
    await act(async () => {
      await useLocaleStore.getState().setLocale("de");
    });
    const current = useLocaleStore.getState();
    expect(current.locale).toBe("en");
    expect(current.error).toBe("account.localeError");
    expect(current.busy).toBe(false);
    expect(i18next.language).toBe("en");
    expect(document.documentElement.lang).not.toBe("de");
  });

  it("the instance default is independent of the user's own locale", async () => {
    mocked.fetchInstanceLocale.mockResolvedValue(state("fr"));
    await act(async () => {
      await useLocaleStore.getState().loadInstance();
    });
    expect(useLocaleStore.getState().instanceLocale).toBe("fr");
    expect(useLocaleStore.getState().locale).toBe("en");

    mocked.setInstanceLocale.mockResolvedValue(state("es"));
    await act(async () => {
      await useLocaleStore.getState().setInstanceLocale("es");
    });
    expect(useLocaleStore.getState().instanceLocale).toBe("es");
    expect(useLocaleStore.getState().locale).toBe("en");
  });

  it("the account-menu quick switch calls the server and updates the same store", async () => {
    mocked.setMyLocale.mockResolvedValue(state("de"));

    function LocaleMenuHarness() {
      const locale = useLocaleStore((s) => s.locale);
      const setLocale = useLocaleStore((s) => s.setLocale);
      return (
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
      );
    }

    const user = userEvent.setup();
    render(<LocaleMenuHarness />);
    await user.click(screen.getByRole("button", { name: "Open user menu" }));
    await user.click(screen.getByRole("menuitem", { name: /Language/ }));
    fireEvent.click(screen.getByRole("menuitemcheckbox", { name: /Deutsch/ }));

    await waitFor(() => expect(mocked.setMyLocale).toHaveBeenCalledWith("de"));
    await waitFor(() => expect(useLocaleStore.getState().locale).toBe("de"));
    expect(i18next.language).toBe("de");
    expect(document.documentElement.lang).toBe("de");
  });
});
