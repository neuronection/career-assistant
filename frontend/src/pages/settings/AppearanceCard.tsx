import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Languages } from "lucide-react";

import { Combobox, localeOptions } from "@neuronection/assistant-ui";
import { SettingsSectionCard } from "@/components/settings/SettingsSectionCard";
import { SUPPORTED_LOCALES } from "@/lib/i18n";
import { useLocaleStore } from "@/stores/localeStore";

const LANGUAGE_OPTIONS = localeOptions([...SUPPORTED_LOCALES]);

/**
 * Interface language card shared by Settings → General. The user choice
 * and the admin instance default both go through `localeStore`, the same
 * owner as the account-menu quick switch (ADR-0080 D3). Career has no
 * theme surface, so this card deliberately renders language only — no
 * fake appearance control.
 */
export function AppearanceCard({ isAdmin }: { isAdmin: boolean }) {
  const { t } = useTranslation();
  const locale = useLocaleStore((state) => state.locale);
  const instanceLocale = useLocaleStore((state) => state.instanceLocale);
  const busy = useLocaleStore((state) => state.busy);
  const errorKey = useLocaleStore((state) => state.error);
  const setLocale = useLocaleStore((state) => state.setLocale);
  const setInstanceLocale = useLocaleStore((state) => state.setInstanceLocale);
  const [saved, setSaved] = useState(false);

  const error = errorKey ? t(errorKey) : null;

  const chooseLocale = async (next: string) => {
    setSaved(false);
    await setLocale(next);
    setSaved(useLocaleStore.getState().error === null);
  };

  const chooseInstanceLocale = async (next: string) => {
    setSaved(false);
    await setInstanceLocale(next);
    setSaved(useLocaleStore.getState().error === null);
  };

  return (
    <SettingsSectionCard
      name="appearance"
      title={t("account.appearanceTitle")}
      description={t("account.appearanceDescription")}
      icon={Languages}
      saveState={busy ? "saving" : error ? "error" : saved ? "saved" : "idle"}
      saveError={error ?? undefined}
    >
      <div className="max-w-xs" data-testid="general-appearance">
        <Combobox
          id="account-language"
          label={t("account.languageLabel")}
          hideLabel
          options={LANGUAGE_OPTIONS}
          value={locale}
          onChange={(next) => void chooseLocale(next)}
          searchLabel={t("account.languageLabel")}
          searchPlaceholder={t("common.searchPlaceholder")}
          emptyLabel={t("common.noFilterMatches")}
          disabled={busy}
        />
      </div>
      {isAdmin ? (
        <div className="mt-3 space-y-1.5 border-t border-[var(--as-border)] pt-3">
          <p className="text-xs font-semibold text-[var(--as-fg)]">
            {t("account.instanceLocaleTitle")}
          </p>
          <p className="text-xs text-[var(--as-muted-fg)]">
            {t("account.instanceLocaleDescription")}
          </p>
          <div className="max-w-xs">
            <Combobox
              id="instance-language"
              label={t("account.languageLabel")}
              hideLabel
              options={LANGUAGE_OPTIONS}
              value={instanceLocale}
              onChange={(next) => void chooseInstanceLocale(next)}
              searchLabel={t("account.languageLabel")}
              searchPlaceholder={t("common.searchPlaceholder")}
              emptyLabel={t("common.noFilterMatches")}
              disabled={busy}
            />
          </div>
        </div>
      ) : null}
    </SettingsSectionCard>
  );
}
