import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Plus, Trash2, ArrowUp, ArrowDown, Sparkles } from "lucide-react";
import {
  Button,
  ConfirmationModal,
  PanelModal,
} from "@/components/ui";
import { CvRichTextEditor } from "@/features/cv/components/cv/CvRichTextEditor";
import {
  drawerFieldsFor,
  pinnedOwnedFields,
  type DrawerFieldSpec,
} from "@/features/cv/components/cv/itemFields";
import type {
  CvOverridePatch,
  CvSynthBullet,
  CvSynthItem,
} from "@/types/cv";

type SaveState = "idle" | "saving" | "saved" | "error";

export interface ItemDrawerSave {
  patch: CvOverridePatch;
}

export interface ItemDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  sourceKey: string;
  itemId: string;
  itemLabel: string;
  /** The resolved profile row (snapshot payload). */
  row: Record<string, unknown> | null;
  /** The CV-local field patch, when one exists. */
  override?: CvOverridePatch;
  /** The saved version currently pinned to this item, if any. */
  pinnedVariant: CvSynthItem | null;
  /** Every saved version covering this item (read-only list). */
  savedVariants: CvSynthItem[];
  saveState: SaveState;
  saveError: string;
  /** A 409 CAS conflict — local edits stay until the user chooses. */
  conflict: boolean;
  /** The server document's title and time at the conflict. */
  conflictServerTitle?: string;
  conflictServerDate?: string;
  maxBullets?: number;
  /** First edit of a pinned item detaches it (materialize then unpin). */
  onSave: (patch: CvOverridePatch, options: { detach: boolean }) => void;
  onResetField: (field: string) => void;
  onUseSavedVersion: (variantId: string) => void;
  onEditSavedVersion: (variant: CvSynthItem) => void;
  /** Open the saved-version editor for a brand-new reusable version. */
  onNewSavedVersion?: () => void;
  onSaveReusable: (payload: {
    description: string;
    achievements: CvSynthBullet[];
  }) => Promise<void>;
  onEditInProfile: () => void;
  onGenerateBullets?: (description: string) => Promise<CvSynthBullet[]>;
  onReload: () => void;
  /** Adopt the server's CAS token but keep the local edits on screen. */
  onKeepEditing: () => void;
  onClose: () => void;
}

function bulletTexts(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value
    .map((entry) => {
      if (typeof entry === "string") return entry;
      if (entry && typeof entry === "object") {
        return String((entry as { text?: unknown }).text ?? "");
      }
      return "";
    })
    .filter((text) => text.trim() !== "");
}

function variantPreview(variant: CvSynthItem): string {
  const description = variant.payload?.description ?? "";
  if (description.trim()) return description.trim().slice(0, 120);
  const bullets = bulletTexts(variant.payload?.achievements);
  if (bullets.length) return bullets[0].slice(0, 120);
  return variant.variant_key;
}

/**
 * Plan 230 U2 — the single item-content drawer.
 *
 * Local edits are CV-local by default. A pinned saved version is shown as
 * "Saved version"; the first save detaches a copy (the server materializes
 * the pinned payload into the override, then unpins) so the saved version
 * row is never mutated. Per-field owner badges + "Use profile text" make
 * the precedence visible.
 */
