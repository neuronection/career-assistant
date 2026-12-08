import { useEffect } from "react";
import { useTranslation } from "react-i18next";
import { Settings2 } from "lucide-react";

import { SettingsPage } from "@/components/settings/SettingsPage";
import { AppearanceCard } from "@/pages/settings/AppearanceCard";
import { useAuthStore } from "@/stores/authStore";
import { useLocaleStore } from "@/stores/localeStore";

/**
 * Settings → General (plan 82 H1/H2, ADR-0080 D1): the canonical home for
 * app preferences the product actually has. Career owns interface
 * language (device/user + instance default); it has no theme surface, so
 * no theme control is invented.
 */
export function General() {
  const { t } = useTranslation();
  const isAdmin = useAuthStore((s) => s.user?.is_admin ?? false);
  const loadInstance = useLocaleStore((s) => s.loadInstance);

  useEffect(() => {
    if (isAdmin) void loadInstance();
  }, [loadInstance, isAdmin]);

  return (
    <SettingsPage
      icon={Settings2}
      title={t("settingsNav.general.label")}
      description={t("settingsNav.general.description")}
    >
      <div className="space-y-4" data-testid="general-page">
        <AppearanceCard isAdmin={isAdmin} />
      </div>
    </SettingsPage>
  );
}
