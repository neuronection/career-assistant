import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { X } from "lucide-react";

import { useCareerChatContext } from "@/features/chat/components/chat/useCareerChat";
import { usePersonaView } from "@/features/chat/components/persona/PersonaSwitcher";

/**
 * Composer strip for a mid-thread persona change (plan 87a §10.3). The
 * trigger stays on the active persona; this strip owns the "applies from
 * your next message" promise, Undo and the explicit stream cut.
 */
export function PersonaSwitchStrip() {
  const { t } = useTranslation();
  const chat = useCareerChatContext();
  const view = usePersonaView();
  const pending = view.pending;
  const [dismissedId, setDismissedId] = useState<string | null>(null);
  useEffect(() => {
    setDismissedId(null);
  }, [pending?.id]);

  if (chat.personaBlockedReason !== null) {
    return (
      <div
        role="alert"
        data-testid="persona-switch-alert"
        className="flex w-full items-start gap-2 rounded-[var(--as-radius-sm)] border border-[var(--as-warning)]/40 bg-[color-mix(in_srgb,var(--as-warning)_12%,transparent)] px-2.5 py-1.5 text-xs text-[var(--as-fg)]"
      >
        <span className="min-w-0 flex-1">{chat.personaBlockedReason}</span>
        <button
          type="button"
          aria-label={t("chat.persona.dismiss")}
          title={t("chat.persona.dismiss")}
          className="shrink-0 rounded-[var(--as-radius-sm)] p-0.5 text-[var(--as-muted-fg)] hover:bg-[var(--as-secondary)]"
          onClick={chat.dismissPersonaNotice}
        >
          <X className="size-3.5" aria-hidden />
        </button>
      </div>
    );
  }

  if (pending === null) return null;
  if (dismissedId === pending.id) return null;

  const queued = chat.sending && !chat.personaPendingApplied;
  return (
    <div
      data-testid="persona-switch-strip"
      className="flex w-full flex-wrap items-center gap-2 rounded-[var(--as-radius-sm)] border border-[var(--as-ai)]/35 bg-[color-mix(in_srgb,var(--as-ai)_9%,transparent)] px-2.5 py-1.5 text-xs text-[var(--as-fg)]"
    >
      <span className="min-w-0 flex-1">
        {queued
          ? t("chat.persona.stripQueued", { name: pending.name })
          : t("chat.persona.stripNext", { name: pending.name })}
      </span>
      <span className="flex shrink-0 items-center gap-1.5">
        {queued ? (
          <button
            type="button"
            className="rounded-[var(--as-radius-sm)] px-1.5 py-0.5 font-medium text-[var(--as-ai)] hover:bg-[var(--as-secondary)]"
            onClick={() => void chat.stopAndSwitchPersona()}
          >
            {t("chat.persona.stopAndSwitch")}
          </button>
        ) : null}
        <button
          type="button"
          className="rounded-[var(--as-radius-sm)] px-1.5 py-0.5 font-medium text-[var(--as-ai)] hover:bg-[var(--as-secondary)]"
          onClick={() => void chat.undoPersonaSwitch()}
        >
          {t("chat.persona.undo")}
        </button>
        <button
          type="button"
          aria-label={t("chat.persona.dismiss")}
          title={t("chat.persona.dismiss")}
          className="shrink-0 rounded-[var(--as-radius-sm)] p-0.5 text-[var(--as-muted-fg)] hover:bg-[var(--as-secondary)]"
          onClick={() => setDismissedId(pending.id)}
        >
          <X className="size-3.5" aria-hidden />
        </button>
      </span>
    </div>
  );
}
