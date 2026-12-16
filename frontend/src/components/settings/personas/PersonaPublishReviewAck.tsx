import { useTranslation } from "react-i18next";

export interface PersonaPublishReviewAckProps {
  locales: string[];
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
}

export function PersonaPublishReviewAck({
  locales,
  checked,
  onCheckedChange,
}: PersonaPublishReviewAckProps) {
  const { t } = useTranslation();
  if (locales.length === 0) return null;
  return (
    <div
      role="alert"
      data-testid="persona-publish-review-ack"
      className="space-y-2 rounded-[var(--as-radius)] border border-[var(--as-border)] bg-[var(--as-surface-raised)] p-3 text-sm"
    >
      <p className="font-medium text-[var(--as-fg)]">
        {t("personas.editor.publishReviewTitle")}
      </p>
      <p className="text-xs text-[var(--as-muted-fg)]">
        {t("personas.editor.publishReviewBody", {
          locales: locales.join(", "),
        })}
      </p>
      <label className="flex cursor-pointer items-start gap-2 text-sm text-[var(--as-fg)]">
        <input
          type="checkbox"
          className="mt-1 size-4 shrink-0 accent-[var(--as-primary)]"
          checked={checked}
          onChange={(event) => onCheckedChange(event.target.checked)}
        />
        <span>{t("personas.editor.publishReviewAck")}</span>
      </label>
    </div>
  );
}
