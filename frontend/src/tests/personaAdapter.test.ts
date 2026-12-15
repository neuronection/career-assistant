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

  it("round-trips content-addressed avatar and tag asset references", () => {
    const assetId = "a".repeat(64);
    const base = `/api/v1/personas/media/${assetId}`;
    const thumb = `${base}/thumb`;
    const assetPayload = {
      ...payload,
      avatar: { asset_id: assetId, url: thumb },
      tags: [
        { label: "Career", icon: "🎯", asset_id: assetId, url: thumb },
        { label: "Focus" },
      ],
    } satisfies Persona;

    expect(apiAvatarToLibrary(assetPayload.avatar)).toEqual({
      asset_id: assetId,
      url: thumb,
    });
    const libraryTags = apiTagsToLibrary(assetPayload.tags);
    expect(libraryTags).toEqual([
      {
        label: "Career",
        icon: "🎯",
        imageUrl: thumb,
        url: thumb,
        assetId: assetId,
        thumbUrl: thumb,
      },
      { label: "Focus" },
    ]);

    const serialized = JSON.stringify(
      mediaPayloadFromDraft({
        avatar: apiAvatarToLibrary(assetPayload.avatar),
        tags: libraryTags,
      }),
    );
    expect(serialized).not.toContain("data_url");
    expect(serialized).not.toContain("image_url");
    expect(JSON.parse(serialized)).toEqual({
      avatar: { asset_id: assetId, url: thumb },
      tags: [
        { label: "Career", icon: "🎯", asset_id: assetId, url: thumb },
        { label: "Focus" },
      ],
    });

    const card = personaToCardItem(assetPayload, { t: (key) => key });
    expect(card).toMatchObject({
      avatarUrl: thumb,
      avatarAssetId: assetId,
      avatarThumbUrl: thumb,
    });
    expect(card.tags?.[0]).toMatchObject({
      assetId,
      thumbUrl: thumb,
    });
  });

  it("keeps full detail URLs while deriving thumb URLs for cards", () => {
    const assetId = "b".repeat(64);
    const full = `/api/v1/personas/media/${assetId}`;
    const thumb = `${full}/thumb`;
    const detailPayload = {
      ...payload,
      avatar: { asset_id: assetId, url: full },
      tags: [{ label: "Career", asset_id: assetId, url: full }],
    } satisfies Persona;
    expect(apiAvatarToLibrary(detailPayload.avatar)).toEqual({
      asset_id: assetId,
      url: full,
    });
    expect(apiTagsToLibrary(detailPayload.tags)[0]).toMatchObject({
      imageUrl: full,
      url: full,
      assetId,
      thumbUrl: thumb,
    });
    expect(personaToCardItem(detailPayload, { t: (key) => key })).toMatchObject({
      avatarUrl: full,
      avatarAssetId: assetId,
      avatarThumbUrl: thumb,
    });
  });

  it("drops remote and unsafe media URLs instead of carrying them", () => {
    expect(
      apiAvatarToLibrary({
        asset_id: null,
        data_url: null,
        url: "https://evil.example/avatar.png",
      }),
    ).toBeNull();
    expect(
      apiTagsToLibrary([{ label: "Bad", image_url: "https://evil.example/logo.png" }]),
    ).toEqual([{ label: "Bad" }]);
    expect(libraryAvatarToApi("https://evil.example/avatar.png")).toBeNull();
    expect(
      libraryTagsToApi([
        { label: "Bad", imageUrl: "javascript:alert(1)" },
        { label: "Bad2", imageUrl: "//evil.example/logo.png" },
      ]),
    ).toEqual([{ label: "Bad" }, { label: "Bad2" }]);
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
