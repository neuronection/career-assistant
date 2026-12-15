import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import type { PersonaVersionDiff } from "@/api/personas";

type DiffEntry = Record<string, unknown>;

function identityLabelKey(key: string): string {
  switch (key) {
    case "name":
      return "personas.diff.field.name";
    case "description":
      return "personas.diff.field.description";
    case "icon":
      return "personas.diff.field.icon";
    case "accent":
      return "personas.diff.field.accent";
    case "avatar":
      return "personas.diff.field.avatar";
    case "tags":
      return "personas.diff.field.tags";
    default:
      return key;
  }
}

function tagDigestLabel(entry: unknown): string {
  if (!entry || typeof entry !== "object") return String(entry ?? "");
  const row = entry as Record<string, unknown>;
  const label = typeof row.label === "string" ? row.label : "";
  const icon = typeof row.icon === "string" && row.icon ? ` ${row.icon}` : "";
  const logo = row.image_sha256 ? " (logo)" : "";
  return `${label}${icon}${logo}`.trim() || "—";
}

export function PersonaDiffSections({
  diff,
  promptSlot,
}: {
  diff: PersonaVersionDiff;
  promptSlot?: ReactNode;
}) {
  const { t } = useTranslation();
  const none = t("personas.diff.none");

  const formatIdentityValue = (key: string, value: unknown): string => {
    if (value === null || value === undefined || value === "") return none;
    if (key === "avatar") {
      return t("personas.diff.imageSet");
    }
    if (key === "tags") {
      if (!Array.isArray(value) || value.length === 0) return none;
      return value.map(tagDigestLabel).join(", ");
    }
    return String(value);
  };

  const formatLocale = (value: unknown): string => {
    if (!value || typeof value !== "object") return none;
    const row = value as Record<string, unknown>;
    const text = [row.name, row.description, row.language_notes]
      .filter((part): part is string => typeof part === "string" && part.length > 0)
      .join(" — ");
    const source =
      row.source === "machine"
        ? t("personas.editor.locales.machine")
        : row.source === "authored"
          ? t("personas.editor.locales.authored")
          : typeof row.source === "string"
            ? row.source
            : "";
    const reviewed = row.reviewed_at
      ? t("personas.editor.locales.reviewed")
      : t("personas.editor.locales.notReviewed");
    const meta = [source, reviewed].filter(Boolean).join(", ");
    return [text || none, meta ? `(${meta})` : ""].filter(Boolean).join(" ");
  };

  const toolMode = (value: unknown): string => {
    if (typeof value !== "string" || !value) return none;
    if (value === "inherit" || value === "allow" || value === "deny") {
      return t(`personas.editor.tools.mode.${value}`);
    }
    return value;
  };

  const skillMode = (value: unknown): string => {
    if (typeof value !== "string" || !value) return none;
    if (["always", "available", "manual", "off"].includes(value)) {
      return t(`personas.editor.skills.activation.${value}`);
    }
    return value;
  };

  const identityRows = diff.identity_diff ?? [];
  const localeRows = diff.locale_diff ?? [];
  const toolRows = diff.tool_diff ?? [];
  const skillRows = diff.skill_diff ?? [];

  return (
    <div className="space-y-3" data-testid="persona-diff-sections">
      <section data-testid="persona-diff-prompt" className="space-y-1">
        <h4 className="text-xs font-semibold text-[var(--as-fg)]">
          {t("personas.diff.prompt")}
        </h4>
        {promptSlot ? (
          promptSlot
        ) : diff.prompt_diff ? (
          <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-[var(--as-radius)] border border-[var(--as-border)] bg-[var(--as-surface-raised)] p-2 font-mono text-xs">
            {diff.prompt_diff}
          </pre>
        ) : (
          <p className="text-xs text-[var(--as-muted-fg)]">
            {t("personas.diff.promptEmpty")}
          </p>
        )}
      </section>

      <section data-testid="persona-diff-identity" className="space-y-1">
        <h4 className="text-xs font-semibold text-[var(--as-fg)]">
          {t("personas.diff.identity")}
        </h4>
        {identityRows.length > 0 ? (
          <ul className="space-y-1 text-xs">
            {identityRows.map((entry: DiffEntry) => {
              const key = String(entry.key ?? "");
              return (
                <li key={key} data-diff-key={key} className="min-w-0 break-words">
                  <span className="font-medium text-[var(--as-fg)]">
                    {t(identityLabelKey(key))}:
                  </span>{" "}
                  <span>{formatIdentityValue(key, entry.before)}</span>
                  {" → "}
                  <span>{formatIdentityValue(key, entry.after)}</span>
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="text-xs text-[var(--as-muted-fg)]">
            {t("personas.diff.identityEmpty")}
          </p>
        )}
      </section>

      <section data-testid="persona-diff-locales" className="space-y-1">
        <h4 className="text-xs font-semibold text-[var(--as-fg)]">
          {t("personas.diff.locales")}
        </h4>
        {localeRows.length > 0 ? (
          <ul className="space-y-1 text-xs">
            {localeRows.map((entry: DiffEntry) => {
              const key = String(entry.key ?? "");
              return (
                <li key={key} data-diff-key={key} className="min-w-0 break-words">
                  <span className="font-medium text-[var(--as-fg)]">
                    {t("personas.diff.localeRow", { locale: key })}:
                  </span>{" "}
                  <span>{formatLocale(entry.before)}</span>
                  {" → "}
                  <span>{formatLocale(entry.after)}</span>
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="text-xs text-[var(--as-muted-fg)]">
            {t("personas.diff.localesEmpty")}
          </p>
        )}
      </section>

      <section data-testid="persona-diff-tools" className="space-y-1">
        <h4 className="text-xs font-semibold text-[var(--as-fg)]">
          {t("personas.diff.tools")}
        </h4>
        {toolRows.length > 0 ? (
          <ul className="space-y-1 text-xs">
            {toolRows.map((entry: DiffEntry) => {
              const key = String(entry.key ?? "");
              return (
                <li key={key} data-diff-key={key} className="min-w-0 break-words">
                  <span className="font-medium text-[var(--as-fg)]">{key}:</span>{" "}
                  <span>{toolMode(entry.before)}</span>
                  {" → "}
                  <span>{toolMode(entry.after)}</span>
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="text-xs text-[var(--as-muted-fg)]">
            {t("personas.diff.toolsEmpty")}
          </p>
        )}
      </section>

      <section data-testid="persona-diff-skills" className="space-y-1">
        <h4 className="text-xs font-semibold text-[var(--as-fg)]">
          {t("personas.diff.skills")}
        </h4>
        {skillRows.length > 0 ? (
          <ul className="space-y-1 text-xs">
            {skillRows.map((entry: DiffEntry) => {
              const key = String(entry.key ?? "");
              return (
                <li key={key} data-diff-key={key} className="min-w-0 break-words">
                  <span className="font-medium text-[var(--as-fg)]">{key}:</span>{" "}
                  <span>{skillMode(entry.before)}</span>
                  {" → "}
                  <span>{skillMode(entry.after)}</span>
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="text-xs text-[var(--as-muted-fg)]">
            {t("personas.diff.skillsEmpty")}
          </p>
        )}
      </section>
    </div>
  );
}
