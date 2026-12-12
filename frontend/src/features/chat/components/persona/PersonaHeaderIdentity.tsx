import { useTranslation } from "react-i18next";

import { useCareerChatContext } from "@/features/chat/components/chat/useCareerChat";
import {
  PersonaSwitcherControl,
  usePersonaView,
} from "@/features/chat/components/persona/PersonaSwitcher";

/**
 * The chat header identity slot: the product name stays the permanent,
 * first child; the persona trigger is the app-side node beside it. The
 * `ChatPanel.title` API is unchanged (plan 87a §10.2).
 */
export function PersonaHeaderIdentity({
  variant,
}: {
  variant: "page" | "sidebar" | "bubble";
}) {
  const { t } = useTranslation();
  const chat = useCareerChatContext();
  const view = usePersonaView();
  const personaVisible =
    chat.personaBootstrap?.enabled === true ||
    chat.personaLoading ||
    chat.personaError !== null;
  return (
    <span className="flex min-w-0 max-w-full items-center gap-2">
      <span className="min-w-0 truncate">{t("app.name")}</span>
      {personaVisible ? (
        <span className="min-w-0 shrink-0">
          <PersonaSwitcherControl variant={variant} />
        </span>
      ) : null}
      {chat.personaPendingId !== null && view.pending ? (
        <span role="status" aria-live="polite" className="sr-only">
          {chat.personaAnnouncement ??
            t("chat.persona.announceSwitch", { name: view.pending.name })}
        </span>
      ) : (
        <span role="status" aria-live="polite" className="sr-only">
          {chat.personaAnnouncement ?? ""}
        </span>
      )}
    </span>
  );
}
