/**
 * Career's mapping onto the shared filter module (plan C1.1): the URL state
 * stays career-shaped (`include`/`exclude` string arrays per axis) and every
 * rail renders the family `FacetChip`/`FilterSection`/`FilterRail` from
 * `@neuronection/assistant-ui/filters`. Nothing here renders — it is the
 * pure translation between the two shapes plus the one active-count rule
 * every surface shares (`activeFilterCount`), so the three career URL
 * encodings and their allowlists stay untouched.
 */

import type {
  FacetChipLabels,
  FilterFacet,
  FilterOption,
  FilterRailLabels,
  FilterRailLayout,
  FilterValue,
} from "@neuronection/assistant-ui/filters";

import type { ContainerBand } from "@/hooks/useContainerBand";

/** One facet value as career pages know it: label + the count it was given.
 * `null` is the shared module's “not recorded” bucket, not a sentinel string. */
export interface FacetValue {
  value: string | null;
  label: string;
  count?: number;
  /** The host truncated the bucket, so the shared chip renders `≥N`. */
  countAtLeast?: boolean;
  hint?: string;
}

export type Translate = (key: string, options?: Record<string, unknown>) => string;

export type TriStateMode = "include" | "exclude" | "clear";

/** The facet count trust state the shared chip understands. */
export type CountsState = NonNullable<FilterFacet["countsState"]>;

/**
 * What a facet's counts are worth right now. The shared chip withholds every
 * number (and its accessible-name suffix) unless this is `ready`, and marks
 * itself `aria-busy` while loading. Pass `failed` when the last request
 * rejected: the numbers on screen are stale, so none may be rendered.
 */
export function countsState({
  loading = false,
  failed = false,
}: {
  loading?: boolean;
  failed?: boolean;
} = {}): CountsState {
  if (failed) return "error";
  return loading ? "loading" : "ready";
}

/**
 * The one active-count rule (plan §2.5), shared by every career surface so
 * `/postings`, `/catalog`, `/companies`, `/autopilot` and the preset bar
 * cannot drift apart again: **one per included value, one per excluded
 * value, one per bound or boolean filter**.
 *
 * Values that are not facets have no argument here on purpose — the text
 * query (`q`, a description search), a mode that selects the dataset
 * (`basis`), a match modifier (`skill_mode`, skill expansion), the sort and
 * the page/cursor are searches or settings, not filters, and must never move
 * the badge. A facet include + exclude pair counts two (one per value).
 *
 * `bounds` counts everything that is set: `null`/`undefined`/`""` mean unset,
 * and a real `0` is a bound — `false` counts too, so plain booleans belong in
 * `flags`. A tri-state toggle (`remote_only`, `saved`) must be passed as
 * `value !== null` in `flags`, because its `false` is a filter.
 */
export function activeFilterCount(parts: {
  /** Per-axis include value lists; every value counts once. */
  include?: ReadonlyArray<ReadonlyArray<unknown>>;
  /** Per-axis exclude value lists; every value counts once. */
  exclude?: ReadonlyArray<ReadonlyArray<unknown>>;
  /** One slot per bound filter (min/max/window/level); set values count. */
  bounds?: ReadonlyArray<unknown>;
  /** One slot per boolean filter; truthy counts once. */
  flags?: ReadonlyArray<boolean | null | undefined>;
}): number {
  const values = (lists: ReadonlyArray<ReadonlyArray<unknown>> = []) =>
    lists.reduce((sum, list) => sum + list.length, 0);
  const bounds = (parts.bounds ?? []).filter(
    (value) => value !== null && value !== undefined && value !== ""
  ).length;
  const flags = (parts.flags ?? []).filter(Boolean).length;
  return values(parts.include) + values(parts.exclude) + bounds + flags;
}

/**
 * The tri-state cycle for one value: off → include → exclude → off.
 * Include and exclude are mutually exclusive per value (every mode drops the
 * value from the other list).
 */
export function triStateToggle(
  include: readonly string[],
  exclude: readonly string[],
  value: string,
  mode: TriStateMode
): { include: string[]; exclude: string[] } {
  if (mode === "clear") {
    return {
      include: include.filter((v) => v !== value),
      exclude: exclude.filter((v) => v !== value),
    };
  }
  if (mode === "exclude") {
    return {
      include: include.filter((v) => v !== value),
      exclude: [...exclude.filter((v) => v !== value), value],
    };
  }
  return {
    include: [...include.filter((v) => v !== value), value],
    exclude: exclude.filter((v) => v !== value),
  };
}

/**
 * Career's include/exclude pair as the shared multi value.
 */
export function multiValue(
  include: readonly (string | null)[],
  exclude: readonly (string | null)[] = []
): FilterValue {
  return { kind: "multi", include: [...include], exclude: [...exclude] };
}

/** Career's single-valued axis (one value or none) as the shared single value. */
export function singleValue(value: string | null): FilterValue {
  return { kind: "single", value };
}

/**
 * Resolve facet options for the shared chip.
 *
 * A value that is applied but missing from the source list is kept — with no
 * count — so a URL-borne or stale selection stays visible and removable
 * (plan §3.2/D15) instead of narrowing the list invisibly. Counts are copied
 * only when the host actually has one: no count is ever invented, and `0` from
 * a facet is passed through as a real zero.
 */
export function facetOptions(
  values: FacetValue[],
  selected: {
    include?: (string | null)[];
    exclude?: (string | null)[];
  } = {}
): FilterOption[] {
  const options: FilterOption[] = values.map((entry) => ({
    value: entry.value,
    label: entry.label,
    ...(entry.count === undefined ? {} : { count: entry.count }),
    ...(entry.countAtLeast ? { countAtLeast: true } : {}),
    ...(entry.hint === undefined ? {} : { hint: entry.hint }),
  }));
  const known = new Set(options.map((option) => option.value));
  for (const value of [...(selected.include ?? []), ...(selected.exclude ?? [])]) {
    if (value === null || known.has(value)) continue;
    known.add(value);
    options.push({ value, label: value });
  }
  return options;
}

/**
 * The filter module owns no strings: career passes its own. `excluded`,
 * `noneMatch` and `notRecorded` are the AT-only suffixes/names the shared
 * chip and section need; the menu words name the tri-state row actions.
 */
export function facetLabels(t: Translate): FacetChipLabels {
  return {
    excluded: t("filters.excluded"),
    noneMatch: t("filters.noneMatch"),
    notRecorded: t("filters.notRecorded"),
    remove: (label) => t("filters.removeValue", { value: label }),
    include: t("filters.include"),
    exclude: t("filters.exclude"),
    clear: t("filters.clickToClear"),
    optionMenu: (label) => t("filters.optionMenu", { value: label }),
  };
}

/**
 * The page-container band → shared rail layout. `wide` keeps the vertical
 * rail; every narrower band uses the compact toolbar + `PanelModal` sheet.
 * Measured on the page container (never the viewport): the chat dock narrows
 * the column without moving the viewport.
 */
export function railLayout(band?: ContainerBand): FilterRailLayout {
  return (band ?? "wide") === "wide" ? "rail" : "compact";
}

/** The shared rail's own strings, in career's locale. */
export function railLabels(t: Translate): FilterRailLabels {
  return {
    filters: t("filters.title"),
    clearAll: t("filters.clearAll"),
    close: t("filters.close"),
    done: t("filters.done"),
  };
}
