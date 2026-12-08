import { create } from "zustand";

import {
  fetchInstanceLocale,
  fetchLocale,
  setInstanceLocale,
  setMyLocale,
} from "@/api/i18n";
import {
  currentLocale,
  hasExplicitLocale,
  isSupportedLocale,
  setAppLocale,
  type AppLocale,
} from "@/lib/i18n";

/** i18n key for a failed locale write; surfaces translate it. */
const LOCALE_ERROR_KEY = "account.localeError";

interface LocaleState {
  /** The caller's effective UI locale. */
  locale: AppLocale;
  /** The instance-wide default locale (admin surface). */
  instanceLocale: AppLocale;
  /** A locale write is in flight. */
  busy: boolean;
  /** Translation key for the last failed write, if any. */
  error: string | null;
  /** Fetch the caller's locale and apply it to i18next/html lang. */
  load: () => Promise<void>;
  /** Persist the caller's locale, then apply it; failure keeps the old one. */
  setLocale: (next: string) => Promise<void>;
  /** Fetch the instance default locale (admins only). */
  loadInstance: () => Promise<void>;
  /** Persist the instance default locale (admins only). */
  setInstanceLocale: (next: string) => Promise<void>;
}

/**
 * One owner for interface language (ADR-0080 D3): the account menu quick
 * switch and Settings → General both read and write this store, so a
 * change updates i18next, `html lang` and persistence immediately and
 * never leaves two surfaces disagreeing.
 */
export const useLocaleStore = create<LocaleState>((set, get) => ({
  locale: currentLocale(),
  instanceLocale: "en",
  busy: false,
  error: null,

  load: async () => {
    try {
      const state = await fetchLocale();
      if (isSupportedLocale(state.locale) && !hasExplicitLocale()) {
        await setAppLocale(state.locale);
        set({ locale: state.locale });
      }
    } catch {
      // Keep the current locale; the server is the authority but a failed
      // read must not blank a working interface.
    }
  },

  setLocale: async (next) => {
    const previous = get().locale;
    set({ busy: true, error: null });
    try {
      const state = await setMyLocale(next);
      const applied = isSupportedLocale(state.locale)
        ? state.locale
        : isSupportedLocale(next)
          ? next
          : previous;
      await setAppLocale(applied, true);
      set({ locale: applied, busy: false, error: null });
    } catch {
      // Keep the previous locale so a failed write never flips the UI.
      set({ busy: false, error: LOCALE_ERROR_KEY });
    }
  },

  loadInstance: async () => {
    try {
      const state = await fetchInstanceLocale();
      if (isSupportedLocale(state.locale)) {
        set({ instanceLocale: state.locale });
      }
    } catch {
      // Keep the last known default.
    }
  },

  setInstanceLocale: async (next) => {
    const previous = get().instanceLocale;
    set({ busy: true, error: null });
    try {
      const state = await setInstanceLocale(next);
      const applied = isSupportedLocale(state.locale)
        ? state.locale
        : isSupportedLocale(next)
          ? next
          : previous;
      set({ instanceLocale: applied, busy: false, error: null });
    } catch {
      set({ busy: false, error: LOCALE_ERROR_KEY });
    }
  },
}));
