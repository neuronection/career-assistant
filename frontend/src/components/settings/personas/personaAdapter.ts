import {
  personaAvatarFromContract,
  personaAvatarToContract,
  personaMediaPath,
  personaMediaSrc,
  personaTagImageFromContract,
  personaTagImageToContract,
  type PersonaAvatarContract,
  type PersonaMediaAsset,
  type PersonaMediaValue,
} from "@neuronection/assistant-ui/persona-fields";
import type { PersonaAccent, PersonaScope, PersonaTag as LibraryTag } from "@neuronection/assistant-ui/persona-switcher";
import type { PersonaCardItem, PersonaCardStatusTone } from "@neuronection/assistant-ui/persona-list";

import type {
  Persona,
  PersonaAvatar,
  PersonaDetail,
  PersonaCreate,
  PersonaTag,
} from "@/api/personas";
import {
  personaAccent,
  personaIcon,
  personaScopeKind,
  personaStatus,
} from "@/components/settings/personas/personaMeta";

/**
 * Adapter between the persona API contract (snake_case: `avatar.data_url` /
 * `avatar.asset_id,url`, `tags[].image_url` / `tags[].asset_id,url`) and the
 * shared library's presentational fields (`avatarUrl`, `imageUrl`, asset refs).
 *
 * The backend uses Pydantic `extra="forbid"`, so a camelCase key leaking
 * into a create/update payload is a 422. Every conversion passes through
 * the shared library contract helpers here and is pinned by a real-payload
 * fixture test. Unsafe/remote URLs are dropped by those helpers.
 */
export type ApiPersonaTag = PersonaTag | { label: string; icon?: string | null; image_url?: string | null };

export function apiTagsToLibrary(tags: readonly ApiPersonaTag[] | null | undefined): LibraryTag[] {
  return (tags ?? []).map((tag) => {
    const base: LibraryTag = { label: tag.label };
    if (tag.icon) base.icon = tag.icon;
    const media = personaTagImageFromContract(tag as Parameters<typeof personaTagImageFromContract>[0]);
    if (typeof media === "string") {
      base.imageUrl = media;
    } else if (media) {
      if (media.url) {
        base.imageUrl = media.url;
        base.url = media.url;
      } else if (media.thumb_url) {
        base.imageUrl = media.thumb_url;
        base.thumbUrl = media.thumb_url;
      }
      if (media.asset_id) {
        base.assetId = media.asset_id;
        base.thumbUrl =
          base.thumbUrl ?? personaMediaPath(media.asset_id, true) ?? undefined;
      }
    }
    return base;
  });
}

export function libraryTagsToApi(tags: readonly LibraryTag[] | null | undefined): PersonaTag[] {
  return (tags ?? []).map((tag) => {
    const next: PersonaTag = { label: tag.label.trim() };
    if (tag.icon?.trim()) next.icon = tag.icon.trim();
    const media = personaTagImageToContract(tag);
    if (media) {
      if (media.asset_id) {
        next.asset_id = media.asset_id;
        if (media.url) next.url = media.url;
      } else if (media.image_url) {
        next.image_url = media.image_url;
      }
    }
    return next;
  });
}

export function apiAvatarToLibrary(
  avatar: PersonaAvatar | PersonaAvatarContract | null | undefined,
): PersonaMediaValue {
  if (!avatar) return null;
  const normalized: PersonaAvatarContract = {
    ...(avatar.data_url ? { data_url: avatar.data_url } : {}),
    ...(avatar.asset_id ? { asset_id: avatar.asset_id } : {}),
    ...(avatar.url ? { url: avatar.url } : {}),
  };
  return personaAvatarFromContract(normalized);
}

export function libraryAvatarToApi(
  avatarValue: PersonaMediaValue | string | null | undefined,
): PersonaAvatar | null {
  return personaAvatarToContract(avatarValue as PersonaMediaValue | undefined) as PersonaAvatar | null;
}

/** Payload fields shared by create and update (contract snake_case). */
export function mediaPayloadFromDraft(draft: {
  avatar?: PersonaMediaValue;
  avatarUrl?: string | null;
  tags: readonly LibraryTag[];
}): Pick<PersonaCreate, "avatar" | "tags"> {
  return {
    avatar: libraryAvatarToApi(draft.avatar !== undefined ? draft.avatar : draft.avatarUrl),
    tags: libraryTagsToApi(draft.tags),
  };
}

/** Library presentational avatar fields from one contract avatar reference. */
export function personaAvatarDisplay(
  avatar: PersonaAvatar | null | undefined,
): Pick<PersonaCardItem, "avatarUrl" | "avatarAssetId" | "avatarThumbUrl"> {
  const value = apiAvatarToLibrary(avatar);
  if (!value) return {};
  if (typeof value === "string") return { avatarUrl: value };
  const asset = value as PersonaMediaAsset;
  const full = personaMediaSrc(asset);
  const thumb = asset.asset_id
    ? personaMediaPath(asset.asset_id, true)
    : personaMediaSrc(asset, { thumb: true });
  return {
    ...(full || thumb ? { avatarUrl: full ?? thumb } : {}),
    ...(asset.asset_id ? { avatarAssetId: asset.asset_id } : {}),
    ...(thumb ? { avatarThumbUrl: thumb } : {}),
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
    ...personaAvatarDisplay(persona.avatar),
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
    ...personaAvatarDisplay(persona.avatar),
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
