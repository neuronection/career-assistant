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

  test("an explicit choice persists under the existing storage key", async () => {
    await setAppLocale("fr");
    const stored = window.localStorage.getItem("ca.locale");
    expect(stored).toBe("fr");
    expect(resolveLocale(stored, ["de-DE"], "de-DE")).toBe("fr");
  });
});

describe("BCP-47 chain", () => {
  test("matches shipped codes case-insensitively", () => {
    expect(resolveLocale(null, ["zh-hans"], "zh-hans")).toBe("zh-Hans");
    expect(resolveLocale(null, ["ZH-HANS"], "ZH-HANS")).toBe("zh-Hans");
  });

  test("walks the subtag chain to the first shipped match", () => {
    expect(resolveLocale(null, ["zh-Hans-CN"], "zh-Hans-CN")).toBe("zh-Hans");
    expect(resolveLocale(null, ["de-AT"], "de-AT")).toBe("de");
    expect(resolveLocale(null, ["en-GB"], "en-GB")).toBe("en");
  });

  test("takes the first shipped match in navigator order", () => {
    expect(resolveLocale(null, ["pt-BR", "fr-CA", "de-DE"], "pt-BR")).toBe("fr");
  });

  test("falls back to English when nothing is shipped", () => {
    expect(resolveLocale(null, ["ja-JP"], "ja-JP")).toBe("en");
    expect(resolveLocale(null, [], undefined)).toBe("en");
    expect(resolveLocale(null, null, null)).toBe("en");
  });

  test("uses navigator.language when languages is absent", () => {
    expect(resolveLocale(null, undefined, "el-GR")).toBe("el");
  });
});

describe("H14 simplified-Chinese mapping", () => {
  test.each([
    ["zh-TW"],
    ["zh-HK"],
    ["zh-MO"],
    ["zh-Hant"],
    ["zh-Hant-TW"],
    ["ZH-HANT"],
    ["zh-CN"],
    ["zh-SG"],
  ])("%s resolves to zh-Hans", (tag) => {
    expect(resolveLocale(null, [tag], tag)).toBe("zh-Hans");
  });

  test("H14 applies before an English fallback in the same browser list", () => {
    expect(resolveLocale(null, ["zh-TW", "en-US", "en"], "zh-TW")).toBe("zh-Hans");
  });

  test("a stored zh-TW maps to zh-Hans", () => {
    expect(resolveLocale("zh-TW", ["de-DE"], "de-DE")).toBe("zh-Hans");
  });
});
