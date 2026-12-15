import { useId, useMemo } from "react";
import { useTranslation } from "react-i18next";

import { Badge, Button } from "@neuronection/assistant-ui";
import type { PersonaToolCatalogEntry } from "@/api/personas";

export type PersonaToolRuleMode = "inherit" | "allow" | "deny";

export interface PersonaToolRuleDraft {
  tool_key: string;
  mode: PersonaToolRuleMode;
}

/** One synthetic always-on row: career's main-chat registry excludes the
 * `load_skill` infrastructure from the catalogue, but the persona editor
 * still has to show that it is bound without a switch (plan 87a §10.4). */
const ALWAYS_ON_KEY = "load_skill";

const GROUP_KEYS: Record<string, string> = {
  data: "personas.editor.toolGroup.data",
  retrieval: "personas.editor.toolGroup.retrieval",
  cv: "personas.editor.toolGroup.cv",
  external: "personas.editor.toolGroup.external",
  action: "personas.editor.toolGroup.action",
  system: "personas.editor.toolGroup.system",
  always: "personas.editor.toolGroup.always",
};

const MODES: PersonaToolRuleMode[] = ["inherit", "allow", "deny"];

type Risk = "read" | "external" | "state-changing" | "destructive" | "phi";

function riskFor(entry: PersonaToolCatalogEntry): Risk {
  if (entry.risk_class === "destructive") return "destructive";
  if (entry.risk_class === "state-changing") return "state-changing";
  if (entry.group === "external") return "external";
  return "read";
}

function riskVariant(risk: Risk): "secondary" | "outline" | "warning" | "danger" {
  switch (risk) {
    case "read":
      return "secondary";
    case "external":
      return "outline";
    case "state-changing":
      return "warning";
    case "destructive":
      return "danger";
    case "phi":
      return "warning";
  }
}

function riskLabelKey(risk: Risk): string {
  switch (risk) {
    case "read":
      return "personas.editor.tools.risk.read";
    case "external":
      return "personas.editor.tools.risk.external";
    case "state-changing":
      return "personas.editor.tools.risk.needsApproval";
    case "destructive":
      return "personas.editor.tools.risk.alwaysApproval";
    case "phi":
      return "personas.editor.tools.risk.phi";
  }
}

function normalizeMode(value: string): PersonaToolRuleMode {
  return value === "allow" || value === "deny" || value === "inherit"
    ? (value as PersonaToolRuleMode)
    : "inherit";
}

export interface PersonaToolMatrixProps {
  catalog: PersonaToolCatalogEntry[];
  rules: PersonaToolRuleDraft[];
  onChange: (rules: PersonaToolRuleDraft[]) => void;
  disabled?: boolean;
  className?: string;
}

/** Career tool matrix adapter: three explicit rule modes per tool
 * (`inherit`, `allow`, `deny`) so stored rules round-trip unchanged. The
 * matrix can only narrow the caller's existing tools; it never grants one. */
