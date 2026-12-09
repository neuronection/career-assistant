import { useRef, useState, type ReactNode } from "react";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";
import {
  ArrowDown,
  ArrowUp,
  ChevronDown,
  Columns2,
  Copy,
  Eye,
  EyeOff,
  GripVertical,
  MoreHorizontal,
  Plus,
  Settings2,
  Trash2,
} from "lucide-react";
import {
  Menu,
  MenuContent,
  MenuItem,
  MenuSeparator,
  MenuTrigger,
} from "@neuronection/assistant-ui";
import { Button } from "@/components/ui";
import type { CvBlock, CvAreaId, CvContextSourceOut, CvOverridePatch } from "@/types/cv";
import {
  ACHIEVEMENT_KIND_OPTIONS,
  blockHasTitle,
  blockIconOf,
  blockLabelOf,
  DATE_FORMAT_OPTIONS,
  EXPERIENCE_KIND_OPTIONS,
  ITEM_SOURCE_OPTIONS,
  SKILLS_DISPLAY_OPTIONS,
} from "@/features/cv/components/cv/blockTypes";
import { areaOf, areasForDesign, type CvArea } from "@/features/cv/components/cv/areas";
import {
  ChipTogglesRow,
  SegmentedRow,
  StepperRow,
  TextareaField,
  ToggleRow,
  VisualSelectField,
  type VisualSelectOption,
} from "@/features/cv/components/cv/formPrimitives";
import { CustomTextEditor, CustomTextToggle } from "@/features/cv/components/cv/CustomTextEditor";
import { ContainerEditor } from "@/features/cv/components/cv/ContainerEditor";
import { BlockTypePicker } from "@/features/cv/components/cv/BlockTypePicker";
import {
  ItemListEditor,
  type ItemListRow,
} from "@/features/cv/components/cv/ItemListEditor";
import { SkillsManager } from "@/features/cv/components/cv/SkillsManager";
import {
  ACHIEVEMENT_KIND_ICONS,
  EXPERIENCE_KIND_ICONS,
  ITEM_SOURCE_ICONS,
  headingIconOf,
} from "@/features/cv/components/cv/cvIcons";

const DRAG_GHOST_CLASS =
  "pointer-events-none fixed -left-[9999px] -top-[9999px] z-[-1] rounded-lg border-2 border-[var(--as-accent)] bg-[var(--as-surface-raised)] p-2 shadow-xl";

function makeDragGhost(card: HTMLElement, maxWidth: number): HTMLElement {
  const ghost = card.cloneNode(true) as HTMLElement;
  ghost.querySelectorAll("button, input, .cv-collapse, [data-no-drag-ghost]").forEach((node) => node.remove());
  ghost.className = DRAG_GHOST_CLASS;
  ghost.style.width = `${Math.min(card.offsetWidth || maxWidth, maxWidth)}px`;
  return ghost;
}

function asNumber(value: unknown, fallback: number): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function isOn(value: unknown): boolean {
  return value === true;
}

const DATE_POSITION_OPTIONS = [
  { value: "auto", labelKey: "templateEditor.date_positions.auto" },
  { value: "inline", labelKey: "templateEditor.date_positions.inline" },
  { value: "stacked", labelKey: "templateEditor.date_positions.stacked" },
];

const ICON_OPTIONS = [
  { value: "briefcase", labelKey: "templateEditor.icons.briefcase" },
  { value: "gradcap", labelKey: "templateEditor.icons.gradcap" },
  { value: "wrench", labelKey: "templateEditor.icons.wrench" },
  { value: "globe", labelKey: "templateEditor.icons.globe" },
  { value: "award", labelKey: "templateEditor.icons.award" },
  { value: "heart", labelKey: "templateEditor.icons.heart" },
  { value: "chat", labelKey: "templateEditor.icons.chat" },
  { value: "flag", labelKey: "templateEditor.icons.flag" },
  { value: "user", labelKey: "templateEditor.icons.user" },
  { value: "link", labelKey: "templateEditor.icons.link" },
  { value: "github", labelKey: "templateEditor.icons.github" },
  { value: "linkedin", labelKey: "templateEditor.icons.linkedin" },
  { value: "mail", labelKey: "templateEditor.icons.mail" },
  { value: "phone", labelKey: "templateEditor.icons.phone" },
  { value: "location", labelKey: "templateEditor.icons.location" },
];

function localize(
  t: TFunction,
  options: { value: string; labelKey: string }[]
): { value: string; label: string }[] {
  return options.map((option) => ({ value: option.value, label: t(option.labelKey) }));
}

function iconValue(value: unknown): string {
  if (value == null) return "default";
  const raw = String(value);
  return raw === "" ? "none" : raw;
}

function IconField({
  icon,
  onUpdate,
  t,
  testId,
}: {
  icon: unknown;
  onUpdate: (patch: Record<string, unknown>) => void;
  t: TFunction;
  testId?: string;
}) {
  const options: VisualSelectOption[] = [
    { value: "default", label: t("cvBuilder.config.templateDefault") },
    { value: "none", label: t("common.none") },
    ...ICON_OPTIONS.map((option) => {
      const Icon = headingIconOf(option.value);
      return {
        value: option.value,
        label: t(option.labelKey),
        icon: Icon ? <Icon className="h-4 w-4" /> : undefined,
      };
    }),
  ];
  return (
    <VisualSelectField
      label={t("cvBuilder.config.headingIcon")}
      value={iconValue(icon)}
      options={options}
      onChange={(next) =>
        onUpdate({ icon: next === "default" ? null : next === "none" ? "" : next })
      }
      testId={testId}
    />
  );
}

function optionLabel(
  t: TFunction,
  options: { value: string; labelKey: string }[],
  value: unknown,
  fallbackKey: string
): string {
  const match = options.find((option) => option.value === String(value));
  return match ? t(match.labelKey) : t(fallbackKey);
}

