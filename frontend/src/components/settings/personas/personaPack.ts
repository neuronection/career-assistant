import type { PersonaMediaValue } from "@neuronection/assistant-ui/persona-fields";
import type { PersonaTag as LibraryTag } from "@neuronection/assistant-ui/persona-fields";

import type { PersonaDetail } from "@/api/personas";
import {
  libraryAvatarToApi,
  libraryTagsToApi,
} from "@/components/settings/personas/personaAdapter";

/** Deterministic defaults for the contract's required generation bounds. */
export const PERSONA_PACK_GENERATION_DEFAULTS = {
  temperature: 0.7,
  top_p: 1,
  max_tokens: 2048,
  stop: [] as string[],
} as const;

const SLUG_RE = /^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$/;
const TOOL_KEY_RE = /^[a-z0-9][a-z0-9._-]{0,127}$/;
const LOCALE_RE = /^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$/;

export interface PersonaPackDraft {
  name: string;
  description: string;
  icon: string;
  accent: string;
  avatar: PersonaMediaValue;
  tags: LibraryTag[];
  promptTemplate: string;
  defaultLocale: string;
  responseLanguage: string;
  languageNotes: string;
  generationConfig: Record<string, unknown>;
  copyable: boolean;
  toolRules: readonly { tool_key: string; mode: string }[];
  skills: readonly {
    skill_key: string;
    skill_version_id: string | null;
    activation: string;
    variables: Record<string, string>;
    priority: number;
  }[];
  locales: readonly {
    locale: string;
    name: string;
    description: string;
    language_notes: string;
    status?: string;
    source?: string;
    revision?: number;
    reviewed_by?: string | null;
    reviewed_at?: string | null;
  }[];
}

export interface BuildPersonaPackOptions {
  draft: PersonaPackDraft;
  detail: PersonaDetail | null;
  scope: "user" | "system";
  userRef?: string | null;
  variables?: readonly string[];
}

/** Mirrors backend `slugify` for a deterministic unsaved-draft key. */
export function personaKeySlug(value: string): string {
  const ascii = Array.from(value.normalize("NFKD"))
    .filter((char) => {
      const code = char.charCodeAt(0);
      return code >= 0x20 && code <= 0x7e;
    })
    .join("");
  let slug = ascii
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 64)
    .replace(/-+$/g, "");
  if (slug.length < 2) slug = slug ? `${slug}-persona` : "persona";
  return slug;
}

