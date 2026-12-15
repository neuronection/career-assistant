import { useRef, type KeyboardEvent, type RefObject } from "react";
import { useTranslation } from "react-i18next";
import {
  Bot,
  BriefcaseBusiness,
  FileText,
  Mic,
  Sparkles,
  UserRound,
  type LucideIcon,
} from "lucide-react";
import {
  PersonaPickerScreen,
  PersonaTrigger,
  type PersonaAccent,
  type PersonaItem,
  type PersonaScope,
  type PersonaSwitcherLabels,
} from "@neuronection/assistant-ui/persona-switcher";

import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui";
import type { Persona, PersonaBootstrap } from "@/api/personas";
import { useCareerChatContext } from "@/features/chat/components/chat/useCareerChat";

export const PERSONA_INLINE_REGION_ID = "career-persona-picker-region";
const DELETED_PERSONA_ID = "__deleted_persona__";
const BACKEND_BUILTIN_KEYS = new Set([
  "career-general",
  "career-interview-coach",
  "career-cv-editor",
]);

const PERSONA_ICONS: Record<string, LucideIcon> = {
  sparkles: Sparkles,
  bot: Bot,
  mic: Mic,
  "file-text": FileText,
  "briefcase-business": BriefcaseBusiness,
  user: UserRound,
};

function personaIcon(name: string): LucideIcon | undefined {
  return PERSONA_ICONS[name] ?? undefined;
}

function personaAccent(value: string): PersonaAccent {
  return value === "primary" ||
    value === "ai" ||
    value === "success" ||
    value === "warning" ||
    value === "neutral"
    ? value
    : "neutral";
}

function personaScope(persona: Persona): PersonaScope {
  if (persona.is_mine) return "user";
  if (BACKEND_BUILTIN_KEYS.has(persona.key)) return "builtin";
  if (persona.scope === "system") return "organization";
  return persona.scope === "builtin" ? "builtin" : "organization";
}

function replyLanguageFor(persona: Persona): string | undefined {
  // `PersonaOut` does not carry the reply language yet; the settings/detail
  // surface does. Read the optional field so the picker's language search
  // starts working the moment the list endpoint grows it.
  const value = (persona as Persona & { response_language?: string | null })
    .response_language;
  return typeof value === "string" && value !== "" && value !== "auto"
    ? value
    : undefined;
}