export function PersonaToolMatrix({
  catalog,
  rules,
  onChange,
  disabled = false,
  className,
}: PersonaToolMatrixProps) {
  const { t } = useTranslation();
  const baseId = useId();

  const ruleByKey = useMemo(
    () => new Map(rules.map((row) => [row.tool_key, normalizeMode(row.mode)])),
    [rules],
  );

  const groups = useMemo(() => {
    const map = new Map<string, PersonaToolCatalogEntry[]>();
    for (const entry of catalog) {
      const rows = map.get(entry.group) ?? [];
      rows.push(entry);
      map.set(entry.group, rows);
    }
    if (!catalog.some((entry) => entry.key === ALWAYS_ON_KEY || entry.always_on)) {
      map.set("always", []);
    }
    return [...map.entries()];
  }, [catalog]);

  const catalogKeys = useMemo(
    () => new Set([...catalog.map((entry) => entry.key), ALWAYS_ON_KEY]),
    [catalog],
  );
  const staleRules = useMemo(
    () => rules.filter((rule) => !catalogKeys.has(rule.tool_key)),
    [catalogKeys, rules],
  );

  const setMode = (toolKey: string, mode: PersonaToolRuleMode) => {
    const index = rules.findIndex((rule) => rule.tool_key === toolKey);
    if (index >= 0) {
      const next = [...rules];
      next[index] = { tool_key: toolKey, mode };
      onChange(next);
    } else {
      onChange([...rules, { tool_key: toolKey, mode }]);
    }
  };

  const removeRule = (toolKey: string) => {
    onChange(rules.filter((rule) => rule.tool_key !== toolKey));
  };

  const modeLabel = (mode: PersonaToolRuleMode) =>
    t(`personas.editor.tools.mode.${mode}`);

  const renderModeControl = (label: string, toolKey: string, rowDisabled: boolean) => {
    const current = ruleByKey.get(toolKey) ?? "inherit";
    return (
      <div
        role="radiogroup"
        aria-label={t("personas.editor.tools.modeFor", { label })}
        className="mt-2 flex flex-wrap items-center gap-1"
      >
        {MODES.map((mode) => {
          const id = `${baseId}-${toolKey}-${mode}`;
          return (
            <label
              key={mode}
              htmlFor={id}
              className={`inline-flex min-h-8 cursor-pointer items-center gap-1.5 rounded-[var(--as-radius-sm)] border px-2 text-xs transition-colors max-sm:min-h-11 motion-reduce:transition-none ${
                current === mode
                  ? "border-[var(--as-primary)] bg-[color-mix(in_srgb,var(--as-primary)_10%,var(--as-surface))] text-[var(--as-fg)]"
                  : "border-[var(--as-border)] text-[var(--as-muted-fg)] hover:bg-[var(--as-secondary)]"
              } ${rowDisabled ? "cursor-not-allowed opacity-60" : ""}`}
            >
              <input
                id={id}
                type="radio"
                name={`${baseId}-${toolKey}`}
                value={mode}
                checked={current === mode}
                disabled={rowDisabled}
                onChange={() => setMode(toolKey, mode)}
                className="size-3.5 accent-[var(--as-primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--as-focus-ring)]"
              />
              {modeLabel(mode)}
            </label>
          );
        })}
      </div>
    );
  };

  return (
    <div
      data-as="tool-access-matrix"
      aria-disabled={disabled || undefined}
      className={className}
    >
      <div className="space-y-2">
        {groups.map(([group, entries]) => {
          const hasAlways = group === "always";
          const isAlwaysGroup = !GROUP_KEYS[group];
          const groupLabel = isAlwaysGroup
            ? group
            : t(GROUP_KEYS[group] ?? group);
          const selectable = entries.filter(
            (entry) => !entry.always_on && entry.available && entry.entitled,
          );
          const allowedCount = selectable.filter(
            (entry) => ruleByKey.get(entry.key) === "allow",
          ).length;
          return (
            <fieldset
              key={group}
              data-as="tool-access-group"
              data-group={group}
              className="space-y-1 rounded-[var(--as-radius)] border border-[var(--as-border)] bg-[var(--as-surface)] p-3"
            >
              <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-[var(--as-muted-fg)]">
                {groupLabel}
              </legend>
              {entries.length > 0 ? (
                <p className="border-b border-[var(--as-border)] pb-2 text-xs text-[var(--as-muted-fg)]">
                  {t("personas.editor.tools.groupCount", {
                    selected: String(allowedCount),
                    available: String(selectable.length),
                  })}
                </p>
              ) : null}
              <ul className="divide-y divide-[color-mix(in_srgb,var(--as-border)_55%,transparent)]">
                {entries.map((entry) => {
                  const risk = riskFor(entry);
                  const available = entry.available && entry.entitled;
                  const rowDisabled = disabled || !available;
                  const reason = !available
                    ? !entry.entitled
                      ? t("personas.editor.tools.notEntitled")
                      : t("personas.editor.tools.unavailable")
                    : undefined;
                  return (
                    <li
                      key={entry.key}
                      data-as="tool-access-row"
                      data-tool-key={entry.key}
                      data-state={
                        entry.always_on
                          ? "fixed"
                          : !available
                            ? "unavailable"
                            : ruleByKey.get(entry.key) === "allow"
                              ? "checked"
                              : ruleByKey.get(entry.key) === "deny"
                                ? "denied"
                                : "unchecked"
                      }
                      className="py-2"
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="text-sm font-medium text-[var(--as-fg)]">
                              {entry.title}
                            </span>
                            <Badge variant={riskVariant(risk)}>
                              {t(riskLabelKey(risk))}
                            </Badge>
                            {entry.always_on ? (
                              <Badge variant="outline">
                                {t("personas.editor.tools.alwaysAvailable")}
                              </Badge>
                            ) : null}
                          </div>
                          {reason ? (
                            <p className="mt-0.5 text-xs text-[var(--as-muted-fg)]">
                              {reason}
                            </p>
                          ) : null}
                        </div>
                        {entry.always_on ? (
                          <span
                            className="mt-0.5 flex size-5 shrink-0 items-center justify-center text-[var(--as-muted-fg)]"
                            title={t("personas.editor.tools.alwaysAvailable")}
                          >
                            <span className="sr-only">
                              {t("personas.editor.tools.alwaysAvailable")}
                            </span>
                          </span>
                        ) : null}
                      </div>
                      {!entry.always_on
                        ? renderModeControl(entry.title, entry.key, rowDisabled)
                        : null}
                    </li>
                  );
                })}
                {hasAlways ? (
                  <li
                    data-as="tool-access-row"
                    data-tool-key={ALWAYS_ON_KEY}
                    data-state="fixed"
                    className="py-2"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="text-sm font-medium text-[var(--as-fg)]">
                            {t("personas.editor.tools.loadSkill")}
                          </span>
                          <Badge variant="outline">
                            {t("personas.editor.tools.alwaysAvailable")}
                          </Badge>
                        </div>
                        <p className="mt-0.5 text-xs text-[var(--as-muted-fg)]">
                          {t("personas.editor.tools.alwaysOnReason")}
                        </p>
                      </div>
                    </div>
                  </li>
                ) : null}
              </ul>
            </fieldset>
          );
        })}

        {staleRules.length > 0 ? (
          <fieldset
            data-as="tool-access-group"
            data-group="stale"
            className="space-y-1 rounded-[var(--as-radius)] border border-[var(--as-border)] bg-[var(--as-surface)] p-3"
          >
            <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-[var(--as-muted-fg)]">
              {t("personas.editor.tools.staleGroup")}
            </legend>
            <ul className="divide-y divide-[color-mix(in_srgb,var(--as-border)_55%,transparent)]">
              {staleRules.map((rule) => (
                <li
                  key={rule.tool_key}
                  data-as="tool-access-row"
                  data-tool-key={rule.tool_key}
                  data-state="stale"
                  className="flex items-start justify-between gap-3 py-2"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-sm font-medium text-[var(--as-fg)]">
                        {rule.tool_key}
                      </span>
                      <Badge variant="danger">
                        {t("personas.editor.tools.unavailable")}
                      </Badge>
                    </div>
                    <p className="mt-0.5 text-xs text-[var(--as-muted-fg)]">
                      {t("personas.editor.tools.staleReason")}
                    </p>
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    className="max-sm:min-h-11"
                    disabled={disabled}
                    aria-label={t("personas.editor.tools.removeTool", {
                      label: rule.tool_key,
                    })}
                    onClick={() => removeRule(rule.tool_key)}
                  >
                    {t("personas.editor.tools.remove")}
                  </Button>
                </li>
              ))}
            </ul>
          </fieldset>
        ) : null}

        {catalog.length === 0 && staleRules.length === 0 ? (
          <p className="text-xs text-[var(--as-muted-fg)]">
            {t("personas.editor.tools.empty")}
          </p>
        ) : null}
      </div>
    </div>
  );
}
