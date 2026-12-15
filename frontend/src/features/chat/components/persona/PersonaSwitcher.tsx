import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import type { LucideIcon } from "lucide-react";
import {
  PersonaPickerScreen,
  PersonaSwitcher,
  PersonaTrigger,
  type PersonaAccent,
  type PersonaItem,
  type PersonaScope,
  type PersonaSwitcherLabels,
} from "@neuronection/assistant-ui/persona-switcher";

import {
  type Persona,
  type PersonaBootstrap,
} from "@/api/personas";
import {
  personaToSwitcherItem,
} from "@/components/settings/personas/personaAdapter";
import { useCareerChatContext } from "@/features/chat/components/chat/useCareerChat";

export const PERSONA_INLINE_REGION_ID = "career-persona-picker-region";
const DELETED_PERSONA_ID = "__deleted_persona__";

function personaScope(persona: Persona): PersonaScope {
  if (persona.is_mine) return "user";
  if (persona.scope === "builtin") return "builtin";
  if (
    persona.key === "career-general" ||
    persona.key === "career-interview-coach" ||
    persona.key === "career-cv-editor"
  ) {
    return "builtin";
  }
  return "organization";
}

/** Map one API persona to the library's presentational row. */
export function toPersonaItem(
  persona: Persona,
  defaultLocked = false,
): PersonaItem {
  const item = personaToSwitcherItem(persona, defaultLocked);
  return {
    ...item,
    scope: personaScope(persona),
    icon: item.icon as LucideIcon | undefined,
    accent: item.accent as PersonaAccent | undefined,
  };
}

function syntheticPinnedPersona(
  bootstrap: PersonaBootstrap | null,
  t: (key: string) => string,
): PersonaItem | null {
  const pinned = bootstrap?.pinned;
  if (pinned === null || typeof pinned !== "object") return null;
  return {
    id: pinned.persona_id,
    name: pinned.name ?? t("chat.persona.unavailableName"),
    scope: "organization",
    accent: "neutral",
    rowLocked: true,
    copyable: false,
    archived: pinned.state === "archived",
    unavailable: pinned.state === "deleted",
  };
}

export interface PersonaView {
  items: PersonaItem[];
  active: PersonaItem | null;
  pending: PersonaItem | null;
}

/** Resolve the rows plus the active/pending items, including the pinned
 *  row that an archive/tombstone keeps out of the visible list. */
export function personaView(
  bootstrap: PersonaBootstrap | null,
  activeId: string | null,
  pendingId: string | null,
  t: (key: string) => string,
): PersonaView {
  const defaultLocked = Boolean(bootstrap?.default?.locked);
  const items = (bootstrap?.personas ?? []).map((persona) =>
    toPersonaItem(persona, defaultLocked),
  );
  let active =
    (activeId !== null ? items.find((item) => item.id === activeId) : null) ??
    null;
  if (active === null && bootstrap?.pinned === "deleted") {
    active = {
      id: DELETED_PERSONA_ID,
      name: t("chat.persona.unavailableName"),
      scope: "organization",
      accent: "neutral",
      rowLocked: true,
      copyable: false,
      unavailable: true,
    };
  }
  if (active === null) {
    active = syntheticPinnedPersona(bootstrap, t);
  }
  const pending =
    pendingId !== null
      ? (items.find((item) => item.id === pendingId) ??
        (bootstrap?.pinned !== null &&
        typeof bootstrap?.pinned === "object" &&
        bootstrap.pinned.persona_id === pendingId
          ? syntheticPinnedPersona(bootstrap, t)
          : null))
      : null;
  return { items, active, pending };
}

