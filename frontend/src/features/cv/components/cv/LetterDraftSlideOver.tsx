import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { AlertTriangle, Check } from "lucide-react";
import { Button, PanelModal } from "@/components/ui";
import type { CoverLetterSuggestionOut } from "@/types/cv";

export function LetterDraftSlideOver({
  suggestion,
  busy,
  onClose,
  onApply,
}: {
  suggestion: CoverLetterSuggestionOut;
  busy: boolean;
  onClose: () => void;
  onApply: (paragraphs: string[], draft: CoverLetterSuggestionOut["draft"]) => void;
}) {
  const { t } = useTranslation();
  const listRef = useRef<HTMLDivElement>(null);
  const [included, setIncluded] = useState<boolean[]>(() =>
    suggestion.paragraphs.map((paragraph) => paragraph.verified)
  );

  useEffect(() => {
    setIncluded(suggestion.paragraphs.map((paragraph) => paragraph.verified));
  }, [suggestion]);

  const chosen = suggestion.paragraphs.filter((_, index) => included[index]);
  const canApply = chosen.length > 0 && !busy;

  const toggle = (index: number) =>
    setIncluded((values) =>
      values.map((value, position) => (position === index ? !value : value))
    );

  return (
    <PanelModal
      open
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
      size="md"
      title={t("cvBuilder.letter.draftTitle")}
      description={t("cvBuilder.letter.draftAria")}
      data-testid="letter-slideover"
      footer={
        <Button
          className="w-full"
          disabled={!canApply}
          onClick={() => onApply(chosen.map((entry) => entry.text), suggestion.draft)}
          data-testid="apply-letter-draft"
        >
          <Check className="mr-1 h-4 w-4" />
          {t("cvBuilder.letter.applyCount", { count: chosen.length })}
        </Button>
      }
    >
      <div ref={listRef} className="space-y-2" data-testid="letter-paragraphs">
        {suggestion.paragraphs.map((paragraph, index) => (
          <div
            key={index}
            className="rounded-lg border border-[var(--as-border)] bg-[var(--as-surface-raised)] p-2.5"
            data-testid={`letter-paragraph-${index}`}
          >
            <label className="flex items-start gap-2 text-sm">
              <input
                type="checkbox"
                className="mt-1"
                checked={included[index] ?? false}
                disabled={!paragraph.verified}
                onChange={() => toggle(index)}
                aria-label={t("cvBuilder.letter.includeAria", { n: index + 1 })}
                data-testid={`include-paragraph-${index}`}
              />
              <span>{paragraph.text}</span>
            </label>
            {!paragraph.verified && (
              <p className="mt-1 text-xs text-amber-700" data-testid={`letter-flag-${index}`}>
                <AlertTriangle className="mr-1 inline h-3 w-3" />
                {paragraph.evidence_refs.length > 0
                  ? t("cvBuilder.letter.flaggedOutside")
                  : t("cvBuilder.letter.flaggedNoEvidence")}
              </p>
            )}
          </div>
        ))}
        {suggestion.paragraphs.length === 0 && (
          <p className="text-xs text-[var(--as-muted-fg)]">
            {t("cvBuilder.letter.nothingGrounded")}
          </p>
        )}
      </div>
    </PanelModal>
  );
}
