import {
  BookOpen,
  Briefcase,
  Compass,
  Focus,
  GraduationCap,
  HeartPulse,
  MessageCircle,
  Search,
  Sparkles,
  WandSparkles,
  type LucideIcon,
} from "lucide-react";

import type { PersonaAccent } from "@neuronection/assistant-ui/persona-switcher";
import type { PersonaIconPickerOption } from "@neuronection/assistant-ui/persona-fields";
import type { Persona } from "@/api/personas";

/** The contract persona icon vocabulary (plan 244/245). */
export const PERSONA_ICONS = {
  sparkles: Sparkles,
  compass: Compass,
  briefcase: Briefcase,
  "graduation-cap": GraduationCap,
  "heart-pulse": HeartPulse,
  search: Search,
  focus: Focus,
  "book-open": BookOpen,
  "message-circle": MessageCircle,
  wand: WandSparkles,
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

export function personaIconOptions(
  t: (key: string) => string,
): PersonaIconPickerOption[] {
  return PERSONA_ICON_KEYS.map((key) => ({
    key,
    icon: PERSONA_ICONS[key],
    label: t(`personas.editor.iconName.${key}`),
  }));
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
