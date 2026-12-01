import { afterEach, describe, expect, test } from "vitest";

import { resolveLocale, setAppLocale } from "@/lib/i18n";

afterEach(async () => {
  await setAppLocale("en");
});

describe("startup locale resolution", () => {
  test("an explicit stored choice always wins over browser tags", () => {
    expect(resolveLocale("fr", ["de-DE", "zh-Hans"], "de-DE")).toBe("fr");
  });

  test("an unsupported stored value resolves to English, not detection", () => {
    expect(resolveLocale("pt-BR", ["de-DE"], "de-DE")).toBe("en");
  });

  test("keeps an exact shipped script tag", () => {
    expect(resolveLocale(null, ["zh-Hans", "en-US"], "zh-Hans")).toBe("zh-Hans");
    expect(resolveLocale(undefined, ["zh-Hans-CN"], "zh-Hans-CN")).toBe("en");
  });

  test("prefers any exact shipped tag over an earlier base tag", () => {
    expect(resolveLocale(null, ["de-DE", "zh-Hans"], "de-DE")).toBe("zh-Hans");
  });

  test("falls back from a regional tag to its shipped base", () => {
    expect(resolveLocale(null, ["de-AT"], "de-AT")).toBe("de");
    expect(resolveLocale(null, ["en-GB"], "en-GB")).toBe("en");
  });

  test("takes the first supported tag in navigator order", () => {
    expect(resolveLocale(null, ["pt-BR", "fr-CA", "de-DE"], "pt-BR")).toBe("fr");
  });

  test("falls back to English when nothing is shipped", () => {
    expect(resolveLocale(null, ["pt-BR", "ja-JP"], "ja-JP")).toBe("en");
    expect(resolveLocale(null, [], undefined)).toBe("en");
    expect(resolveLocale(null, null, null)).toBe("en");
  });

  test("uses navigator.language when languages is absent", () => {
    expect(resolveLocale(null, undefined, "el-GR")).toBe("el");
  });

  test("an explicit choice persists under the existing storage key", async () => {
    await setAppLocale("fr");
    const stored = window.localStorage.getItem("ca.locale");
    expect(stored).toBe("fr");
    expect(resolveLocale(stored, ["de-DE"], "de-DE")).toBe("fr");
  });
});