export function ItemDrawer({
  open,
  onOpenChange,
  sourceKey,
  itemId,
  itemLabel,
  row,
  override,
  pinnedVariant,
  savedVariants,
  saveState,
  saveError,
  conflict,
  conflictServerTitle,
  conflictServerDate,
  maxBullets = 8,
  onSave,
  onResetField,
  onUseSavedVersion,
  onEditSavedVersion,
  onNewSavedVersion,
  onSaveReusable,
  onEditInProfile,
  onGenerateBullets,
  onReload,
  onKeepEditing,
  onClose,
}: ItemDrawerProps) {
  const { t } = useTranslation();
  const fields = useMemo(() => drawerFieldsFor(sourceKey), [sourceKey]);
  const ownedFields = useMemo(
    () => pinnedOwnedFields(sourceKey, pinnedVariant?.payload ?? null),
    [sourceKey, pinnedVariant]
  );
  const overrideKey = JSON.stringify(override ?? null);
  const rowKey = JSON.stringify(row ?? null);
  const pinnedId = pinnedVariant?.id ?? "";
  const [values, setValues] = useState<Record<string, string>>({});
  const [bullets, setBullets] = useState<string[]>([]);
  const [status, setStatus] = useState("");
  const [profileConfirm, setProfileConfirm] = useState(false);
  const [resetVersionField, setResetVersionField] = useState<string | null>(null);
  const [generating, setGenerating] = useState(false);
  const [reuseBusy, setReuseBusy] = useState(false);

  const baseValue = (field: DrawerFieldSpec): string => {
    if (ownedFields.has(field.key)) {
      if (field.key === "description") {
        return pinnedVariant?.payload?.description ?? "";
      }
      if (field.key === "achievements") return "";
    }
    const patch = override ?? {};
    if (Object.prototype.hasOwnProperty.call(patch, field.key)) {
      return String(patch[field.key] ?? "");
    }
    if (!row) return "";
    const raw = row[field.key];
    if (raw == null) return "";
    return String(raw);
  };

  const baseBullets = (): string[] => {
    const all = (() => {
      if (ownedFields.has("achievements")) {
        return bulletTexts(pinnedVariant?.payload?.achievements);
      }
      const patch = override ?? {};
      if (Object.prototype.hasOwnProperty.call(patch, "achievements")) {
        return bulletTexts(patch.achievements);
      }
      return bulletTexts(row?.achievements);
    })();
    return all.slice(0, maxBullets);
  };

  useEffect(() => {
    if (!open) return;
    const next: Record<string, string> = {};
    for (const field of fields) {
      if (field.kind === "bullets") continue;
      if (ownedFields.has(field.key)) {
        next[field.key] =
          field.key === "description"
            ? pinnedVariant?.payload?.description ?? ""
            : "";
      } else if (override && Object.prototype.hasOwnProperty.call(override, field.key)) {
        next[field.key] = String(override[field.key] ?? "");
      } else {
        next[field.key] = String(row?.[field.key] ?? "");
      }
    }
    setValues(next);
    setBullets(baseBullets());
    setStatus("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, sourceKey, itemId, overrideKey, rowKey, pinnedId]);

  const ownerOf = (field: DrawerFieldSpec): "profile" | "cv" | "version" => {
    if (ownedFields.has(field.key)) return "version";
    if (
      field.kind === "bullets" &&
      override &&
      Object.prototype.hasOwnProperty.call(override, "achievements")
    ) {
      return "cv";
    }
    if (
      field.kind !== "bullets" &&
      override &&
      Object.prototype.hasOwnProperty.call(override, field.key)
    ) {
      return "cv";
    }
    return "profile";
  };

  const changedPatch = (): CvOverridePatch => {
    const patch: CvOverridePatch = {};
    for (const field of fields) {
      if (field.kind === "bullets") continue;
      if ((values[field.key] ?? "") !== baseValue(field)) {
        patch[field.key] = values[field.key] ?? "";
      }
    }
    if (fields.some((field) => field.kind === "bullets")) {
      const next = bullets.map((text) => text.trim()).filter(Boolean);
      if (JSON.stringify(next) !== JSON.stringify(baseBullets())) {
        patch.achievements = next.map((text) => ({ text }));
      }
    }
    return patch;
  };

  const save = () => {
    const patch = changedPatch();
    if (Object.keys(patch).length === 0) {
      setStatus(t("cvBuilder.drawer.noChanges"));
      return;
    }
    setStatus("");
    onSave(patch, { detach: Boolean(pinnedVariant) });
  };

  const generate = async () => {
    if (!onGenerateBullets || generating) return;
    setGenerating(true);
    try {
      const generated = await onGenerateBullets(values.description ?? "");
      const texts = generated
        .map((entry) => (entry.text ?? "").trim())
        .filter(Boolean);
      if (texts.length) {
        setBullets((current) =>
          [...current.filter((text) => text.trim() !== ""), ...texts].slice(
            0,
            maxBullets
          )
        );
      }
    } finally {
      setGenerating(false);
    }
  };

  const saveReusable = async () => {
    setReuseBusy(true);
    try {
      await onSaveReusable({
        description: values.description ?? "",
        achievements: bullets
          .map((text) => text.trim())
          .filter(Boolean)
          .map((text) => ({ text })),
      });
      setStatus(t("cvBuilder.drawer.reusableSaved"));
    } finally {
      setReuseBusy(false);
    }
  };

  const bulletField = fields.some((field) => field.kind === "bullets");
  const newestSaved = [...savedVariants].sort((a, b) =>
    String(b.created_at ?? "").localeCompare(String(a.created_at ?? ""))
  );

  const requestReset = (field: string, owner: "profile" | "cv" | "version") => {
    if (owner === "version") setResetVersionField(field);
    else onResetField(field);
  };

  return (
    <>
      <PanelModal
        open={open}
        onOpenChange={(next) => {
          if (!next) onClose();
          onOpenChange(next);
        }}
        size="lg"
        title={t("cvBuilder.drawer.title", { name: itemLabel })}
        description={
          pinnedVariant
            ? t("cvBuilder.drawer.detachNote")
            : t("cvBuilder.drawer.subtitle")
        }
        data-testid="item-drawer"
        bodyClassName="min-h-0 flex-1 overflow-y-auto p-5 sm:p-6"
        footer={
          <div className="flex flex-wrap items-center justify-end gap-2 rounded-[var(--as-radius-sm)] bg-[var(--as-surface-raised)]" data-testid="item-drawer-footer">

            {saveState === "error" && !conflict && (
              <Button
                variant="outline"
                onClick={save}
                data-testid="item-drawer-retry"
              >
                {t("cvBuilder.drawer.notSaved")}
              </Button>
            )}
            <Button variant="ghost" onClick={onClose} data-testid="item-drawer-cancel">
              {t("common.cancel")}
            </Button>
            <Button
              variant="default"
              onClick={save}
              disabled={saveState === "saving"}
              data-testid="item-drawer-save"
            >
              {saveState === "saving"
                ? t("cvBuilder.drawer.saving")
                : t("cvBuilder.drawer.save")}
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          {conflict && (
            <div
              className="rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-xs text-amber-900"
              role="alert"
              data-testid="item-drawer-conflict"
            >
              <p className="font-medium">{t("cvBuilder.conflict.title")}</p>
              <p className="mt-0.5">{t("cvBuilder.conflict.body")}</p>
              {conflictServerTitle && (
                <p
                  className="mt-1 text-[11px] text-amber-800"
                  data-testid="item-drawer-conflict-server"
                >
                  {t("cvBuilder.conflict.serverState", {
                    title: conflictServerTitle,
                    date: conflictServerDate ?? "",
                  })}
                </p>
              )}
              <div className="mt-2 flex flex-wrap gap-1.5">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={onReload}
                  data-testid="item-drawer-reload"
                >
                  {t("cvBuilder.conflict.reload")}
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={onKeepEditing}
                  data-testid="item-drawer-keep"
                >
                  {t("cvBuilder.conflict.keep")}
                </Button>
              </div>
            </div>
          )}
          {saveError && !conflict && (
            <p
              className="rounded border border-red-300 bg-red-50 p-2 text-xs text-red-700"
              role="alert"
              data-testid="item-drawer-error"
            >
              {saveError}
            </p>
          )}

          {fields.map((field) => {
            const owner = ownerOf(field);
            if (field.kind === "bullets") {
              return (
                <section key={field.key} data-testid="item-drawer-bullets">
                  <div className="mb-1 flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <p className="text-xs font-semibold text-[var(--as-fg)]">
                        {t(field.labelKey)}
                      </p>
                      <OwnerBadge owner={owner} field={field.key} />
                    </div>
                    <div className="flex items-center gap-1">
                      {owner !== "profile" && (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => requestReset(field.key, owner)}
                          title={
                            owner === "version"
                              ? t("cvBuilder.drawer.resetVersion")
                              : undefined
                          }
                          data-testid={`item-drawer-reset-${field.key}`}
                        >
                          {owner === "version"
                            ? t("cvBuilder.drawer.resetVersion")
                            : t("cvBuilder.drawer.useProfile")}
                        </Button>
                      )}
                      {onGenerateBullets && (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => void generate()}
                          disabled={generating}
                          data-testid="item-drawer-generate-bullets"
                        >
                          <Sparkles className="mr-1 h-3.5 w-3.5" aria-hidden />
                          {generating
                            ? t("cvBuilder.drawer.generating")
                            : t("cvBuilder.drawer.generateBullets")}
                        </Button>
                      )}
                    </div>
                  </div>
                  <ul className="space-y-1">
                    {bullets.map((text, index) => (
                      <li
                        key={index}
                        className="flex items-center gap-1"
                        data-testid={`item-drawer-bullet-${index}`}
                      >
                        <span className="w-5 shrink-0 text-right text-[10px] tabular-nums text-[var(--as-muted-fg)]">
                          {index + 1}
                        </span>
                        <input
                          value={text}
                          onChange={(event) =>
                            setBullets((current) =>
                              current.map((entry, position) =>
                                position === index ? event.target.value : entry
                              )
                            )
                          }
                          aria-label={t("cvBuilder.drawer.bullet", { n: index + 1 })}
                          className="min-w-0 flex-1 rounded border border-[var(--as-border)] bg-[var(--as-surface)] px-2 py-1.5 text-sm outline-none focus:border-[var(--as-accent)]"
                        />
                        <button
                          type="button"
                          className="flex h-11 w-9 items-center justify-center rounded text-[var(--as-muted-fg)] hover:bg-[var(--as-muted)] disabled:opacity-30"
                          aria-label={t("cvBuilder.drawer.moveBulletUp", { n: index + 1 })}
                          disabled={index === 0}
                          onClick={() =>
                            setBullets((current) => {
                              const next = [...current];
                              [next[index - 1], next[index]] = [
                                next[index],
                                next[index - 1],
                              ];
                              return next;
                            })
                          }
                        >
                          <ArrowUp className="h-3.5 w-3.5" aria-hidden />
                        </button>
                        <button
                          type="button"
                          className="flex h-11 w-9 items-center justify-center rounded text-[var(--as-muted-fg)] hover:bg-[var(--as-muted)] disabled:opacity-30"
                          aria-label={t("cvBuilder.drawer.moveBulletDown", { n: index + 1 })}
                          disabled={index === bullets.length - 1}
                          onClick={() =>
                            setBullets((current) => {
                              const next = [...current];
                              [next[index], next[index + 1]] = [
                                next[index + 1],
                                next[index],
                              ];
                              return next;
                            })
                          }
                        >
                          <ArrowDown className="h-3.5 w-3.5" aria-hidden />
                        </button>
                        <button
                          type="button"
                          className="flex h-11 w-9 items-center justify-center rounded text-[var(--as-muted-fg)] hover:bg-[var(--as-muted)] hover:text-red-600"
                          aria-label={t("cvBuilder.drawer.removeBullet", { n: index + 1 })}
                          onClick={() =>
                            setBullets((current) =>
                              current.filter((_, position) => position !== index)
                            )
                          }
                        >
                          <Trash2 className="h-3.5 w-3.5" aria-hidden />
                        </button>
                      </li>
                    ))}
                  </ul>
                  <Button
                    variant="ghost"
                    size="sm"
                    className="mt-1"
                    disabled={bullets.length >= maxBullets}
                    onClick={() => setBullets((current) => [...current, ""])}
                    data-testid="item-drawer-add-bullet"
                  >
                    <Plus className="mr-1 h-3.5 w-3.5" aria-hidden />
                    {t("cvBuilder.drawer.addBullet")}
                  </Button>
                  <p className="text-[10px] text-[var(--as-muted-fg)]">
                    {t("cvBuilder.drawer.bulletCap", { n: maxBullets })}
                  </p>
                </section>
              );
            }
            return (
              <section key={field.key} data-testid={`item-drawer-field-${field.key}`}>
                <div className="mb-1 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <label
                      htmlFor={`item-drawer-input-${field.key}`}
                      className="text-xs font-semibold text-[var(--as-fg)]"
                    >
                      {t(field.labelKey)}
                    </label>
                    <OwnerBadge owner={owner} field={field.key} />
                  </div>
                  {owner !== "profile" && (
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => requestReset(field.key, owner)}
                      title={
                        owner === "version"
                          ? t("cvBuilder.drawer.resetVersion")
                          : undefined
                      }
                      data-testid={`item-drawer-reset-${field.key}`}
                    >
                      {owner === "version"
                        ? t("cvBuilder.drawer.resetVersion")
                        : t("cvBuilder.drawer.useProfile")}
                    </Button>
                  )}
                </div>
                {field.kind === "rich" ? (
                  <CvRichTextEditor
                    value={values[field.key] ?? ""}
                    onChange={(value) =>
                      setValues((current) => ({ ...current, [field.key]: value }))
                    }
                    ariaLabel={t(field.labelKey)}
                    minHeight="min-h-24"
                    testId={`item-drawer-input-${field.key}`}
                  />
                ) : (
                  <input
                    id={`item-drawer-input-${field.key}`}
                    data-testid={`item-drawer-input-${field.key}`}
                    type="text"
                    inputMode={field.kind === "month" ? "numeric" : undefined}
                    placeholder={
                      field.kind === "month"
                        ? t("cvBuilder.drawer.monthPlaceholder")
                        : undefined
                    }
                    value={values[field.key] ?? ""}
                    onChange={(event) =>
                      setValues((current) => ({
                        ...current,
                        [field.key]: event.target.value,
                      }))
                    }
                    className="w-full rounded border border-[var(--as-border)] bg-[var(--as-surface)] px-2 py-1.5 text-sm outline-none focus:border-[var(--as-accent)]"
                  />
                )}
              </section>
            );
          })}

          {(newestSaved.length > 0 || onNewSavedVersion) && (
            <section
              className="rounded-lg border border-[var(--as-border)] p-2.5"
              data-testid="item-drawer-saved-versions"
            >
              <p className="text-xs font-semibold text-[var(--as-fg)]">
                {t("cvBuilder.drawer.savedVersions")}
              </p>
              {onNewSavedVersion && (
                <Button
                  variant="outline"
                  size="sm"
                  className="mt-1.5"
                  onClick={onNewSavedVersion}
                  data-testid="item-drawer-new-version"
                >
                  {t("cvBuilder.drawer.newSavedVersion")}
                </Button>
              )}
              <ul className="mt-1 space-y-1.5">
                {newestSaved.map((variant) => (
                  <li
                    key={variant.id}
                    className="rounded-md bg-[var(--as-surface-raised)] p-2"
                    data-testid={`item-drawer-version-${variant.id}`}
                  >
                    <p className="flex flex-wrap items-center gap-1.5 text-xs">
                      <span className="font-medium text-[var(--as-accent)]">
                        {variant.variant_key}
                      </span>
                      {pinnedVariant?.id === variant.id && (
                        <span
                          className="rounded-full bg-[color-mix(in_srgb,var(--as-accent)_14%,transparent)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--as-accent)]"
                          data-testid={`item-drawer-current-${variant.id}`}
                        >
                          {t("cvBuilder.drawer.currentVersion")}
                        </span>
                      )}
                      {variant.stale && (
                        <span className="rounded-full bg-amber-100 px-1.5 py-0.5 text-[10px] font-medium text-amber-800">
                          {t("cvBuilder.context.stale")}
                        </span>
                      )}
                    </p>
                    <p className="mt-0.5 line-clamp-2 text-[11px] text-[var(--as-muted-fg)]">
                      {variantPreview(variant)}
                    </p>
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => onUseSavedVersion(variant.id)}
                        data-testid={`item-drawer-use-version-${variant.id}`}
                      >
                        {t("cvBuilder.drawer.useOnCv")}
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => onEditSavedVersion(variant)}
                        data-testid={`item-drawer-edit-version-${variant.id}`}
                      >
                        {t("cvBuilder.drawer.editSavedVersion")}
                      </Button>
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <div className="flex flex-wrap items-center gap-2 border-t border-[var(--as-border)] pt-3">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setProfileConfirm(true)}
              data-testid="item-drawer-edit-profile"
            >
              {t("cvBuilder.drawer.editProfile")}
            </Button>
            {bulletField || fields.some((field) => field.kind === "rich") ? (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => void saveReusable()}
                disabled={reuseBusy}
                data-testid="item-drawer-save-reusable"
              >
                {t("cvBuilder.drawer.saveReusable")}
              </Button>
            ) : null}
            {status && (
              <span
                className="text-xs text-[var(--as-muted-fg)]"
                role="status"
                data-testid="item-drawer-status"
              >
                {status}
              </span>
            )}
            {saveState === "saved" && !status && (
              <span
                className="text-xs text-[var(--as-muted-fg)]"
                role="status"
                data-testid="item-drawer-saved"
              >
                {t("cvBuilder.drawer.saved")}
              </span>
            )}
          </div>
        </div>
      </PanelModal>
      <ConfirmationModal
        open={profileConfirm}
        onOpenChange={setProfileConfirm}
        title={t("cvBuilder.drawer.editProfileTitle")}
        description={t("cvBuilder.drawer.editProfileBody")}
        confirmLabel={t("cvBuilder.drawer.editProfileConfirm")}
        cancelLabel={t("common.cancel")}
        onConfirm={() => {
          setProfileConfirm(false);
          onEditInProfile();
        }}
      />
      <ConfirmationModal
        open={resetVersionField !== null}
        onOpenChange={(open) => {
          if (!open) setResetVersionField(null);
        }}
        title={t("cvBuilder.drawer.resetVersionTitle")}
        description={t("cvBuilder.drawer.resetVersionBody")}
        confirmLabel={t("cvBuilder.drawer.resetVersion")}
        cancelLabel={t("common.cancel")}
        onConfirm={() => {
          if (resetVersionField) onResetField(resetVersionField);
          setResetVersionField(null);
        }}
      />
    </>
  );
}

function OwnerBadge({
  owner,
  field,
}: {
  owner: "profile" | "cv" | "version";
  field: string;
}) {
  const { t } = useTranslation();
  const style =
    owner === "cv"
      ? "bg-[color-mix(in_srgb,var(--as-accent)_14%,transparent)] text-[var(--as-accent)]"
      : owner === "version"
        ? "bg-[var(--as-muted)] text-[var(--as-fg)]"
        : "bg-[var(--as-muted)] text-[var(--as-muted-fg)]";
  return (
    <span
      className={`rounded-full px-1.5 py-0.5 text-[10px] font-medium ${style}`}
      data-testid={`item-drawer-owner-${field}`}
      data-owner={owner}
    >
      {owner === "cv"
        ? t("cvBuilder.drawer.thisCvOnly")
        : owner === "version"
          ? t("cvBuilder.drawer.ownerVersion")
          : t("cvBuilder.drawer.ownerProfile")}
    </span>
  );
}