export function personaLabels(
  t: (key: string, options?: Record<string, unknown>) => string,
): Partial<PersonaSwitcherLabels> {
  return {
    trigger: (name) => t("chat.persona.trigger", { name }),
    triggerEmpty: t("chat.persona.triggerEmpty"),
    pendingTrigger: (name) => t("chat.persona.pendingTrigger", { name }),
    pendingNote: (name) => t("chat.persona.pendingNote", { name }),
    panelTitle: t("chat.persona.panelTitle"),
    panelDescription: t("chat.persona.panelDescription"),
    searchLabel: t("chat.persona.searchLabel"),
    searchButton: t("chat.persona.searchLabel"),
    infoButton: t("footer.about"),
    searchPlaceholder: t("chat.persona.searchPlaceholder"),
    empty: t("chat.persona.empty"),
    emptyQuery: (query) => t("chat.persona.emptyQuery", { query }),
    clearSearch: t("chat.persona.clearSearch"),
    loading: t("chat.persona.loading"),
    retry: t("chat.persona.retry"),
    currentBadge: t("chat.persona.currentBadge"),
    defaultBadge: t("chat.persona.defaultBadge"),
    pendingBadge: t("chat.persona.pendingBadge"),
    archivedBadge: t("chat.persona.archivedBadge"),
    unavailableBadge: t("chat.persona.unavailableBadge"),
    managedByOrg: t("chat.persona.managedByOrg"),
    rowLocked: t("chat.persona.rowLocked"),
    makeDefault: (name) => t("chat.persona.makeDefault", { name }),
    duplicate: (name) => t("chat.persona.duplicate", { name }),
    manage: t("chat.persona.manage"),
    create: t("chat.persona.create"),
    back: t("chat.persona.back"),
    replyLanguage: (language) => t("chat.persona.replyLanguage", { language }),
    scopeLabel: (scope) => t(`chat.persona.scope.${scope}`),
    rowLabel: (name, scope) => t("chat.persona.rowLabel", { name, scope }),
    searchToNarrow: t("chat.persona.searchToNarrow"),
    filterByTags: t("chat.persona.filterByTags"),
    clearFilters: t("chat.persona.clearFilters"),
    noMatchForTags: (tags) =>
      t("chat.persona.noMatchForTags", { tags: tags.join(", ") }),
    tagChipLabel: (tag) => tag.label,
    removeTag: (tag) => t("chat.persona.removeTag", { label: tag.label }),
    tagsCount: (count) => t("chat.persona.tagsCount", { count }),
    showAllTags: (count) => t("chat.persona.showAllTags", { count }),
    showFewerTags: t("chat.persona.showFewerTags"),
  };
}

export function usePersonaView(): PersonaView {
  const chat = useCareerChatContext();
  const { t } = useTranslation();
  return personaView(
    chat.personaBootstrap,
    chat.personaActiveId,
    chat.personaPendingId,
    t,
  );
}

function focusComposer() {
  window.setTimeout(() => {
    document
      .querySelector<HTMLTextAreaElement>("[data-as='chat-composer'] textarea")
      ?.focus();
  }, 0);
}

function personaFromItem(item: PersonaItem): Persona {
  // The switch/set-default/duplicate endpoints only need the id, but keep a
  // typed object so callers stay on the API type rather than the
  // presentational row.
  return {
    id: item.id,
    key: "",
    scope: item.scope === "user" ? "user" : "system",
    name: item.name,
    description: item.description ?? "",
    icon: "",
    accent: item.accent ?? "neutral",
    status: item.archived ? "archived" : "published",
    copyable: item.copyable ?? true,
    is_default: item.isDefault ?? false,
    is_mine: item.scope === "user",
    default_locked: Boolean(item.defaultLocked),
    has_draft: false,
    created_at: "",
    updated_at: "",
  };
}

const apiPersona = personaFromItem;