export function summaryFor(block: CvBlock, t: TFunction): string | null {
  const props = (block.props ?? {}) as Record<string, unknown>;
  switch (block.kind) {
    case "items": {
      const parts = [
        optionLabel(t, ITEM_SOURCE_OPTIONS, props.source_key ?? "experience", "templateEditor.item_sources.items"),
        String(props.style ?? "list") === "timeline"
          ? t("cvBuilder.config.styleTimeline")
          : t("cvBuilder.config.styleList"),
        optionLabel(t, DATE_FORMAT_OPTIONS, props.date_format ?? "mon_yyyy", "templateEditor.date_formats.mon_yyyy"),
        t("cvBuilder.config.maxItemsShort", { n: asNumber(props.max_items, 10) }),
      ];
      return parts.join(" · ");
    }
    case "skills": {
      const parts = [
        optionLabel(t, SKILLS_DISPLAY_OPTIONS, props.display ?? "chips", "templateEditor.skills_display.chips"),
        t("cvBuilder.config.maxItemsShort", { n: asNumber(props.max_items, 18) }),
      ];
      if (isOn(props.show_levels)) parts.push(t("cvBuilder.config.levels"));
      return parts.join(" · ");
    }
    case "languages": {
      const parts = [
        String(props.display ?? "chips") === "list"
          ? t("cvBuilder.config.styleLines")
          : t("cvBuilder.config.styleChips"),
      ];
      if (isOn(props.show_cefr)) parts.push(t("cvBuilder.config.cefr"));
      if (isOn(props.show_proficiency)) parts.push(t("cvBuilder.config.certificate"));
      return parts.join(" · ");
    }
    case "summary":
      return t("cvBuilder.config.maxCharactersShort", { n: asNumber(props.max_chars, 600) });
    case "synth_items": {
      const selected = Array.isArray(props.selected) ? props.selected.length : 0;
      const parts = [
        selected > 0
          ? t("cvBuilder.config.variantCount", { count: selected })
          : t("cvBuilder.config.allVariants"),
        t("cvBuilder.config.maxItemsShort", { n: asNumber(props.max_items, 6) }),
      ];
      if (isOn(props.show_source_chips)) parts.push(t("cvBuilder.config.sourceChips"));
      return parts.join(" · ");
    }
    case "achievements": {
      const kinds = Array.isArray(props.kinds)
        ? (props.kinds as string[])
        : ACHIEVEMENT_KIND_OPTIONS.map((option) => option.value);
      if (kinds.length === ACHIEVEMENT_KIND_OPTIONS.length) return t("cvBuilder.config.allTypes");
      return kinds
        .map((kind) => optionLabel(t, ACHIEVEMENT_KIND_OPTIONS, kind, kind))
        .join(" · ");
    }
    case "interests":
      return t("cvBuilder.config.maxItemsShort", { n: asNumber(props.max_items, 6) });
    case "spacer":
      return t("cvBuilder.config.millimetres", { n: asNumber(props.height_mm, 4) });
    case "custom_text": {
      const text = String(props.text ?? "")
        .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
        .replace(/[*_`>#]/g, "")
        .trim();
      if (!text) return null;
      return text.split("\n")[0];
    }
    case "header": {
      const parts: string[] = [];
      if (isOn(props.show_links)) parts.push(t("cvBuilder.config.contactLinks"));
      if (isOn(props.show_location)) parts.push(t("cvBuilder.config.location"));
      return parts.length > 0 ? parts.join(" · ") : null;
    }
    default:
      return null;
  }
}

function FieldGroup({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="space-y-2">
      <p className="text-[10px] font-semibold text-[var(--as-muted-fg)]">
        {label}
      </p>
      {children}
    </div>
  );
}

interface SummaryEditContext {
  index: number;
  text: string;
  fallback: string;
  /** A pinned saved version owns the summary; the textarea waits. */
  pinned?: boolean;
  onDetach?: () => void;
  onChange?: (text: string) => void;
}

const DATE_SAMPLES: Record<string, string> = {
  mon_yyyy: "Jun 2024",
  eu: "06/2024",
  year: "2024",
  iso: "2024-06",
};

function SkillDisplaySample({ value }: { value: string }) {
  const pill = "rounded-full border border-[var(--as-border)] bg-[var(--as-surface)]";
  const line = "h-1.5 rounded-full bg-[var(--as-border)]";
  return (
    <span aria-hidden className="flex h-5 w-11 flex-col justify-center gap-0.5">
      {value === "chips" && (
        <span className="flex gap-0.5">
          <span className={`${pill} h-2 w-4`} />
          <span className={`${pill} h-2 w-5`} />
        </span>
      )}
      {value === "list" && (
        <>
          <span className={`${line} w-full`} />
          <span className={`${line} w-4/5`} />
        </>
      )}
      {value === "grouped" && (
        <>
          <span className={`${line} w-1/3`} />
          <span className="flex gap-0.5">
            <span className={`${pill} h-2 w-3`} />
            <span className={`${pill} h-2 w-4`} />
          </span>
        </>
      )}
      {value === "bars" && (
        <>
          <span className={`${line} w-full`} />
          <span className={`${line} w-3/5`} />
        </>
      )}
    </span>
  );
}

function configFor(
  block: CvBlock,
  onUpdate: (patch: Record<string, unknown>) => void,
  synthOptions: { id: string; label: string; stale?: boolean }[] = [],
  summary: SummaryEditContext | undefined,
  t: TFunction,
  index: number
): ReactNode {
  const props = block.props ?? {};
  switch (block.kind) {
    case "summary":
      return (
        <>
          <FieldGroup label={t("cvBuilder.config.content")}>
            {summary?.pinned && (
              <div
                className="rounded-lg border border-[var(--as-border)] bg-[var(--as-muted)] p-2 text-xs text-[var(--as-muted-fg)]"
                role="status"
                data-testid={`summary-pinned-${summary.index}`}
              >
                <p>{t("cvBuilder.config.summaryPinned")}</p>
                {summary.onDetach && (
                  <Button
                    variant="outline"
                    size="sm"
                    className="mt-1.5"
                    onClick={summary.onDetach}
                    data-testid={`summary-detach-${summary.index}`}
                  >
                    {t("cvBuilder.config.detachSummary")}
                  </Button>
                )}
              </div>
            )}
            {summary?.onChange && (
              <TextareaField
                label={t("cvBuilder.config.summaryText")}
                value={summary.text}
                onChange={summary.onChange}
                rows={4}
                maxLength={1200}
                counter
                autoGrow
                disabled={Boolean(summary.pinned)}
                placeholder={
                  summary.fallback
                    ? t("cvBuilder.config.summaryPlaceholderFallback", {
                        text: summary.fallback,
                      })
                    : t("cvBuilder.config.summaryPlaceholder")
                }
                hint={t("cvBuilder.config.summaryHint")}
                testId={`summary-text-${summary.index}`}
              />
            )}
            <IconField icon={props.icon} onUpdate={onUpdate} t={t} testId={`heading-icon-${index}`} />
            <StepperRow
              label={t("cvBuilder.config.maxCharacters")}
              value={asNumber(props.max_chars, 600)}
              min={200}
              max={1200}
              step={50}
              onChange={(max_chars) => onUpdate({ max_chars })}
            />
          </FieldGroup>
        </>
      );
    case "items":
      return (
        <>
          <FieldGroup label={t("cvBuilder.config.content")}>
            <IconField icon={props.icon} onUpdate={onUpdate} t={t} testId={`heading-icon-${index}`} />
            <VisualSelectField
              label={t("cvBuilder.config.dataSource")}
              value={String(props.source_key ?? "experience")}
              options={ITEM_SOURCE_OPTIONS.map((option) => {
                const Icon = ITEM_SOURCE_ICONS[option.value];
                return {
                  value: option.value,
                  label: t(option.labelKey),
                  icon: Icon ? <Icon className="h-4 w-4" /> : undefined,
                };
              })}
              onChange={(source_key) => onUpdate({ source_key })}
              testId={`item-source-${index}`}
            />
            {String(props.source_key) === "experience" && (
              <ChipTogglesRow
                label={t("cvBuilder.config.includeKinds")}
                values={Array.isArray(props.kinds) ? (props.kinds as string[]) : []}
                options={EXPERIENCE_KIND_OPTIONS.map((option) => {
                  const Icon = EXPERIENCE_KIND_ICONS[option.value];
                  return {
                    value: option.value,
                    label: t(option.labelKey),
                    icon: Icon ? <Icon className="h-3.5 w-3.5" /> : undefined,
                  };
                })}
                onChange={(kinds) => onUpdate({ kinds })}
              />
            )}
          </FieldGroup>
          <FieldGroup label={t("cvBuilder.config.display")}>
            <SegmentedRow
              label={t("cvBuilder.config.style")}
              value={String(props.style ?? "list")}
              options={[
                { value: "list", label: t("cvBuilder.config.styleList") },
                { value: "timeline", label: t("cvBuilder.config.styleTimeline") },
              ]}
              onChange={(style) => onUpdate({ style })}
            />
            <VisualSelectField
              label={t("cvBuilder.config.dates")}
              value={String(props.date_format ?? "mon_yyyy")}
              options={DATE_FORMAT_OPTIONS.map((option) => ({
                value: option.value,
                label: t(option.labelKey),
                sample: (
                  <span className="text-[10px] tabular-nums">
                    {DATE_SAMPLES[option.value]}
                  </span>
                ),
              }))}
              onChange={(date_format) => onUpdate({ date_format })}
              testId={`date-format-${index}`}
            />
            <SegmentedRow
              label={t("cvBuilder.config.datePosition")}
              value={String(props.date_position ?? "auto")}
              options={localize(t, DATE_POSITION_OPTIONS)}
              onChange={(date_position) => onUpdate({ date_position })}
            />
            <StepperRow
              label={t("cvBuilder.config.maxItems")}
              value={asNumber(props.max_items, 10)}
              min={1}
              max={30}
              onChange={(max_items) => onUpdate({ max_items })}
            />
            <ToggleRow
              label={t("cvBuilder.config.showOrganization")}
              checked={props.show_org !== false}
              onChange={(show_org) => onUpdate({ show_org })}
            />
            <ToggleRow
              label={t("cvBuilder.config.showDescription")}
              checked={props.show_description !== false}
              onChange={(show_description) => onUpdate({ show_description })}
            />
            <ToggleRow
              label={t("cvBuilder.config.showSkills")}
              checked={props.show_skills !== false}
              onChange={(show_skills) => onUpdate({ show_skills })}
            />
            <ToggleRow
              label={t("cvBuilder.config.showAchievements")}
              checked={props.show_achievements !== false}
              onChange={(show_achievements) => onUpdate({ show_achievements })}
            />
            <ToggleRow
              label={t("cvBuilder.config.showLinks")}
              checked={props.show_links === true}
              onChange={(show_links) => onUpdate({ show_links })}
            />
            {String(props.source_key) === "certifications" && (
              <ToggleRow
                label={t("cvBuilder.config.hideProficiency")}
                checked={props.exclude_proficiency === true}
                onChange={(exclude_proficiency) => onUpdate({ exclude_proficiency })}
              />
            )}
          </FieldGroup>
        </>
      );
    case "synth_items":
      return (
        <>
          {synthOptions.length > 0 && (
            <FieldGroup label={t("cvBuilder.config.content")}>
              <ChipTogglesRow
                label={t("cvBuilder.config.limitToVariants")}
                values={Array.isArray(props.selected) ? (props.selected as string[]) : []}
                options={synthOptions.map((entry) => ({
                  value: entry.id,
                  label: entry.stale
                    ? `${entry.label} ${t("cvBuilder.sections.changed")}`
                    : entry.label,
                }))}
                onChange={(selected) => onUpdate({ selected })}
              />
            </FieldGroup>
          )}
          <FieldGroup label={t("cvBuilder.config.display")}>
            <IconField icon={props.icon} onUpdate={onUpdate} t={t} testId={`heading-icon-${index}`} />
            <ToggleRow
              label={t("cvBuilder.config.showSourceChips")}
              checked={props.show_source_chips !== false}
              onChange={(show_source_chips) => onUpdate({ show_source_chips })}
            />
            <StepperRow
              label={t("cvBuilder.config.maxItems")}
              value={asNumber(props.max_items, 6)}
              min={1}
              max={20}
              onChange={(max_items) => onUpdate({ max_items })}
            />
          </FieldGroup>
        </>
      );
    case "skills":
      return (
        <FieldGroup label={t("cvBuilder.config.display")}>
          <IconField icon={props.icon} onUpdate={onUpdate} t={t} testId={`heading-icon-${index}`} />
          <VisualSelectField
            label={t("cvBuilder.config.display")}
            value={String(props.display ?? "chips")}
            options={SKILLS_DISPLAY_OPTIONS.map((option) => ({
              value: option.value,
              label: t(option.labelKey),
              sample: <SkillDisplaySample value={option.value} />,
            }))}
            onChange={(display) => onUpdate({ display })}
            testId={`skills-display-${index}`}
          />
          <ToggleRow
            label={t("cvBuilder.config.showLevels")}
            checked={props.show_levels === true}
            onChange={(show_levels) => onUpdate({ show_levels })}
          />
          <StepperRow
            label={t("cvBuilder.config.maxItems")}
            value={asNumber(props.max_items, 18)}
            min={1}
            max={40}
            onChange={(max_items) => onUpdate({ max_items })}
          />
        </FieldGroup>
      );
    case "languages":
      return (
        <FieldGroup label={t("cvBuilder.config.display")}>
          <IconField icon={props.icon} onUpdate={onUpdate} t={t} testId={`heading-icon-${index}`} />
          <SegmentedRow
            label={t("cvBuilder.config.format")}
            value={String(props.display ?? "chips")}
            options={[
              { value: "chips", label: t("cvBuilder.config.styleChips") },
              { value: "list", label: t("cvBuilder.config.styleLines") },
            ]}
            onChange={(display) => onUpdate({ display })}
          />
          <ToggleRow
            label={t("cvBuilder.config.showCefr")}
            checked={props.show_cefr === true}
            onChange={(show_cefr) => onUpdate({ show_cefr })}
          />
          <ToggleRow
            label={t("cvBuilder.config.latestCertificate")}
            checked={props.show_proficiency === true}
            onChange={(show_proficiency) => onUpdate({ show_proficiency })}
          />
        </FieldGroup>
      );
    case "achievements": {
      const kinds = Array.isArray(props.kinds)
        ? (props.kinds as string[])
        : ACHIEVEMENT_KIND_OPTIONS.map((option) => option.value);
      return (
        <FieldGroup label={t("cvBuilder.config.types")}>
          <IconField icon={props.icon} onUpdate={onUpdate} t={t} testId={`heading-icon-${index}`} />
          <ChipTogglesRow
            label={t("cvBuilder.config.types")}
            values={kinds}
            options={ACHIEVEMENT_KIND_OPTIONS.map((option) => {
              const Icon = ACHIEVEMENT_KIND_ICONS[option.value];
              return {
                value: option.value,
                label: t(option.labelKey),
                icon: Icon ? <Icon className="h-3.5 w-3.5" /> : undefined,
              };
            })}
            onChange={(kinds) => onUpdate({ kinds })}
          />
        </FieldGroup>
      );
    }
    case "interests":
      return (
        <FieldGroup label={t("cvBuilder.config.display")}>
          <IconField icon={props.icon} onUpdate={onUpdate} t={t} testId={`heading-icon-${index}`} />
          <StepperRow
            label={t("cvBuilder.config.maxItems")}
            value={asNumber(props.max_items, 6)}
            min={1}
            max={20}
            onChange={(max_items) => onUpdate({ max_items })}
          />
        </FieldGroup>
      );
    case "spacer":
      return (
        <FieldGroup label={t("cvBuilder.config.size")}>
          <StepperRow
            label={t("cvBuilder.config.height")}
            value={asNumber(props.height_mm, 4)}
            min={2}
            max={20}
            onChange={(height_mm) => onUpdate({ height_mm })}
            suffix="mm"
          />
        </FieldGroup>
      );
    case "qr":
      return (
        <FieldGroup label={t("cvBuilder.config.display")}>
          <SegmentedRow
            label={t("cvBuilder.config.link")}
            value={String(props.link_kind ?? "web")}
            options={[
              { value: "web", label: t("cvBuilder.config.website") },
              { value: "github", label: "GitHub" },
              { value: "linkedin", label: "LinkedIn" },
            ]}
            onChange={(link_kind) => onUpdate({ link_kind })}
          />
          <StepperRow
            label={t("cvBuilder.config.size")}
            value={asNumber(props.size_mm, 24)}
            min={10}
            max={40}
            onChange={(size_mm) => onUpdate({ size_mm })}
            suffix="mm"
          />
        </FieldGroup>
      );
    case "header":
      return (
        <FieldGroup label={t("cvBuilder.config.display")}>
          <ToggleRow
            label={t("cvBuilder.config.showContactLinks")}
            checked={props.show_links === true}
            onChange={(show_links) => onUpdate({ show_links })}
          />
          <ToggleRow
            label={t("cvBuilder.config.showLocation")}
            checked={props.show_location === true}
            onChange={(show_location) => onUpdate({ show_location })}
          />
        </FieldGroup>
      );
    default:
      return (
        <p className="text-xs text-[var(--as-muted-fg)]">
          {t("cvBuilder.config.nothingToConfigure")}
        </p>
      );
  }
}

export interface SectionsPanelProps {
  blocks: CvBlock[];
  areas?: CvArea[];
  /** Every profile skill (the Skills manager lists selectable rows). */
  skills?: ItemListRow[];
  /** Context-included skill ids. */
  includedSkillIds?: Set<string>;
  /** Profile sources, used for the suggested-section row. */
  sources?: CvContextSourceOut[];
  itemOptions?: Record<string, { id: string; label: string; detail?: string; stale?: boolean }[]>;
  synthOptions?: { id: string; label: string; stale?: boolean }[];
  /** The CV's working-content field patches (summary text editor). */
  overrides?: Record<string, CvOverridePatch>;
  onUpdateOverride?: (ref: string, field: string, value: string) => void;
  /** Profile-derived summary text (placeholder when no override typed). */
  summaryFallback?: string;
  /** A pinned saved version owns the summary (plan 229 pin slot). */
  summaryPinned?: boolean;
  onDetachSummary?: () => void;
  onAddBlock: (
    kind: string,
    area?: CvAreaId,
    propsOverride?: Record<string, unknown>
  ) => void;
  onMoveBlock: (index: number, delta: number) => void;
  onAssignArea?: (index: number, area: CvAreaId) => void;
  onDuplicateBlock: (index: number) => void;
  onRemoveBlock: (index: number) => void;
  onUpdateBlockProps: (index: number, patch: Record<string, unknown>) => void;
  onSetBlockHidden: (index: number, hidden: boolean) => void;
  /** Remove an item from this CV (context exclude). */
  onRemoveItem?: (sourceKey: string, itemId: string) => void;
  /** Open the one item drawer. */
  onEditItem?: (sourceKey: string, itemId: string, maxBullets?: number) => void;
  /** Surgical per-item context toggle (Skills manager). */
  onToggleItem?: (sourceKey: string, itemId: string, included: boolean) => void;
  dragIndexRef: { current: number | null };
  onDragReorder: (target: number) => void;
}

const actionButton =
  "relative flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded text-[var(--as-muted-fg)] transition-colors after:absolute after:-inset-1.5 after:content-[''] hover:bg-[var(--as-muted)] hover:text-[var(--as-fg)]";

function SectionCard({
  block,
  index,
  first,
  last,
  dragging,
  dropTarget,
  open,
  onToggle,
  onDragStart,
  onDragOver,
  onDrop,
  onDragEnd,
  onMoveBlock,
  onDuplicateBlock,
  onRemoveBlock,
  onUpdateBlockProps,
  onSetBlockHidden,
  skills = [],
  includedSkillIds = new Set(),
  itemOptions = [],
  synthOptions = [],
  summaryEdit,
  onRemoveItem,
  onEditItem,
  onToggleItem,
}: {
  block: CvBlock;
  index: number;
  first: boolean;
  last: boolean;
  dragging: boolean;
  dropTarget: boolean;
  open: boolean;
  onToggle: () => void;
  onDragStart: (event: React.DragEvent<HTMLElement>) => void;
  onDragOver: (event: React.DragEvent<HTMLElement>) => void;
  onDrop: (event: React.DragEvent<HTMLElement>) => void;
  onDragEnd: () => void;
  onMoveBlock: (index: number, delta: number) => void;
  onDuplicateBlock: (index: number) => void;
  onRemoveBlock: (index: number) => void;
  onUpdateBlockProps: (index: number, patch: Record<string, unknown>) => void;
  onSetBlockHidden: (index: number, hidden: boolean) => void;
  skills?: ItemListRow[];
  includedSkillIds?: Set<string>;
  itemOptions?: ItemListRow[];
  synthOptions?: { id: string; label: string; stale?: boolean }[];
  summaryEdit?: SummaryEditContext;
  onRemoveItem?: (sourceKey: string, itemId: string) => void;
  onEditItem?: (sourceKey: string, itemId: string, maxBullets?: number) => void;
  onToggleItem?: (sourceKey: string, itemId: string, included: boolean) => void;
}) {
  const { t } = useTranslation();
  const Icon = blockIconOf(block.kind);
  const isCustomText = block.kind === "custom_text";
  const hasConfig = !isCustomText;
  const hidden = block.hidden === true;
  const titled = blockHasTitle(block.kind) || "title" in (block.props ?? {});
  const labelKey = blockLabelOf(block.kind);
  const fallbackTitle = String(block.props?.title ?? t(labelKey, { defaultValue: labelKey }));

  let summary: string | null = null;
  if (hidden) {
    summary = t("cvBuilder.sections.hidden");
  } else if (block.kind === "summary" && summaryEdit?.text.trim()) {
    summary = summaryEdit.text.trim();
  } else {
    summary = summaryFor(block, t);
  }

  const itemSource = String(block.props?.source_key ?? "");
  const itemOrder = Array.isArray(block.props?.order)
    ? (block.props?.order as string[])
    : [];
  const skillOrder = Array.isArray(block.props?.order)
    ? (block.props?.order as string[])
    : [];
  const skillSubset = Array.isArray(block.props?.selected)
    ? (block.props?.selected as string[])
    : [];

  return (
    <li
      draggable
      data-group-card
      onDragStart={onDragStart}
      onDragEnd={onDragEnd}
      onDragOver={onDragOver}
      onDrop={onDrop}
      className={`group rounded-xl bg-[var(--as-surface)] transition-colors ${
        dropTarget ? "cv-drop-slot" : ""
      } ${dragging ? "opacity-40" : ""} ${
        hidden ? "border border-dashed border-[var(--as-border)] opacity-60" : ""
      }`}
      data-testid={`section-card-${index}`}
    >
      <div className="flex items-center gap-0.5 px-1 py-1">
        <span
          draggable
          role="button"
          tabIndex={0}
          onKeyDown={(event) => {
            if (event.key === "ArrowUp") {
              event.preventDefault();
              onMoveBlock(index, -1);
            }
            if (event.key === "ArrowDown") {
              event.preventDefault();
              onMoveBlock(index, 1);
            }
          }}
          className={`flex shrink-0 cursor-grab items-center rounded px-0.5 py-1 text-[var(--as-muted-fg)] transition-colors hover:bg-[var(--as-muted)] hover:text-[var(--as-fg)] focus-visible:outline focus-visible:outline-[var(--as-accent)] ${
            dragging ? "cursor-grabbing" : ""
          }`}
          aria-label={t("cvBuilder.config.dragAria")}
          title={t("cvBuilder.config.dragTitle")}
          data-testid={`section-handle-${index}`}
        >
          <GripVertical className="h-3.5 w-3.5" aria-hidden />
        </span>
        <span
          aria-hidden
          className="flex h-5 w-5 shrink-0 items-center justify-center rounded bg-[color-mix(in_srgb,var(--as-accent)_12%,transparent)]"
        >
          <Icon className="h-3 w-3 text-[var(--as-accent)]" />
        </span>
        {titled ? (
          <input
            aria-label={t("cvBuilder.config.sectionTitleAria")}
            className="min-w-0 flex-1 rounded border border-transparent bg-transparent px-0.5 py-0.5 text-sm font-medium outline-none transition-colors placeholder:text-[var(--as-muted-fg)] hover:border-[var(--as-border)] focus:border-[var(--as-accent)]"
            value={String(block.props?.title ?? "")}
            placeholder={t(labelKey, { defaultValue: labelKey })}
            onChange={(event) => onUpdateBlockProps(index, { title: event.target.value })}
          />
        ) : (
          <span
            className="min-w-0 flex-1 truncate px-0.5 text-sm font-medium"
            title={fallbackTitle}
          >
            {fallbackTitle}
          </span>
        )}
        <button
          type="button"
          aria-pressed={hidden}
          aria-label={hidden ? t("cvBuilder.config.showSection") : t("cvBuilder.config.hideSection")}
          title={hidden ? t("cvBuilder.config.showSection") : t("cvBuilder.config.hideSection")}
          data-testid={`section-hide-${index}`}
          onClick={() => onSetBlockHidden(index, !hidden)}
          className={`${actionButton} ${hidden ? "text-[var(--as-accent)]" : ""}`}
        >
          {hidden ? (
            <EyeOff className="h-3.5 w-3.5" aria-hidden />
          ) : (
            <Eye className="h-3.5 w-3.5" aria-hidden />
          )}
        </button>
        <Menu>
          <MenuTrigger asChild>
            <button
              type="button"
              aria-label={t("cvBuilder.config.sectionActionsAria")}
              title={t("cvBuilder.config.moreActions")}
              data-testid={`section-menu-${index}`}
              className={actionButton}
            >
              <MoreHorizontal className="h-3.5 w-3.5" aria-hidden />
            </button>
          </MenuTrigger>
          <MenuContent align="end" className="w-40">
            <MenuItem
              data-testid={`section-move-up-${index}`}
              disabled={first}
              onSelect={() => onMoveBlock(index, -1)}
            >
              <ArrowUp className="mr-2 h-3.5 w-3.5" aria-hidden />
              {t("cvBuilder.config.moveUp")}
            </MenuItem>
            <MenuItem
              data-testid={`section-move-down-${index}`}
              disabled={last}
              onSelect={() => onMoveBlock(index, 1)}
            >
              <ArrowDown className="mr-2 h-3.5 w-3.5" aria-hidden />
              {t("cvBuilder.config.moveDown")}
            </MenuItem>
            <MenuSeparator />
            <MenuItem
              data-testid={`section-duplicate-${index}`}
              onSelect={() => onDuplicateBlock(index)}
            >
              <Copy className="mr-2 h-3.5 w-3.5" aria-hidden />
              {t("cvBuilder.config.duplicate")}
            </MenuItem>
            <MenuSeparator />
            <MenuItem
              data-testid={`section-remove-${index}`}
              className="text-red-600 focus:bg-[var(--as-muted)] focus:text-red-700"
              onSelect={() => onRemoveBlock(index)}
            >
              <Trash2 className="mr-2 h-3.5 w-3.5" aria-hidden />
              {t("cvBuilder.config.remove")}
            </MenuItem>
          </MenuContent>
        </Menu>
        {isCustomText ? (
          <CustomTextToggle open={open} onToggle={onToggle} />
        ) : (
          hasConfig && (
            <button
              type="button"
              aria-expanded={open}
              aria-label={
                open
                  ? t("cvBuilder.config.collapse")
                  : t("cvBuilder.config.configure")
              }
              title={open ? t("cvBuilder.config.collapse") : t("cvBuilder.config.configure")}
              data-testid={`configure-section-${index}`}
              onClick={onToggle}
              className={`${actionButton} ${
                open ? "bg-[var(--as-muted)] text-[var(--as-fg)]" : ""
              }`}
            >
              {open ? (
                <ChevronDown className="h-3.5 w-3.5" aria-hidden />
              ) : (
                <Settings2 className="h-3.5 w-3.5" aria-hidden />
              )}
            </button>
          )
        )}
      </div>

      {summary && (
        <p
          className="truncate px-2 pb-1.5 text-[11px] leading-tight text-[var(--as-muted-fg)]"
          title={summary}
          data-testid={`section-summary-${index}`}
        >
          {summary}
        </p>
      )}

      {block.kind === "items" && itemOptions.length > 0 && onRemoveItem && (
        <div className="px-2 pb-2" data-testid={`section-items-${index}`}>
          <ItemListEditor
            rows={itemOptions}
            order={itemOrder}
            onReorder={(order) => onUpdateBlockProps(index, { order })}
            onRemove={(id) => onRemoveItem(itemSource, id)}
            onEdit={
              onEditItem
                ? (id) =>
                    onEditItem(
                      itemSource,
                      id,
                      asNumber(block.props?.max_bullets, 8)
                    )
                : undefined
            }
            testIdPrefix={`section-item-${index}`}
            ariaLabel={t("cvBuilder.sections.itemsAria", { name: fallbackTitle })}
          />
        </div>
      )}
      {block.kind === "items" && itemOptions.length === 0 && (
        <p
          className="px-2 pb-2 text-[11px] text-[var(--as-muted-fg)]"
          data-testid={`section-empty-items-${index}`}
        >
          {t("cvBuilder.sections.noItemsIncluded")}
        </p>
      )}

      {block.kind === "skills" && onToggleItem && (
        <div className="px-2 pb-2" data-testid={`section-skills-${index}`}>
          <SkillsManager
            skills={skills}
            included={includedSkillIds}
            order={skillOrder}
            selectedSubset={skillSubset}
            maxItems={asNumber(block.props?.max_items, 18)}
            onToggle={(id, included) => onToggleItem("skills", id, included)}
            onReorder={(order) => onUpdateBlockProps(index, { order })}
            onClearSubset={() => onUpdateBlockProps(index, { selected: [] })}
          />
        </div>
      )}

      {isCustomText && open && (
        <div className="cv-collapse mt-1.5" data-open="true">
          <div>
            <CustomTextEditor
              value={String(block.props?.text ?? "")}
              onChange={(text) => onUpdateBlockProps(index, { text })}
            />
          </div>
        </div>
      )}
      {hasConfig && open && (
        <div className="cv-collapse mt-1.5" data-open="true">
          <div className="space-y-3 border-t border-[var(--as-border)] px-2 pt-2 pb-2">
            {configFor(
              block,
              (patch) => onUpdateBlockProps(index, patch),
              synthOptions,
              summaryEdit,
              t,
              index
            )}
            {block.kind !== "header" && block.kind !== "spacer" && (
              <FieldGroup label={t("cvBuilder.config.container")}>
                <ContainerEditor
                  box={(block.props?.container ?? {}) as Record<string, unknown>}
                  fallbackBackground="#ffffff"
                  fallbackBorder="#e5e7eb"
                  onChange={(patch) => onUpdateBlockProps(index, patch)}
                  testId={`container-${index}`}
                />
              </FieldGroup>
            )}
          </div>
        </div>
      )}
    </li>
  );
}

const SUGGESTED_SOURCES: {
  key: string;
  kind: string;
}[] = [
  { key: "projects", kind: "items" },
  { key: "volunteer", kind: "items" },
  { key: "education", kind: "items" },
  { key: "achievements", kind: "achievements" },
  { key: "interests", kind: "interests" },
];

function SuggestedSections({
  sources,
  blocks,
  onAddBlock,
}: {
  sources: CvContextSourceOut[];
  blocks: CvBlock[];
  onAddBlock: (
    kind: string,
    area?: CvAreaId,
    propsOverride?: Record<string, unknown>
  ) => void;
}) {
  const { t } = useTranslation();
  const suggestions = SUGGESTED_SOURCES.flatMap((entry) => {
    const source = sources.find((item) => item.key === entry.key);
    if (!source || (source.items ?? []).length === 0) return [];
    const present = blocks.some((block) => {
      if (entry.kind !== "items") return block.kind === entry.kind;
      return (
        block.kind === "items" &&
        String(block.props?.source_key ?? "experience") === entry.key
      );
    });
    if (present) return [];
    return [{ ...entry, source, count: (source.items ?? []).length }];
  });
  if (suggestions.length === 0) return null;
  return (
    <div className="space-y-1" data-testid="section-suggestions">
      <p className="px-0.5 text-[10px] font-semibold uppercase tracking-wide text-[var(--as-muted-fg)]">
        {t("cvBuilder.sections.suggested")}
      </p>
      <div className="flex flex-wrap gap-1">
        {suggestions.map((entry) => (
          <button
            key={entry.key}
            type="button"
            onClick={() =>
              onAddBlock(
                entry.kind,
                undefined,
                entry.kind === "items"
                  ? { source_key: entry.key, title: entry.source.label }
                  : { title: entry.source.label }
              )
            }
            data-testid={`suggest-${entry.key}`}
            className="flex min-h-11 cursor-pointer items-center gap-1.5 rounded-lg border border-dashed border-[var(--as-border)] bg-[var(--as-surface)] px-2 py-1 text-left text-xs transition-colors hover:border-[var(--as-accent)] hover:text-[var(--as-fg)]"
          >
            <Plus className="h-3.5 w-3.5 shrink-0 text-[var(--as-accent)]" aria-hidden />
            <span className="min-w-0">
              <span className="block truncate font-medium">
                {t("cvBuilder.sections.suggestAdd", { name: entry.source.label })}
              </span>
              <span className="block text-[10px] text-[var(--as-muted-fg)]">
                {t("cvBuilder.sections.suggestCount", { count: entry.count })}
              </span>
            </span>
          </button>
        ))}
      </div>
    </div>
  );
}

export function SectionsPanel({
  blocks,
  areas = areasForDesign(null),
  skills = [],
  includedSkillIds = new Set(),
  sources = [],
  itemOptions = {},
  synthOptions = [],
  overrides = {},
  onUpdateOverride,
  summaryFallback = "",
  summaryPinned = false,
  onDetachSummary,
  onAddBlock,
  onMoveBlock,
  onAssignArea,
  onDuplicateBlock,
  onRemoveBlock,
  onUpdateBlockProps,
  onSetBlockHidden,
  onRemoveItem,
  onEditItem,
  onToggleItem,
  dragIndexRef,
  onDragReorder,
}: SectionsPanelProps) {
  const { t } = useTranslation();
  const [dragOverIndex, setDragOverIndex] = useState<number | null>(null);
  const [dragOverArea, setDragOverArea] = useState<CvAreaId | null>(null);
  const [openIndex, setOpenIndex] = useState<number | null>(null);
  const [draggingIndex, setDraggingIndex] = useState<number | null>(null);
  const ghostRef = useRef<HTMLElement | null>(null);
  const grouped = areas.length > 1 && Boolean(onAssignArea);

  const handleDragStart = (event: React.DragEvent<HTMLElement>, index: number) => {
    dragIndexRef.current = index;
    setDraggingIndex(index);
    const transfer = event.dataTransfer;
    if (!transfer) return;
    transfer.effectAllowed = "move";
    transfer.setData("text/plain", t("cvBuilder.config.sectionDrag"));
    try {
      const card = event.currentTarget;
      const ghost = makeDragGhost(card, 320);
      document.body.appendChild(ghost);
      ghostRef.current = ghost;
      const rect = card.getBoundingClientRect();
      transfer.setDragImage(
        ghost,
        Math.max(16, Math.min(event.clientX - rect.left, rect.width - 16)),
        Math.max(12, Math.min(event.clientY - rect.top, rect.height - 12))
      );
    } catch {
      ghostRef.current?.remove();
      ghostRef.current = null;
    }
  };

  const handleDragEnd = () => {
    setDraggingIndex(null);
    dragIndexRef.current = null;
    ghostRef.current?.remove();
    ghostRef.current = null;
    setDragOverIndex(null);
    setDragOverArea(null);
  };

  const dropOnCard = (index: number) => {
    const from = dragIndexRef.current;
    if (from === null) return;
    if (grouped && areaOf(blocks[from]) !== areaOf(blocks[index])) {
      onAssignArea?.(from, areaOf(blocks[index]));
    } else {
      onDragReorder(index);
    }
    handleDragEnd();
  };

  const card = (block: CvBlock, index: number) => (
    <SectionCard
      key={`${block.kind}-${index}`}
      block={block}
      index={index}
      first={index === 0}
      last={index === blocks.length - 1}
      dragging={draggingIndex === index}
      dropTarget={dragOverIndex === index}
      open={openIndex === index}
      onToggle={() => setOpenIndex((current) => (current === index ? null : index))}
      onDragStart={(event) => handleDragStart(event, index)}
      onDragOver={(event) => {
        event.preventDefault();
        setDragOverIndex(index);
      }}
      onDrop={(event) => {
        event.preventDefault();
        dropOnCard(index);
      }}
      onDragEnd={handleDragEnd}
      onMoveBlock={onMoveBlock}
      onDuplicateBlock={onDuplicateBlock}
      onRemoveBlock={onRemoveBlock}
      onUpdateBlockProps={onUpdateBlockProps}
      onSetBlockHidden={onSetBlockHidden}
      skills={skills}
      includedSkillIds={includedSkillIds}
      itemOptions={
        block.kind === "items" ? itemOptions[String(block.props?.source_key ?? "")] ?? [] : []
      }
      synthOptions={block.kind === "synth_items" ? synthOptions : []}
      onRemoveItem={onRemoveItem}
      onEditItem={onEditItem}
      onToggleItem={onToggleItem}
      summaryEdit={
        block.kind === "summary"
          ? {
              index,
              text: String(overrides["summary:summary"]?.summary ?? ""),
              fallback: summaryFallback,
              pinned: summaryPinned,
              onDetach: onDetachSummary,
              onChange: onUpdateOverride
                ? (text) => onUpdateOverride("summary:summary", "summary", text)
                : undefined,
            }
          : undefined
      }
    />
  );

  if (grouped) {
    return (
      <div className="space-y-3" data-testid="sections-list">
        <div
          className="sticky top-0 z-10 -mx-0.5 space-y-2 bg-[var(--as-muted)] px-0.5 pb-1"
          data-testid="sections-add-top"
        >
          <BlockTypePicker onAdd={onAddBlock} areas={areas} />
          <SuggestedSections
            sources={sources}
            blocks={blocks}
            onAddBlock={onAddBlock}
          />
        </div>
        {areas.map((area) => {
          const indexes = blocks
            .map((block, index) => (areaOf(block) === area.id ? index : -1))
            .filter((index) => index !== -1);
          return (
            <section
              key={area.id}
              onDragOver={(event) => {
                event.preventDefault();
                setDragOverArea(area.id);
              }}
              onDragLeave={() => setDragOverArea((current) => (current === area.id ? null : current))}
              onDrop={(event) => {
                event.preventDefault();
                const from = dragIndexRef.current;
                if (from === null) return;
                if (areaOf(blocks[from]) !== area.id) onAssignArea?.(from, area.id);
                setDragOverArea(null);
                handleDragEnd();
              }}
              data-testid={`area-group-${area.id}`}
              className={`rounded-xl border border-transparent transition-colors ${
                dragOverArea === area.id
                  ? "border-dashed border-[var(--as-accent)] bg-[color-mix(in_srgb,var(--as-accent)_6%,transparent)]"
                  : ""
              }`}
            >
              <div className="flex items-center gap-1.5 border-b border-[var(--as-border)] px-2 py-1.5">
                <Columns2 className="h-3.5 w-3.5 shrink-0 text-[var(--as-accent)]" aria-hidden />
                <span className="text-[11px] font-semibold text-[var(--as-muted-fg)]">
                  {t(area.labelKey)}
                </span>
                <span
                  className="rounded-full bg-[var(--as-muted)] px-1.5 text-[10px] font-medium tabular-nums text-[var(--as-muted-fg)]"
                  data-testid={`area-count-${area.id}`}
                >
                  {indexes.length}
                </span>
                <span className="flex-1" />
                <BlockTypePicker
                  onAdd={onAddBlock}
                  areas={areas}
                  presetArea={area.id}
                  testId={`add-section-${area.id}`}
                  iconOnly
                />
              </div>
              <div className="space-y-1.5 p-1.5">
                {indexes.length === 0 ? (
                  <p
                    className="rounded-lg border border-dashed border-[var(--as-border)] px-2 py-2.5 text-center text-[11px] text-[var(--as-muted-fg)]"
                    data-testid={`area-empty-${area.id}`}
                  >
                    {t("cvBuilder.config.dropHere")}
                  </p>
                ) : (
                  indexes.map((index) => card(blocks[index], index))
                )}
              </div>
            </section>
          );
        })}
      </div>
    );
  }

  return (
    <div className="space-y-2">
      <div
        className="sticky top-0 z-10 -mx-0.5 space-y-2 bg-[var(--as-muted)] px-0.5 pb-1"
        data-testid="sections-add-top"
      >
        <BlockTypePicker onAdd={onAddBlock} />
        <SuggestedSections
          sources={sources}
          blocks={blocks}
          onAddBlock={onAddBlock}
        />
      </div>
      <ul className="space-y-1.5" data-testid="sections-list">
        {blocks.map((block, index) => card(block, index))}
      </ul>
      {blocks.length === 0 && (
        <p className="text-xs text-[var(--as-muted-fg)]">
          {t("cvBuilder.config.empty")}
        </p>
      )}
    </div>
  );
}
