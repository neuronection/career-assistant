/**
 * Plan 230 Appendix A — the source→editable-field matrix.
 *
 * Only fields the renderer can actually print are offered, and only for
 * sources whose text is item-scoped. Certifications are head-only (their
 * description never renders); achievements carry a single `date`; the
 * selection-only sources (skills/languages/interests) are managed through
 * the list editor instead of a text drawer.
 */
export type DrawerFieldKind = "text" | "month" | "rich" | "bullets";

export interface DrawerFieldSpec {
  key: string;
  labelKey: string;
  kind: DrawerFieldKind;
}

const TITLE: DrawerFieldSpec = {
  key: "title",
  labelKey: "cvBuilder.drawer.field.title",
  kind: "text",
};
const ORG: DrawerFieldSpec = {
  key: "org",
  labelKey: "cvBuilder.drawer.field.org",
  kind: "text",
};
const ISSUER: DrawerFieldSpec = {
  key: "issuer",
  labelKey: "cvBuilder.drawer.field.issuer",
  kind: "text",
};
const START: DrawerFieldSpec = {
  key: "start",
  labelKey: "cvBuilder.drawer.field.start",
  kind: "month",
};
const END: DrawerFieldSpec = {
  key: "end",
  labelKey: "cvBuilder.drawer.field.end",
  kind: "month",
};
const DATE: DrawerFieldSpec = {
  key: "date",
  labelKey: "cvBuilder.drawer.field.date",
  kind: "month",
};
const DESCRIPTION: DrawerFieldSpec = {
  key: "description",
  labelKey: "cvBuilder.drawer.field.description",
  kind: "rich",
};
const BULLETS: DrawerFieldSpec = {
  key: "achievements",
  labelKey: "cvBuilder.drawer.field.bullets",
  kind: "bullets",
};

const ITEM_FIELDS: DrawerFieldSpec[] = [
  TITLE,
  ORG,
  START,
  END,
  DESCRIPTION,
  BULLETS,
];

export const DRAWER_FIELDS: Record<string, DrawerFieldSpec[]> = {
  experience: ITEM_FIELDS,
  projects: ITEM_FIELDS,
  volunteer: ITEM_FIELDS,
  education: [TITLE, ORG, START, END, DESCRIPTION],
  certifications: [TITLE, ORG, START, END],
  achievements: [TITLE, ISSUER, DATE],
};

export function drawerFieldsFor(sourceKey: string): DrawerFieldSpec[] {
  return DRAWER_FIELDS[sourceKey] ?? [];
}

export function isDrawerSource(sourceKey: string): boolean {
  return drawerFieldsFor(sourceKey).length > 0;
}

/** Fields a pinned saved version owns at render time (plan 229 S0.1). */
export function pinnedOwnedFields(
  sourceKey: string,
  payload: { description?: string; achievements?: unknown } | null | undefined
): Set<string> {
  const owned = new Set<string>();
  if (!payload) return owned;
  const fields = drawerFieldsFor(sourceKey);
  if (
    fields.some((field) => field.kind === "rich") &&
    payload.description != null
  ) {
    owned.add("description");
  }
  if (
    fields.some((field) => field.kind === "bullets") &&
    Array.isArray(payload.achievements)
  ) {
    owned.add("achievements");
  }
  return owned;
}
