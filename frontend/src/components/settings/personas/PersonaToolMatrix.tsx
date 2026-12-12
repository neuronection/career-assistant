import { useMemo } from "react";
import { useTranslation } from "react-i18next";

import {
  ToolAccessMatrix,
  type ToolAccessItem,
  type ToolAccessMatrixLabels,
  type ToolAccessRisk,
} from "@neuronection/assistant-ui/tool-access-matrix";
import type { PersonaToolCatalogEntry } from "@/api/personas";

/** One synthetic always-on row: career's main-chat registry excludes the
 * `load_skill` infrastructure from the catalogue, but the persona editor
 * still has to show that it is bound without a switch (plan 87a §10.4). */
const ALWAYS_ON: ToolAccessItem = {
  key: "load_skill",
  label: "",
  group: "always",
  alwaysOn: true,
};

const GROUP_KEYS: Record<string, string> = {
  data: "personas.editor.toolGroup.data",
  retrieval: "personas.editor.toolGroup.retrieval",
  cv: "personas.editor.toolGroup.cv",
  external: "personas.editor.toolGroup.external",
  action: "personas.editor.toolGroup.action",
  system: "personas.editor.toolGroup.system",
  always: "personas.editor.toolGroup.always",
};

function riskFor(entry: PersonaToolCatalogEntry): ToolAccessRisk {
  if (entry.risk_class === "destructive") return "destructive";
  if (entry.risk_class === "state-changing") return "state-changing";
  if (entry.group === "external") return "external";
  return "read";
}

export interface PersonaToolMatrixProps {
  catalog: PersonaToolCatalogEntry[];
  selected: string[];
  onChange: (selected: string[]) => void;
  disabled?: boolean;
  className?: string;
}

/** Thin app adapter over the library `ToolAccessMatrix`: maps the career
 * tool catalogue (group + risk class + entitlement) into the presentational
 * matrix and adds the always-on infrastructure row. The matrix can only
 * narrow the caller's existing tools; it never grants one. */
export function PersonaToolMatrix({
  catalog,
  selected,
  onChange,
  disabled = false,
  className,
}: PersonaToolMatrixProps) {
  const { t } = useTranslation();

  const items = useMemo<ToolAccessItem[]>(() => {
    const rows: ToolAccessItem[] = catalog.map((entry) => {
      const entitled = entry.entitled;
      const available = entry.available && entitled;
      return {
        key: entry.key,
        label: entry.title,
        group: GROUP_KEYS[entry.group] ? t(GROUP_KEYS[entry.group]!) : entry.group,
        risk: riskFor(entry),
        available,
        reason: !entitled
          ? t("personas.editor.tools.notEntitled")
          : !entry.available
            ? t("personas.editor.tools.unavailable")
            : undefined,
        alwaysOn: entry.always_on,
      };
    });
    if (!rows.some((row) => row.alwaysOn)) {
      rows.push({
        ...ALWAYS_ON,
        label: t("personas.editor.tools.loadSkill"),
        group: t(GROUP_KEYS.always!),
        description: t("personas.editor.tools.alwaysOnReason"),
      });
    }
    return rows;
  }, [catalog, t]);

  const labels = useMemo<Partial<ToolAccessMatrixLabels>>(
    () => ({
      selectGroup: (group) => t("personas.editor.tools.selectGroup", { group }),
      groupCount: (selectedCount, available) =>
        t("personas.editor.tools.groupCount", { selected: selectedCount, available }),
      alwaysAvailable: t("personas.editor.tools.alwaysAvailable"),
      alwaysAvailableReason: t("personas.editor.tools.alwaysOnReason"),
      unavailable: t("personas.editor.tools.notEntitled"),
      requiresApproval: t("personas.editor.tools.requiresApproval"),
      riskRead: t("personas.editor.tools.risk.read"),
      riskExternal: t("personas.editor.tools.risk.external"),
      riskNeedsApproval: t("personas.editor.tools.risk.needsApproval"),
      riskAlwaysApproval: t("personas.editor.tools.risk.alwaysApproval"),
      riskPhi: t("personas.editor.tools.risk.phi"),
      empty: t("personas.editor.tools.empty"),
      staleGroup: t("personas.editor.tools.staleGroup"),
      staleTool: (key) => key,
      staleReason: t("personas.editor.tools.staleReason"),
      remove: t("personas.editor.tools.remove"),
      removeTool: (label) => t("personas.editor.tools.removeTool", { label }),
    }),
    [t],
  );

  return (
    <div aria-disabled={disabled || undefined} className={className}>
      <ToolAccessMatrix
        items={items}
        selected={selected}
        onChange={onChange}
        labels={labels}
      />
    </div>
  );
}