const SHA256_K = [
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1,
  0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3,
  0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786,
  0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147,
  0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
  0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
  0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a,
  0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
  0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

function rotr(value: number, bits: number): number {
  return (value >>> bits) | (value << (32 - bits));
}

/** Pure-JS SHA-256 hex digest (the preview must compute synchronously). */
export function sha256Hex(value: string): string {
  const bytes = new TextEncoder().encode(value);
  const paddedLength = (((bytes.length + 9 + 63) >> 6) << 6);
  const data = new Uint8Array(paddedLength);
  data.set(bytes);
  data[bytes.length] = 0x80;
  const view = new DataView(data.buffer);
  const bitLength = bytes.length * 8;
  view.setUint32(paddedLength - 8, Math.floor(bitLength / 0x100000000));
  view.setUint32(paddedLength - 4, bitLength >>> 0);

  let h0 = 0x6a09e667;
  let h1 = 0xbb67ae85;
  let h2 = 0x3c6ef372;
  let h3 = 0xa54ff53a;
  let h4 = 0x510e527f;
  let h5 = 0x9b05688c;
  let h6 = 0x1f83d9ab;
  let h7 = 0x5be0cd19;
  const w = new Uint32Array(64);

  for (let offset = 0; offset < paddedLength; offset += 64) {
    for (let i = 0; i < 16; i += 1) {
      w[i] = view.getUint32(offset + i * 4);
    }
    for (let i = 16; i < 64; i += 1) {
      const s0 = rotr(w[i - 15]!, 7) ^ rotr(w[i - 15]!, 18) ^ (w[i - 15]! >>> 3);
      const s1 = rotr(w[i - 2]!, 17) ^ rotr(w[i - 2]!, 19) ^ (w[i - 2]! >>> 10);
      w[i] = (w[i - 16]! + s0 + w[i - 7]! + s1) >>> 0;
    }
    let a = h0;
    let b = h1;
    let c = h2;
    let d = h3;
    let e = h4;
    let f = h5;
    let g = h6;
    let h = h7;
    for (let i = 0; i < 64; i += 1) {
      const s1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
      const ch = (e & f) ^ (~e & g);
      const temp1 = (h + s1 + ch + SHA256_K[i]! + w[i]!) >>> 0;
      const s0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const temp2 = (s0 + maj) >>> 0;
      h = g;
      g = f;
      f = e;
      e = (d + temp1) >>> 0;
      d = c;
      c = b;
      b = a;
      a = (temp1 + temp2) >>> 0;
    }
    h0 = (h0 + a) >>> 0;
    h1 = (h1 + b) >>> 0;
    h2 = (h2 + c) >>> 0;
    h3 = (h3 + d) >>> 0;
    h4 = (h4 + e) >>> 0;
    h5 = (h5 + f) >>> 0;
    h6 = (h6 + g) >>> 0;
    h7 = (h7 + h) >>> 0;
  }
  return [h0, h1, h2, h3, h4, h5, h6, h7]
    .map((part) => part.toString(16).padStart(8, "0"))
    .join("");
}

/** Canonical JSON matching backend `_hash_json` (sorted keys, no spaces). */
export function canonicalJson(value: unknown): string {
  if (value === null || typeof value !== "object") {
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    return `[${value.map((item) => canonicalJson(item)).join(",")}]`;
  }
  const record = value as Record<string, unknown>;
  const keys = Object.keys(record).sort();
  return `{${keys
    .map((key) => `${JSON.stringify(key)}:${canonicalJson(record[key])}`)
    .join(",")}}`;
}

function packTimestamp(value: unknown): string | null {
  if (typeof value !== "string" || !value) return null;
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return null;
  return parsed.toISOString();
}

function validLocale(value: string): boolean {
  return value.length >= 2 && value.length <= 35 && LOCALE_RE.test(value);
}

function validResponseLanguage(value: string): boolean {
  return value === "auto" || validLocale(value);
}

function numberInRange(
  value: unknown,
  fallback: number,
  minimum: number,
  maximum: number,
): number {
  const numeric =
    typeof value === "number"
      ? value
      : typeof value === "string" && value.trim() !== ""
        ? Number(value)
        : Number.NaN;
  if (!Number.isFinite(numeric) || numeric < minimum || numeric > maximum) return fallback;
  return numeric;
}

function sortedBy<T>(rows: T[], key: (row: T) => string): T[] {
  return [...rows].sort((left, right) => {
    const a = key(left);
    const b = key(right);
    return a < b ? -1 : a > b ? 1 : 0;
  });
}

/**
 * Build the contract `persona-pack` document previewed by the editor.
 *
 * This is a deterministic draft pack derived from the current saved/detail
 * state plus the editor draft, not the PersonaCreate request body: it carries
 * `schema_version: 1`, `kind: "persona-pack"`, the contract persona scope and
 * server-owned placeholders (deterministic draft key for unsaved personas,
 * null `scope_ref`/`forked_from`/`created_by`, current user ref for user
 * scope), the server-assigned restricted template engine, the allowlist
 * variables projection, default generation bounds for omitted fields, and a
 * canonical SHA-256 `content_hash`. Server validators still run on save.
 */
export function buildPersonaPack({
  draft,
  detail,
  scope,
  userRef,
  variables = [],
}: BuildPersonaPackOptions) {
  const packScope: "user" | "system" =
    detail?.scope === "system" || detail?.scope === "user" ? detail.scope : scope;
  const status =
    detail?.status === "draft" ||
    detail?.status === "published" ||
    detail?.status === "archived"
      ? detail.status
      : "draft";
  const key =
    detail?.key && SLUG_RE.test(detail.key) ? detail.key : personaKeySlug(draft.name);

  const avatar = libraryAvatarToApi(draft.avatar);
  const tags = libraryTagsToApi(draft.tags);

  const localeVariants = sortedBy(
    draft.locales
      .filter((row) => row.name.trim().length > 0)
      .map((row) => {
        const name = row.name.trim();
        const description = row.description.trim();
        const notes = row.language_notes;
        const source = row.source === "machine" ? ("machine" as const) : ("authored" as const);
        const localeStatus =
          row.status === "draft" ||
          row.status === "published" ||
          row.status === "superseded"
            ? row.status
            : ("draft" as const);
        const revision =
          Number.isInteger(row.revision) && (row.revision ?? 0) >= 1 ? (row.revision as number) : 1;
        const reviewedBy =
          typeof row.reviewed_by === "string" && row.reviewed_by.length > 0
            ? row.reviewed_by
            : null;
        return {
          locale: row.locale,
          revision,
          name,
          description,
          language_notes: notes,
          status: localeStatus,
          source,
          source_hash: sha256Hex(`${row.locale}:${name}:${description}:${notes}`),
          reviewed_by: reviewedBy,
          reviewed_at: packTimestamp(row.reviewed_at),
        };
      }),
    (row) => row.locale,
  );

  const skillDefaults = sortedBy(
    draft.skills
      .filter((skill) => skill.activation !== "off")
      .map((skill) => ({
        skill_key: skill.skill_key,
        skill_version_id: skill.skill_version_id ?? null,
        activation: ["always", "available", "manual", "off"].includes(skill.activation)
          ? skill.activation
          : "off",
        variables: Object.fromEntries(
          Object.entries(skill.variables ?? {}).filter(([, value]) =>
            ["string", "number", "boolean"].includes(typeof value),
          ),
        ),
        priority:
          Number.isInteger(skill.priority) && skill.priority >= 0 && skill.priority <= 1000
            ? skill.priority
            : 0,
      })),
    (row) => row.skill_key,
  );

  const toolRules = sortedBy(
    draft.toolRules
      .filter((rule) => TOOL_KEY_RE.test(rule.tool_key))
      .map((rule) => ({
        tool_key: rule.tool_key,
        mode: ["inherit", "allow", "deny"].includes(rule.mode) ? rule.mode : "inherit",
      })),
    (row) => row.tool_key,
  );

  const generationConfig = draft.generationConfig ?? {};
  const stopValues = Array.isArray(generationConfig.stop)
    ? generationConfig.stop
        .filter(
          (item): item is string =>
            typeof item === "string" && item.length >= 1 && item.length <= 64,
        )
        .slice(0, 4)
    : [];
  const generation = {
    temperature: numberInRange(
      generationConfig.temperature,
      PERSONA_PACK_GENERATION_DEFAULTS.temperature,
      0,
      2,
    ),
    top_p: numberInRange(
      generationConfig.top_p,
      PERSONA_PACK_GENERATION_DEFAULTS.top_p,
      0,
      1,
    ),
    max_tokens: Math.trunc(
      numberInRange(
        generationConfig.max_tokens,
        PERSONA_PACK_GENERATION_DEFAULTS.max_tokens,
        1,
        65536,
      ),
    ),
    stop: stopValues,
  };

  const variablesSchema = Object.fromEntries(
    variables
      .filter((name) => /^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$/.test(name))
      .map((name) => [name, { type: "string", required: false, description: "" }]),
  );

  const defaultLocale = validLocale(draft.defaultLocale) ? draft.defaultLocale : "en";
  const responseLanguage = validResponseLanguage(draft.responseLanguage)
    ? draft.responseLanguage
    : "auto";
  const promptTemplate = draft.promptTemplate;
  const languageNotes = draft.languageNotes;
  const templateEngine = "restricted";

  const versionHashPayload = {
    default_locale: defaultLocale,
    prompt_template: promptTemplate,
    template_engine: templateEngine,
    response_language: responseLanguage,
    language_notes: languageNotes,
    generation_config: { ...generationConfig },
    tool_rules: toolRules.map((rule) => ({
      tool_key: rule.tool_key,
      mode: rule.mode,
    })),
    skill_defaults: skillDefaults,
    locales: localeVariants.map((row) => ({
      locale: row.locale,
      name: row.name,
      description: row.description,
      language_notes: row.language_notes,
      source: row.source,
    })),
  };
  const contentHash = sha256Hex(canonicalJson(versionHashPayload));
  const savedVersion = detail?.current_version?.version;
  const versionNumber =
    typeof savedVersion === "number" && Number.isInteger(savedVersion) && savedVersion >= 1
      ? savedVersion
      : 1;

  const userReference =
    packScope === "user"
      ? typeof userRef === "string" && userRef.length > 0
        ? userRef
        : "current-user"
      : null;
  const archivedAt =
    status === "archived" ? packTimestamp(detail?.updated_at) : null;

  return {
    schema_version: 1 as const,
    kind: "persona-pack" as const,
    persona: {
      key,
      name: draft.name.trim(),
      description: draft.description.trim(),
      icon: draft.icon,
      accent: draft.accent,
      avatar,
      tags,
      scope: packScope,
      tenant_ref: null,
      user_ref: userReference,
      scope_ref: null,
      forked_from: null,
      copyable: draft.copyable,
      status,
      created_by: null,
      archived_at: archivedAt,
      deleted_at: null,
    },
    version: {
      version: versionNumber,
      default_locale: defaultLocale,
      prompt_template: promptTemplate,
      template_engine: templateEngine,
      variables_schema: variablesSchema,
      response_language: responseLanguage,
      language_notes: languageNotes,
      generation,
      tool_rules: toolRules,
      skill_defaults: skillDefaults,
      locale_variants: localeVariants,
      content_hash: contentHash,
      published_at: packTimestamp(detail?.current_version?.published_at),
      change_note: "",
    },
  };
}

export type PersonaPack = ReturnType<typeof buildPersonaPack>;
