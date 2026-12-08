import i18next from "i18next";
import { initReactI18next } from "react-i18next";

import de from "@/locales/de.json";
import el from "@/locales/el.json";
import en from "@/locales/en.json";
import es from "@/locales/es.json";
import fr from "@/locales/fr.json";
import zhHans from "@/locales/zh-Hans.json";

export const SOURCE_LOCALE = "en";
export const SUPPORTED_LOCALES = ["en", "de", "el", "es", "fr", "zh-Hans"] as const;
export type AppLocale = (typeof SUPPORTED_LOCALES)[number];

const STORAGE_KEY = "ca.locale";
const EXPLICIT_KEY = "ca.localeExplicit";

export function isSupportedLocale(value: string | null | undefined): value is AppLocale {
  return Boolean(value) && SUPPORTED_LOCALES.includes(value as AppLocale);
}

/**
 * Resolve a BCP-47 tag to a shipped locale without truncating a script
 * subtag: `zh-Hans` stays `zh-Hans` (dates and numbers need the script),
 * while `de-AT` still falls back to `de` and `pt-BR` is unsupported.
 */
export function normalizeLocale(value: string | null | undefined): AppLocale | null {
  if (!value) return null;
  const candidate = value.trim().split(",")[0].split(";")[0].trim().replace(/_/g, "-");
  if (!candidate) return null;
  const lowered = candidate.toLowerCase();
  const matches = SUPPORTED_LOCALES.filter((code) => {
    const supported = code.toLowerCase();
    return lowered === supported || lowered.startsWith(`${supported}-`);
  }).sort((a, b) => b.length - a.length);
  return matches[0] ?? null;
}

const H14_LOCALE: AppLocale = "zh-Hans";

function tagParts(tag: string): string[] {
  return tag.trim().replace(/_/g, "-").toLowerCase().split("-").filter(Boolean);
}

/** Progressive BCP-47 chain: `zh-Hans-CN` → `zh-Hans` → `zh`, with a
 * case-insensitive exact lookup against the shipped codes at each step. */
function shippedChain(tag: string): AppLocale | null {
  const parts = tagParts(tag);
  for (let end = parts.length; end > 0; end -= 1) {
    const candidate = parts.slice(0, end).join("-");
    const match = SUPPORTED_LOCALES.find((code) => code.toLowerCase() === candidate);
    if (match) return match;
  }
  return null;
}

/** H14 (plan 73): a `zh` tag with region CN/SG, script Hant, or region
 * TW/HK/MO routes to the shipped Simplified Chinese. Only applies after the
 * exact/chain pass, so a shipped `zh-Hant` would still win. */
function h14Locale(tag: string): AppLocale | null {
  if (!SUPPORTED_LOCALES.includes(H14_LOCALE)) return null;
  const parts = tagParts(tag);
  if (parts[0] !== "zh") return null;
  const script = parts.slice(1).find((part) => /^[a-z]{4}$/.test(part));
  const region = parts.slice(1).find((part) => /^([a-z]{2}|\d{3})$/.test(part));
  if (
    region === "cn" ||
    region === "sg" ||
    script === "hant" ||
    region === "tw" ||
    region === "hk" ||
    region === "mo"
  ) {
    return H14_LOCALE;
  }
  return null;
}

function resolveTag(tag: string): AppLocale | null {
  return shippedChain(tag) ?? h14Locale(tag);
}

/**
 * Resolve the startup locale from an explicit stored choice and browser
 * language tags. A stored choice always wins under the same chain/H14 rules
 * (an unsupported stored value becomes English, never another locale). On a
 * first visit each candidate is walked through its BCP-47 chain, then H14,
 * and the first shipped match in navigator order wins.
 */
export function resolveLocale(
  stored: string | null | undefined,
  languages: readonly string[] | null | undefined,
  language?: string | null
): AppLocale {
  if (stored) {
    return resolveTag(stored) ?? SOURCE_LOCALE;
  }
  for (const tag of [...(languages ?? []), ...(language ? [language] : [])]) {
    const resolved = resolveTag(tag);
    if (resolved) return resolved;
  }
  return SOURCE_LOCALE;
}

function initialLocale(): AppLocale {
  if (typeof window === "undefined") return SOURCE_LOCALE;
  return resolveLocale(
    window.localStorage.getItem(STORAGE_KEY),
    typeof navigator === "undefined" ? undefined : navigator.languages,
    typeof navigator === "undefined" ? undefined : navigator.language
  );
}

export function currentLocale(): AppLocale {
  const active = i18next.language ?? i18next.resolvedLanguage;
  return normalizeLocale(active) ?? SOURCE_LOCALE;
}

export function applyHtmlLang(locale: string): void {
  if (typeof document !== "undefined") {
    document.documentElement.lang = locale;
  }
}

export const initI18n = async () => {
  const locale = initialLocale();
  await i18next.use(initReactI18next).init({
    lng: locale,
    fallbackLng: SOURCE_LOCALE,
    defaultNS: "translation",
    resources: {
      en: { translation: en },
      de: { translation: de },
      el: { translation: el },
      es: { translation: es },
      fr: { translation: fr },
      "zh-Hans": { translation: zhHans },
    },
    interpolation: {
      escapeValue: false,
    },
  });
  applyHtmlLang(locale);
};

export function markLocaleExplicit(): void {
  if (typeof window !== "undefined") window.localStorage.setItem(EXPLICIT_KEY, "1");
}

export function hasExplicitLocale(): boolean {
  return typeof window !== "undefined" && window.localStorage.getItem(EXPLICIT_KEY) === "1";
}

export async function setAppLocale(locale: AppLocale, explicit = false): Promise<void> {
  window.localStorage.setItem(STORAGE_KEY, locale);
  if (explicit) markLocaleExplicit();
  applyHtmlLang(locale);
  await i18next.changeLanguage(locale);
}