/** Map one API persona to the library's presentational row. */
export function toPersonaItem(
  persona: Persona,
  defaultLocked = false,
): PersonaItem {
  return {
    id: persona.id,
    name: persona.name,
    description: persona.description || undefined,
    scope: personaScope(persona),
    icon: personaIcon(persona.icon),
    accent: personaAccent(persona.accent),
    isDefault: persona.is_default,
    defaultLocked: Boolean(persona.is_default && defaultLocked),
    rowLocked: !persona.is_mine,
    copyable: persona.copyable,
    archived: persona.status === "archived",
    unavailable: false,
    replyLanguage: replyLanguageFor(persona),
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
    pendingNote: (name) => t("chat.persona.pendingNote", { name }),
    panelTitle: t("chat.persona.panelTitle"),
    panelDescription: t("chat.persona.panelDescription"),
    searchLabel: t("chat.persona.searchLabel"),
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
    back: t("chat.persona.back"),
    replyLanguage: (language) => t("chat.persona.replyLanguage", { language }),
    scopeLabel: (scope) => t(`chat.persona.scope.${scope}`),
    rowLabel: (name, scope) => t("chat.persona.rowLabel", { name, scope }),
    searchToNarrow: t("chat.persona.searchToNarrow"),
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

function trapTab(event: KeyboardEvent<HTMLDivElement>) {
  if (event.key !== "Tab") return;
  const root = event.currentTarget;
  const focusable = Array.from(
    root.querySelectorAll<HTMLElement>(
      'button:not([disabled]), input:not([disabled]), textarea:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])',
    ),
  );
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  if (!first || !last) return;
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

function focusComposer() {
  window.setTimeout(() => {
    document
      .querySelector<HTMLTextAreaElement>("[data-as='chat-composer'] textarea")
      ?.focus();
  }, 0);
}

function PersonaPickerControls({
  variant,
  triggerRef,
}: {
  variant: "page" | "sidebar";
  triggerRef: RefObject<HTMLButtonElement>;
}) {
  const { t } = useTranslation();
  const chat = useCareerChatContext();
  const view = usePersonaView();
  const labels = personaLabels(t);
  const open = chat.personaPickerOpen;
  const setOpen = (next: boolean) => {
    if (!chat.personaOnline) return;
    if (next) {
      chat.openPersonaPicker();
    } else {
      chat.closePersonaPicker();
      triggerRef.current?.focus();
    }
  };
  const closeWithFocus = () => {
    chat.closePersonaPicker();
    triggerRef.current?.focus();
  };
  const select = (persona: PersonaItem) => {
    chat.closePersonaPicker();
    void chat.switchPersona(apiPersona(persona));
    triggerRef.current?.focus();
  };
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <PersonaTrigger
          ref={triggerRef}
          persona={view.active}
          pendingPersona={view.pending}
          size={variant === "page" ? "md" : "sm"}
          labels={labels}
          aria-haspopup="dialog"
          aria-expanded={open}
          disabled={!chat.personaOnline}
          title={
            chat.personaOnline ? undefined : t("chat.persona.offline")
          }
          data-testid="persona-trigger"
        />
      </PopoverTrigger>
      {open ? (
        <PopoverContent
          role="dialog"
          aria-modal="true"
          aria-label={t("chat.persona.panelTitle")}
          align="start"
          collisionPadding={8}
          onOpenAutoFocus={(event) => event.preventDefault()}
          onKeyDown={trapTab}
          className="flex max-h-[min(70vh,520px)] w-[min(22.5rem,calc(100vw-2rem))] flex-col overflow-hidden p-0"
        >
          <PersonaPickerScreen
            personas={view.items}
            currentId={view.active?.id ?? null}
            pendingId={view.pending?.id ?? null}
            onSelect={select}
            onSetDefault={
              chat.personaBootstrap?.default?.locked
                ? undefined
                : (persona) => void chat.setDefaultPersona(apiPersona(persona))
            }
            onRetry={chat.personaError ? chat.retryPersonas : undefined}
            onClose={closeWithFocus}
            loading={chat.personaLoading}
            error={chat.personaError}
            labels={labels}
            autoFocusSearch
            className="min-h-0 border-0 shadow-none"
          />
        </PopoverContent>
      ) : null}
    </Popover>
  );
}

function personaFromItem(item: PersonaItem): Persona {
  // The switch/set-default endpoints only need the id, but keep a typed
  // object so callers stay on the API type rather than the presentational.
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
    default_locked: false,
    has_draft: false,
    created_at: "",
    updated_at: "",
  };
}

// Local alias keeps the adapter's select handlers readable.
const apiPersona = personaFromItem;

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
  const triggerRef = useRef<HTMLButtonElement>(null);
  if (variant === "bubble") {
    return <PersonaBubbleTrigger />;
  }
  return <PersonaPickerControls variant={variant} triggerRef={triggerRef} />;
}

/** Bubble only: the inline picker lives in the transcript area so the live
 *  transcript is never unmounted (plan 87a §10.2). */
export function PersonaInlinePicker() {
  const { t } = useTranslation();
  const chat = useCareerChatContext();
  const view = usePersonaView();
  const labels = personaLabels(t);
  if (!chat.personaPickerOpen) return null;
  const close = () => {
    chat.closePersonaPicker();
    focusComposer();
  };
  const select = (persona: PersonaItem) => {
    chat.closePersonaPicker();
    void chat.switchPersona(apiPersona(persona));
    focusComposer();
  };
  return (
    <div
      id={PERSONA_INLINE_REGION_ID}
      className="w-[min(22.5rem,calc(100vw-2rem))] max-w-full shrink-0"
    >
      <PersonaPickerScreen
        personas={view.items}
        currentId={view.active?.id ?? null}
        pendingId={view.pending?.id ?? null}
        onSelect={select}
        onSetDefault={
          chat.personaBootstrap?.default?.locked
            ? undefined
            : (persona) => void chat.setDefaultPersona(apiPersona(persona))
        }
        onRetry={chat.personaError ? chat.retryPersonas : undefined}
        onClose={close}
        loading={chat.personaLoading}
        error={chat.personaError}
        labels={labels}
        autoFocusSearch
        className="max-h-[min(60vh,440px)]"
      />
    </div>
  );
}
