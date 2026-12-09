import { useTranslation } from "react-i18next";
import { Sparkles } from "lucide-react";
import { Button } from "@/components/ui";
import { ItemListEditor, type ItemListRow } from "@/features/cv/components/cv/ItemListEditor";

export const SKILLS_ORDER_CAP = 200;
export const SKILLS_MAX_ITEMS = 40;

export interface SkillsManagerProps {
  /** Every selectable profile skill (category in `detail`). */
  skills: ItemListRow[];
  /** Context-included skill ids on this CV. */
  included: Set<string>;
  /** `SkillsProps.order` (print order). */
  order: string[];
  /** `SkillsProps.selected` — a non-empty array is an AI relevance subset. */
  selectedSubset: string[];
  maxItems: number;
  onToggle: (id: string, included: boolean) => void;
  onReorder: (order: string[]) => void;
  onClearSubset: () => void;
}

/**
 * Plan 230 U3 — the Skills section card is the single place to choose and
 * order skills. Every toggle goes through the caller's per-item context
 * helper (`mode="all"|"none"|"custom"` transitions live server-side), so a
 * skill uncheck survives a later Context toggle and never rewrites the
 * whole selection.
 */
export function SkillsManager({
  skills,
  included,
  order,
  selectedSubset,
  maxItems,
  onToggle,
  onReorder,
  onClearSubset,
}: SkillsManagerProps) {
  const { t } = useTranslation();
  const capped = order.slice(0, SKILLS_ORDER_CAP);
  const atCeiling = maxItems >= SKILLS_MAX_ITEMS && skills.length > SKILLS_MAX_ITEMS;

  return (
    <div className="ca-skills-manager min-w-0 space-y-2" data-testid="skills-manager">
      {selectedSubset.length > 0 && (
        <div
          className="flex flex-wrap items-center gap-2 rounded-lg border border-[var(--as-border)] bg-[color-mix(in_srgb,var(--as-accent)_8%,transparent)] p-2 text-xs"
          data-testid="skills-ai-subset-banner"
        >
          <Sparkles className="h-3.5 w-3.5 shrink-0 text-[var(--as-accent)]" aria-hidden />
          <span className="min-w-0 flex-1">{t("cvBuilder.skills.subset")}</span>
          <Button
            variant="outline"
            size="sm"
            onClick={onClearSubset}
            data-testid="skills-manage-all"
          >
            {t("cvBuilder.skills.manageAll")}
          </Button>
        </div>
      )}
      <ItemListEditor
        rows={skills}
        order={capped}
        onReorder={(next) => onReorder(next.slice(0, SKILLS_ORDER_CAP))}
        checked={included}
        onCheckedChange={(id, next) => onToggle(id, next)}
        checkboxLabel={(row) =>
          t("cvBuilder.skills.include", { name: row.label })
        }
        groupBy={(row) => row.detail}
        testIdPrefix="skills"
        ariaLabel={t("cvBuilder.skills.listAria")}
      />
      {atCeiling && (
        <p
          className="rounded-lg border border-amber-300 bg-amber-50 p-2 text-[11px] text-amber-800"
          role="status"
          data-testid="skills-max-hint"
        >
          {t("cvBuilder.skills.maxReached")}
        </p>
      )}
    </div>
  );
}