function usePersonaActions(close: () => void) {
  // Duplicate is intentionally not offered in the picker (library 0.99.1
  // removes the row copy icon); it lives on the Manage personas cards and
  // editor. onManage remains the picker entry point to that page.
  const navigate = useNavigate();
  const chat = useCareerChatContext();
  const [actionError, setActionError] = useState<string | null>(null);

  const select = (persona: PersonaItem) => {
    close();
    void chat.switchPersona(apiPersona(persona));
  };
  const manage = () => {
    close();
    navigate("/settings/personas");
  };
  const setDefault = (persona: PersonaItem) => {
    void chat.setDefaultPersona(apiPersona(persona));
  };
  const retry = () => {
    if (actionError) setActionError(null);
    else chat.retryPersonas();
  };
  return {
    chat,
    actionError,
    select,
    manage,
    setDefault,
    retry,
  };
}

function PersonaPickerControls({
  variant,
}: {
  variant: "page" | "sidebar";
}) {
  const { t } = useTranslation();
  const chat = useCareerChatContext();
  const view = usePersonaView();
  const labels = personaLabels(t);
  const actions = usePersonaActions(() => chat.closePersonaPicker());
  return (
    <PersonaSwitcher
      personas={view.items}
      currentId={view.active?.id ?? null}
      pendingId={view.pending?.id ?? null}
      onSelect={actions.select}
      onSetDefault={
        chat.personaBootstrap?.default?.locked ? undefined : actions.setDefault
      }
      onManage={actions.manage}
      onRetry={chat.personaError || actions.actionError ? actions.retry : undefined}
      loading={chat.personaLoading}
      error={actions.actionError ?? chat.personaError}
      size={variant === "page" ? "md" : "sm"}
      disabled={!chat.personaOnline}
      disabledReason={chat.personaOnline ? undefined : t("chat.persona.offline")}
      labels={labels}
    />
  );
}

function PersonaBubbleTrigger() {
  const { t } = useTranslation();
  const chat = useCareerChatContext();
  const view = usePersonaView();
  const labels = personaLabels(t);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const open = chat.personaPickerOpen;
  return (
    <PersonaTrigger
      ref={triggerRef}
      persona={view.active}
      pendingPersona={view.pending}
      size="sm"
      labels={labels}
      aria-expanded={open}
      aria-controls={open ? PERSONA_INLINE_REGION_ID : undefined}
      disabled={!chat.personaOnline}
      title={chat.personaOnline ? undefined : t("chat.persona.offline")}
      onClick={() => {
        if (open) {
          chat.closePersonaPicker();
        } else {
          chat.openPersonaPicker();
        }
      }}
      data-testid="persona-trigger"
    />
  );
}

export function PersonaSwitcherControl({
  variant,
}: {
  variant: "page" | "sidebar" | "bubble";
}) {
  if (variant === "bubble") {
    return <PersonaBubbleTrigger />;
  }
  return <PersonaPickerControls variant={variant} />;
}

/** Bubble only: the inline picker lives in the transcript area so the live
 *  transcript is never unmounted (plan 87a §10.2). */
export function PersonaInlinePicker() {
  const { t } = useTranslation();
  const chat = useCareerChatContext();
  const view = usePersonaView();
  const labels = personaLabels(t);
  const close = () => {
    chat.closePersonaPicker();
    focusComposer();
  };
  const actions = usePersonaActions(close);
  if (!chat.personaPickerOpen) return null;
  return (
    <div
      id={PERSONA_INLINE_REGION_ID}
      className="w-[min(22.5rem,calc(100vw-2rem))] max-w-full shrink-0"
    >
      <PersonaPickerScreen
        personas={view.items}
        currentId={view.active?.id ?? null}
        pendingId={view.pending?.id ?? null}
        onSelect={actions.select}
        onSetDefault={
          chat.personaBootstrap?.default?.locked ? undefined : actions.setDefault
        }
        onManage={actions.manage}
        onRetry={chat.personaError || actions.actionError ? actions.retry : undefined}
        onClose={close}
        loading={chat.personaLoading}
        error={actions.actionError ?? chat.personaError}
        labels={labels}
        autoFocusSearch
      />
    </div>
  );
}
