import {
  Bot,
  BriefcaseBusiness,
  FileText,
  Mic,
  Sparkles,
  UserRound,
  type LucideIcon,
} from "lucide-react";

import type { PersonaAccent } from "@neuronection/assistant-ui/persona-switcher";
import type { Persona } from "@/api/personas";

/** The curated persona icon set (plan 87a §10.4). Keep in step with the
 * chat switcher's mapping; the value is stored on the persona row. */
export const PERSONA_ICONS = {
  sparkles: Sparkles,
  bot: Bot,
  mic: Mic,
  "file-text": FileText,
  "briefcase-business": BriefcaseBusiness,
  user: UserRound,
} as const satisfies Record<string, LucideIcon>;

export type PersonaIconKey = keyof typeof PERSONA_ICONS;

export const PERSONA_ICON_KEYS = Object.keys(PERSONA_ICONS) as PersonaIconKey[];

export const PERSONA_ACCENTS = [
  "primary",
  "ai",
  "success",
  "warning",
  "neutral",
] as const satisfies readonly PersonaAccent[];

export type PersonaAccentKey = (typeof PERSONA_ACCENTS)[number];

export function personaIcon(name: string): LucideIcon | undefined {
  return PERSONA_ICONS[name as PersonaIconKey];
}

export function personaAccent(value: string): PersonaAccentKey {
  return (PERSONA_ACCENTS as readonly string[]).includes(value)
    ? (value as PersonaAccentKey)
    : "neutral";
}

/** Career's seeded built-in keys (mirrors the chat switcher — built-ins
 * are system-scope rows with these stable keys). */
export const BUILTIN_PERSONA_KEYS = new Set([
  "career-general",
  "career-interview-coach",
  "career-cv-editor",
]);

export type PersonaScopeKind = "user" | "organization" | "builtin";

export function personaScopeKind(persona: Persona): PersonaScopeKind {
  if (persona.is_mine || persona.scope === "user") return "user";
  if (BUILTIN_PERSONA_KEYS.has(persona.key) || persona.scope === "builtin") {
    return "builtin";
  }
  return "organization";
}

export const PERSONA_STATUSES = ["draft", "published", "archived"] as const;

export type PersonaStatusKey = (typeof PERSONA_STATUSES)[number];

export function personaStatus(value: string): PersonaStatusKey | null {
  return (PERSONA_STATUSES as readonly string[]).includes(value)
    ? (value as PersonaStatusKey)
    : null;
}
