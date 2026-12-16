import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { Badge, Button } from "@neuronection/assistant-ui";
import {
  Modal,
  ModalBody,
  ModalContent,
  ModalDescription,
  ModalFooter,
  ModalHeader,
  ModalTitle,
} from "@/components/ui";
import { localeOptions } from "@neuronection/assistant-ui/languages";

const MAX_TARGETS = 5;
const LOCALE_TAG_RE = /^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$/;

function isLocaleTag(value: string): boolean {
  return value.length >= 2 && value.length <= 35 && LOCALE_TAG_RE.test(value);
}

export interface GenerateLocaleDraftRow {
  locale: string;
  name: string;
  description: string;
  language_notes: string;
}

export interface PersonaGenerateLocalesDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  sourceLocale: string;
  activeLocale: string;
  availableLocales: readonly string[];
  locales: readonly GenerateLocaleDraftRow[];
  onGenerate: (targets: string[]) => void;
}

export function PersonaGenerateLocalesDialog({
  open,
  onOpenChange,
  sourceLocale,
  activeLocale,
  availableLocales,
  locales,
  onGenerate,
}: PersonaGenerateLocalesDialogProps) {
  const { t } = useTranslation();
  const [selected, setSelected] = useState<string[]>([]);
  const [overwriteAck, setOverwriteAck] = useState(false);

  const candidateCodes = useMemo(() => {
    const codes: string[] = [];
    for (const code of [
      ...availableLocales,
      ...locales.map((row) => row.locale),
    ]) {
      if (
        isLocaleTag(code) &&
        code !== sourceLocale &&
        !codes.includes(code)
      ) {
        codes.push(code);
      }
    }
    return codes;
  }, [availableLocales, locales, sourceLocale]);

  const options = useMemo(() => {
    const known = localeOptions(candidateCodes);
    const byCode = new Map(known.map((option) => [option.value, option]));
    return candidateCodes.map((code) => {
      const option = byCode.get(code);
      return {
        value: code,
        label: option?.label ?? code,
        description: option?.description,
      };
    });
  }, [candidateCodes]);

  const existingCodes = useMemo(
    () =>
      new Set(
        locales
          .filter(
            (row) =>
              row.locale !== sourceLocale &&
              (row.name.trim().length > 0 ||
                row.description.trim().length > 0 ||
                row.language_notes.trim().length > 0),
          )
          .map((row) => row.locale),
      ),
    [locales, sourceLocale],
  );

  useEffect(() => {
    if (!open) return;
    setSelected(
      activeLocale &&
        activeLocale !== sourceLocale &&
        candidateCodes.includes(activeLocale)
        ? [activeLocale]
        : [],
    );
    setOverwriteAck(false);
  }, [activeLocale, candidateCodes, open, sourceLocale]);

  const selectedExisting = selected.filter((code) => existingCodes.has(code));
  const sourceLabel = localeOptions([sourceLocale])[0]?.label ?? sourceLocale;
  const atLimit = selected.length >= MAX_TARGETS;
  const canGenerate =
    selected.length > 0 && (selectedExisting.length === 0 || overwriteAck);

  const toggle = (code: string) => {
    setSelected((current) => {
      if (current.includes(code)) {
        return current.filter((entry) => entry !== code);
      }
      if (current.length >= MAX_TARGETS) return current;
      return [...current, code];
    });
    setOverwriteAck(false);
  };

  return (
    <Modal open={open} onOpenChange={onOpenChange}>
      <ModalContent
        size="md"
        data-testid="persona-generate-dialog"
        closeLabel={t("personas.editor.locales.generateDialogClose")}
      >
        <ModalHeader>
          <ModalTitle>
            {t("personas.editor.locales.generateDialogTitle", {
              language: sourceLabel,
            })}
          </ModalTitle>
          <ModalDescription>
            {t("personas.editor.locales.generateDialogDescription", {
              language: sourceLabel,
            })}
          </ModalDescription>
        </ModalHeader>
        <ModalBody className="space-y-4">
          <p className="rounded-[var(--as-radius)] border border-[var(--as-border)] bg-[var(--as-muted)] px-3 py-2 text-xs text-[var(--as-muted-fg)]">
            {t("personas.editor.locales.generateDialogProviderNotice")}
          </p>
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium text-[var(--as-fg)]">
              {t("personas.editor.locales.generateDialogTargets")}
            </legend>
            <p className="text-xs text-[var(--as-muted-fg)]">
              {t("personas.editor.locales.generateDialogLimit", {
                count: selected.length,
                max: MAX_TARGETS,
              })}
            </p>
            <div className="max-h-64 space-y-1 overflow-y-auto pe-1">
              {options.map((option) => {
                const checked = selected.includes(option.value);
                const existing = existingCodes.has(option.value);
                const disabled = !checked && atLimit;
                return (
                  <label
                    key={option.value}
                    className="flex min-h-11 cursor-pointer items-start gap-2 rounded-[var(--as-radius)] border border-[var(--as-border)] px-3 py-2 text-sm has-[:disabled]:cursor-not-allowed has-[:disabled]:opacity-60"
                  >
                    <input
                      type="checkbox"
                      className="mt-1 size-4 shrink-0 accent-[var(--as-primary)]"
                      checked={checked}
                      disabled={disabled}
                      onChange={() => toggle(option.value)}
                    />
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-center gap-2">
                        <span className="font-medium text-[var(--as-fg)]">
                          {option.label}
                        </span>
                        <span
                          dir="ltr"
                          className="text-xs text-[var(--as-muted-fg)]"
                        >
                          {option.value}
                        </span>
                        {existing ? (
                          <Badge variant="warning">
                            {t("personas.editor.locales.generateDialogExisting")}
                          </Badge>
                        ) : null}
                      </span>
                      {option.description ? (
                        <span className="block text-xs text-[var(--as-muted-fg)]">
                          {option.description}
                        </span>
                      ) : null}
                    </span>
                  </label>
                );
              })}
            </div>
          </fieldset>
          {selectedExisting.length > 0 ? (
            <label className="flex cursor-pointer items-start gap-2 rounded-[var(--as-radius)] border border-[var(--as-warning-border,var(--as-border))] bg-[var(--as-surface-raised)] px-3 py-2 text-sm">
              <input
                type="checkbox"
                className="mt-1 size-4 shrink-0 accent-[var(--as-primary)]"
                checked={overwriteAck}
                onChange={(event) => setOverwriteAck(event.target.checked)}
              />
              <span className="text-[var(--as-fg)]">
                {t("personas.editor.locales.generateDialogOverwriteAck", {
                  locales: selectedExisting.join(", "),
                })}
              </span>
            </label>
          ) : null}
        </ModalBody>
        <ModalFooter>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="max-sm:min-h-11"
            onClick={() => onOpenChange(false)}
          >
            {t("personas.editor.cancel")}
          </Button>
          <Button
            type="button"
            size="sm"
            className="max-sm:min-h-11"
            disabled={!canGenerate}
            onClick={() => {
              if (!canGenerate) return;
              const targets = [...selected];
              onOpenChange(false);
              onGenerate(targets);
            }}
          >
            {t("personas.editor.locales.generateDialogSubmit")}
          </Button>
        </ModalFooter>
      </ModalContent>
    </Modal>
  );
}
