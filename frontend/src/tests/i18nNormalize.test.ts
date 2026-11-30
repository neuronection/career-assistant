import { describe, expect, test } from "vitest";

import { normalizeLocale } from "@/lib/i18n";

describe("locale normalization", () => {
  test("keeps a script subtag and falls back only to shipped base locales", () => {
    expect(normalizeLocale("zh-Hans")).toBe("zh-Hans");
    expect(normalizeLocale("ZH-HANS")).toBe("zh-Hans");
    expect(normalizeLocale("zh-Hans-CN")).toBe("zh-Hans");
    expect(normalizeLocale("zh_Hans")).toBe("zh-Hans");
    expect(normalizeLocale("de-AT")).toBe("de");
    expect(normalizeLocale("pt-BR")).toBeNull();
    expect(normalizeLocale("zh-CN")).toBeNull();
    expect(normalizeLocale("")).toBeNull();
    expect(normalizeLocale(null)).toBeNull();
  });
});
