import { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { KeyRound } from "lucide-react";

import { ConnectedClientsSection } from "@/components/settings/ConnectedClientsSection";
import { McpServerAdminSection } from "@/components/settings/McpServerAdminSection";
import { SettingsPage } from "@/components/settings/SettingsPage";
import { useAuthStore } from "@/stores/authStore";

/**
 * Career Settings → Tools → Connected clients (plan 258 T3.3c):
 * the single `tools.mcp-server` page. Users manage their own bindings; an
 * admin also sees the system policy/audit surface and the deprecated
 * legacy-token migration panel (the external `/ai/mcp/servers*` bridge stays
 * its own panel in the tools connectors section).
 */
export function ConnectedClientsPage() {
  const { t } = useTranslation();
  const isAdmin = useAuthStore((state) => Boolean(state.user?.is_admin));

  const sections = useMemo(
    () => [
      { id: "connected-clients", label: t("toolsSettings.connectedClients.title") },
      ...(isAdmin
        ? [
            { id: "mcp-server-admin", label: t("toolsSettings.mcpAdmin.title") },
            { id: "mcp-legacy", label: t("toolsSettings.mcpLegacy.title") },
          ]
        : []),
    ],
    [isAdmin, t],
  );

  return (
    <SettingsPage
      icon={KeyRound}
      title={t("settingsNav.connectedClients.label")}
      description={t("settingsNav.connectedClients.description")}
      sections={sections}
    >
      <div className="space-y-4" data-testid="connected-clients-page">
        <h2 className="sr-only">{t("toolsSettings.connectedClients.title")}</h2>
        <ConnectedClientsSection />
        {isAdmin ? <McpServerAdminSection /> : null}
      </div>
    </SettingsPage>
  );
}

export default ConnectedClientsPage;
