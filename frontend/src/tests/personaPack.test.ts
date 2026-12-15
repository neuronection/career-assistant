import { describe, expect, it } from "vitest";

import {
  buildPersonaPack,
  canonicalJson,
  personaKeySlug,
  sha256Hex,
  type PersonaPackDraft,
} from "@/components/settings/personas/personaPack";
import { personaPackSchemaErrors } from "@/tests/personaSchema";

function draft(overrides: Partial<PersonaPackDraft> = {}): PersonaPackDraft {
  return {
    name: "New coach",
    description: "Draft description",
    icon: "sparkles",
    accent: "neutral",
    avatar: null,
    tags: [],
    promptTemplate: "Be direct.",
    defaultLocale: "en",
    responseLanguage: "auto",
    languageNotes: "",
    generationConfig: {},
    copyable: true,
    toolRules: [],
    skills: [],
    locales: [],
    ...overrides,
  };
}

describe("persona pack preview builder", () => {
  it("computes canonical sha256 digests for the content hash", () => {
    expect(sha256Hex("")).toBe(
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    );
    expect(sha256Hex("abc")).toBe(
      "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
    );
    expect(canonicalJson({ b: 1, a: { d: 2, c: 3 } })).toBe(
      '{"a":{"c":3,"d":2},"b":1}',
    );
  });

  it("builds a schema-valid deterministic new user draft pack", () => {
    const pack = buildPersonaPack({
      draft: draft({ name: "A" }),
      detail: null,
      scope: "user",
      variables: ["user.first_name"],
    });
    expect(personaPackSchemaErrors(pack)).toEqual([]);
    expect(pack.schema_version).toBe(1);
    expect(pack.kind).toBe("persona-pack");
    expect(pack.persona.key).toBe("a-persona");
    expect(pack.persona.scope).toBe("user");
    expect(pack.persona.user_ref).toBe("current-user");
    expect(pack.persona.scope_ref).toBeNull();
    expect(pack.persona.forked_from).toBeNull();
    expect(pack.version.version).toBe(1);
    expect(pack.version.template_engine).toBe("restricted");
    expect(pack.version.generation).toEqual({
      temperature: 0.7,
      top_p: 1,
      max_tokens: 2048,
      stop: [],
    });
    expect(pack.version.variables_schema).toEqual({
      "user.first_name": { type: "string", required: false, description: "" },
    });
    expect(personaKeySlug("!!!")).toBe("persona");
    expect(personaKeySlug("Straße Guide")).toBe("strae-guide");
  });

  it("builds a schema-valid new system admin draft pack with null ownership refs", () => {
    const pack = buildPersonaPack({
      draft: draft({ name: "System draft" }),
      detail: null,
      scope: "system",
      userRef: "ignored-for-system",
    });
    expect(personaPackSchemaErrors(pack)).toEqual([]);
    expect(pack.persona.scope).toBe("system");
    expect(pack.persona.tenant_ref).toBeNull();
    expect(pack.persona.user_ref).toBeNull();
  });

  it("recomputes content_hash deterministically when version content changes", () => {
    const first = buildPersonaPack({ draft: draft(), detail: null, scope: "user" });
    const same = buildPersonaPack({ draft: draft(), detail: null, scope: "user" });
    const changed = buildPersonaPack({
      draft: draft({ promptTemplate: "Be kind." }),
      detail: null,
      scope: "user",
    });
    expect(first.version.content_hash).toMatch(/^[0-9a-f]{64}$/);
    expect(same.version.content_hash).toBe(first.version.content_hash);
    expect(changed.version.content_hash).not.toBe(first.version.content_hash);
  });
});
