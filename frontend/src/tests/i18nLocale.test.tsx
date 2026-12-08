import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import { General } from "@/pages/settings/General";
import { setAppLocale } from "@/lib/i18n";
import { formatDay } from "@/lib/time";
import { useLocaleStore } from "@/stores/localeStore";
import i18next from "i18next";

const setMyLocale = vi.fn(async (locale: string) => ({ locale, supported: ["en", "de", "el"] }));

vi.mock("@/api/i18n", () => ({
  fetchLocale: vi.fn(async () => ({ locale: "en", supported: ["en", "de", "el"] })),
  setMyLocale: (locale: string) => setMyLocale(locale),
  fetchInstanceLocale: vi.fn(async () => ({ locale: "en", supported: ["en", "de", "el"] })),
  setInstanceLocale: vi.fn(async (locale: string) => ({ locale, supported: ["en", "de", "el"] })),
}));

beforeEach(() => {
  useLocaleStore.setState({ locale: "en", instanceLocale: "en", busy: false, error: null });
  setMyLocale.mockClear();
});

afterEach(async () => {
  await setAppLocale("en");
});

describe("locale switcher (Settings → General)", () => {
  test("choosing German persists and updates i18next + html lang", async () => {
    render(<General />);
    await userEvent.click(await screen.findByRole("combobox", { name: "English" }));
    await userEvent.click(
      await screen.findByRole("option", { name: "German — Deutsch" })
    );

    await waitFor(() => expect(setMyLocale).toHaveBeenCalledWith("de"));
    await waitFor(() => expect(document.documentElement.lang).toBe("de"));
    expect(i18next.language).toBe("de");
    expect(screen.getAllByText("Aussehen").length).toBeGreaterThanOrEqual(1);
  });

  test("Simplified Chinese keeps its script for strings and dates", async () => {
    await setAppLocale("zh-Hans");

    expect(i18next.language).toBe("zh-Hans");
    expect(document.documentElement.lang).toBe("zh-Hans");
    expect(i18next.t("account.appearanceTitle")).toBe("外观");
    expect(formatDay("2026-09-15")).toBe("2026年9月15日");
  });
});
