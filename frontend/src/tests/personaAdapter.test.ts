import { describe, expect, it } from "vitest";

import {
  apiAvatarToLibrary,
  apiTagsToLibrary,
  libraryAvatarToApi,
  libraryTagsToApi,
  mediaPayloadFromDraft,
  personaToCardItem,
} from "@/components/settings/personas/personaAdapter";
import type { Persona } from "@/api/personas";

const AVATAR =
  "data:image/webp;base64,UklGRh4AAABXRUJQVlA4TBEAAAAvAAAAAAfQ//73v/+BiOh/AAA=";
const TAG_IMAGE =
  "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==";

// Real-shape FastAPI PersonaOut/DetailOut payload (contract snake_case).
const payload = {
  id: "11111111-1111-1111-1111-111111111111",
  key: "career-interview-coach",
  scope: "system",
  name: "Interview coach",
  description: "Rehearse answers.",
  icon: "briefcase",
  accent: "ai",
  avatar: { data_url: AVATAR },
  tags: [
    { label: "Interview", icon: "🎯" },
    { label: "Career", icon: null, image_url: TAG_IMAGE },
  ],
  status: "published",
  copyable: true,
  forked_from_id: "22222222-2222-2222-2222-222222222222",
  current_version_id: "v2",
  is_default: true,
  default_locked: false,
  has_draft: true,
  draft_revision: 4,
  is_mine: false,
  dropped_tool_keys: [],
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
} satisfies Persona;

describe("persona library adapter (real API payload)", () => {
  it("maps contract avatar.data_url and tags[].image_url to library camelCase", () => {
    expect(apiAvatarToLibrary(payload.avatar)).toBe(AVATAR);
    expect(apiTagsToLibrary(payload.tags)).toEqual([
      { label: "Interview", icon: "🎯" },
      { label: "Career", imageUrl: TAG_IMAGE },
    ]);
  });

  it("maps library camelCase back to FastAPI extra=forbid snake_case", () => {
    const libraryTags = apiTagsToLibrary(payload.tags);
    const apiTags = libraryTagsToApi(libraryTags);
    expect(apiTags).toEqual([
      { label: "Interview", icon: "🎯" },
      { label: "Career", image_url: TAG_IMAGE },
    ]);
    const serialized = JSON.stringify(
      mediaPayloadFromDraft({ avatarUrl: AVATAR, tags: libraryTags }),
    );
    expect(serialized).not.toContain("avatarUrl");
    expect(serialized).not.toContain("imageUrl");
    expect(serialized).not.toContain("dataUrl");
    expect(JSON.parse(serialized)).toEqual({
      avatar: { data_url: AVATAR },
      tags: [
        { label: "Interview", icon: "🎯" },
        { label: "Career", image_url: TAG_IMAGE },
      ],
    });
  });

  it("supports explicit clear semantics with null avatar and empty tags", () => {
    expect(libraryAvatarToApi(null)).toBeNull();
    expect(libraryTagsToApi([])).toEqual([]);
    expect(mediaPayloadFromDraft({ avatarUrl: null, tags: [] })).toEqual({
      avatar: null,
      tags: [],
    });
  });

  it("keeps default/locked/imported/draft media state on card rows", () => {
    const t = (key: string) => key;
    const card = personaToCardItem(
      { ...payload, has_draft: true, forked_from_id: payload.forked_from_id },
      { t, admin: true, defaultLocked: false },
    );
    expect(card).toMatchObject({
      id: payload.id,
      avatarUrl: AVATAR,
      tags: [
        { label: "Interview", icon: "🎯" },
        { label: "Career", imageUrl: TAG_IMAGE },
      ],
      isDefault: true,
      imported: true,
      statusLabel: "personas.list.draftPending",
      statusTone: "warning",
      scope: "builtin",
    });
  });
});
