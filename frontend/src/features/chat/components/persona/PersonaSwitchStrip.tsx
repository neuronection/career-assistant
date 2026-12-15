import { useTranslation } from "react-i18next";
import {
  PersonaSwitchStrip as LibraryPersonaSwitchStrip,
  type PersonaSwitchStripLabels,
} from "@neuronection/assistant-ui/persona-switch-strip";

import { useCareerChatContext } from "@/features/chat/components/chat/useCareerChat";
import { usePersonaView } from "@/features/chat/components/persona/PersonaSwitcher";

/**
 * Composer strip for a blocked persona change (plan 87a §10.3, owner UX
 * feedback 2026-12-15). Pending state already shows on the trigger identity
 * and picker row with a Pending badge, so there is no pending success strip;
 * only genuinely actionable blocking/error notices render here.
 */
export function PersonaSwitchStrip() {
  const { t } = useTranslation();
  const chat = useCareerChatContext();
  const view = usePersonaView();

  if (chat.personaBlockedReason === null) return null;

  const reason = chat.personaBlockedReason;
  const labels: Partial<PersonaSwitchStripLabels> = {
    pending: () => reason,
    blocked: () => reason,
    error: () => reason,
    undoAction: t("chat.persona.undo"),
    stopAndSwitchAction: t("chat.persona.stopAndSwitch"),
    retryAction: t("chat.persona.retry"),
    dismissAction: t("chat.persona.dismiss"),
  };
  return (
    <LibraryPersonaSwitchStrip
      state="blocked"
      pendingName={view.pending?.name ?? view.active?.name ?? ""}
      labels={labels}
      onDismiss={chat.dismissPersonaNotice}
      data-testid="persona-switch-alert"
      className="text-xs"
    />
  );
}
