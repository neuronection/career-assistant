import type { PersonaAccent, PersonaScope, PersonaTag as LibraryTag } from "@neuronection/assistant-ui/persona-switcher";
import type { PersonaCardItem, PersonaCardStatusTone } from "@neuronection/assistant-ui/persona-list";

import type { Persona, PersonaDetail, PersonaCreate, PersonaTag } from "@/api/personas";
import {
  personaAccent,
  personaIcon,
  personaScopeKind,
  personaStatus,
} from "@/components/settings/personas/personaMeta";

/**
 * Adapter between the persona API contract (snake_case: `avatar.data_url`,
 * `tags[].image_url`) and the shared library's presentational fields
 * (camelCase: `avatarUrl`, `imageUrl`).
 *
 * The backend uses Pydantic `extra="forbid"`, so a camelCase key leaking
 * into a create/update payload is a 422. Every conversion passes through
 * this module and is pinned by a real-payload fixture test.
 */
export type ApiPersonaTag = PersonaTag | { label: string; icon?: string | null; image_url?: string | null };

export function apiTagsToLibrary(tags: readonly ApiPersonaTag[] | null | undefined): LibraryTag[] {
  return (tags ?? []).map((tag) => ({
    label: tag.label,
    ...(tag.icon ? { icon: tag.icon } : {}),
    ...(tag.image_url ? { imageUrl: tag.image_url } : {}),
  }));
}

export function libraryTagsToApi(tags: readonly LibraryTag[] | null | undefined): PersonaTag[] {
  return (tags ?? []).map((tag) => {
    const next: PersonaTag = { label: tag.label.trim() };
    if (tag.icon?.trim()) next.icon = tag.icon.trim();
    if (tag.imageUrl) next.image_url = tag.imageUrl;
    return next;
  });
}

export function apiAvatarToLibrary(
  avatar: { data_url?: string | null; asset_id?: string | null; url?: string | null } | null | undefined,
): string | null {
  return avatar?.data_url ?? avatar?.url ?? null;
}

export function libraryAvatarToApi(
  avatarUrl: string | null | undefined,
): { data_url: string } | null {
  return avatarUrl ? { data_url: avatarUrl } : null;
}

/** Payload fields shared by create and update (contract snake_case). */
export function mediaPayloadFromDraft(draft: {
  avatarUrl: string | null;
  tags: readonly LibraryTag[];
}): Pick<PersonaCreate, "avatar" | "tags"> {
  return {
    avatar: libraryAvatarToApi(draft.avatarUrl),
    tags: libraryTagsToApi(draft.tags),
  };
}

export function personaScopeFor(persona: Persona | PersonaDetail): PersonaScope {
  // The library splits organization/system/builtin; career's visible
  // system rows are the built-ins and organization rows are the rest.
  if (personaScopeKind(persona as Persona) === "user") return "user";
  if (personaScopeKind(persona as Persona) === "builtin") return "builtin";
  if (persona.scope === "system") return "system";
  return "organization";
}

export function personaAccentFor(value: string): PersonaAccent {
  return personaAccent(value);
}

export function personaStatusTone(status: string): PersonaCardStatusTone {
  if (status === "published") return "success";
  if (status === "archived") return "neutral";
  return "warning";
}

export interface PersonaDisplayOptions {
  t: (key: string, options?: Record<string, unknown>) => string;
  admin?: boolean;
  defaultLocked?: boolean;
  /** Admin default lock state (only meaningful on the default row). */
  lockedDefault?: boolean;
}

/**
 * PersonaOut/DetailOut -> library card row. Keeps the real default,
 * locked, read-only, imported and draft state from the API.
 */
export function personaToCardItem(
  persona: Persona | PersonaDetail,
  options: PersonaDisplayOptions,
): PersonaCardItem {
  const { t, admin = false, defaultLocked = false, lockedDefault = false } = options;
  const kind = personaScopeKind(persona as Persona);
  const status = personaStatus(persona.status);
  const isMine = !admin && kind === "user" && persona.is_mine;
  const draftPending = Boolean(persona.has_draft);
  const statusLabel = draftPending
    ? t("personas.list.draftPending")
    : status
      ? t(`personas.status.${status}`)
      : undefined;
  return {
    id: persona.id,
    name: persona.name,
    description: persona.description || undefined,
    scope: personaScopeFor(persona),
    icon: personaIcon(persona.icon),
    accent: personaAccentFor(persona.accent),
    avatarUrl: apiAvatarToLibrary(persona.avatar) ?? undefined,
    tags: apiTagsToLibrary(persona.tags),
    isDefault: persona.is_default,
    defaultLocked: Boolean(persona.is_default && (persona.default_locked || defaultLocked)),
    rowLocked: !admin && !isMine,
    // Admin duplicate copies the published version, so a draft-backed card
    // cannot offer it until the draft is published or discarded.
    copyable: admin ? Boolean(persona.copyable && !draftPending) : persona.copyable,
    archived: persona.status === "archived",
    unavailable: false,
    imported: Boolean(persona.forked_from_id),
    statusLabel,
    statusTone: draftPending ? "warning" : personaStatusTone(persona.status),
    meta: isMine ? t("personas.list.ownedMeta") : undefined,
    locked: lockedDefault,
    actionsDisabled: false,
  };
}

/** PersonaOut/DetailOut -> library switcher row. */
export function personaToSwitcherItem(
  persona: Persona,
  defaultLocked = false,
) {
  const kind = personaScopeKind(persona);
  return {
    id: persona.id,
    name: persona.name,
    description: persona.description || undefined,
    scope: personaScopeFor(persona),
    icon: personaIcon(persona.icon),
    accent: personaAccentFor(persona.accent),
    avatarUrl: apiAvatarToLibrary(persona.avatar) ?? undefined,
    tags: apiTagsToLibrary(persona.tags),
    isDefault: persona.is_default,
    defaultLocked: Boolean(persona.default_locked || (persona.is_default && defaultLocked)),
    rowLocked: !persona.is_mine && kind === "user",
    copyable: persona.copyable,
    archived: persona.status === "archived",
    unavailable: false,
    replyLanguage: replyLanguageFor(persona),
  };
}

export function replyLanguageFor(persona: Persona): string | undefined {
  const value = (persona as Persona & { response_language?: string | null })
    .response_language;
  return typeof value === "string" && value !== "" && value !== "auto"
    ? value
    : undefined;
}
