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

export const LOCALE_LABELS: Record<AppLocale, string> = {
  en: "English",
  de: "Deutsch",
  el: "Ελληνικά",
  es: "Español",
  fr: "Français",
  "zh-Hans": "简体中文",
};

const STORAGE_KEY = "ca.locale";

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

function storedLocale(): AppLocale {
  if (typeof window === "undefined") return SOURCE_LOCALE;
  const stored = window.localStorage.getItem(STORAGE_KEY);
  return isSupportedLocale(stored) ? stored : SOURCE_LOCALE;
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
  const locale = storedLocale();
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

export async function setAppLocale(locale: AppLocale): Promise<void> {
  window.localStorage.setItem(STORAGE_KEY, locale);
  applyHtmlLang(locale);
  await i18next.changeLanguage(locale);
}
