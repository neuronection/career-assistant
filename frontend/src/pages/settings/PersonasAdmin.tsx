import { useCallback, useEffect, useMemo, useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  Archive,
  ArrowUpRight,
  Copy,
  Lock,
  LockOpen,
  Plus,
  Send,
  Star,
  UsersRound,
} from "lucide-react";

import {
  Badge,
  Button,
  ConfirmationModal,
  SettingsPageHeader,
} from "@neuronection/assistant-ui";
import { Combobox, ComboboxMulti } from "@neuronection/assistant-ui/combobox";
import {
  PersonaCardGrid,
  type PersonaCardItem,
} from "@neuronection/assistant-ui/persona-list";
import {
  PersonaPublishDialog,
} from "@neuronection/assistant-ui/persona-version-history";
import { TextDiffView } from "@neuronection/assistant-ui/text-diff-view";

import {
  archivePersona,
  asPersonaApiError,
  diffPersonaVersion,
  duplicateAdminPersona,
  fetchAdminDefault,
  fetchAdminPersona,
  listAdminPersonas,
  publishPersona,
  setAdminDefault,
  setAdminDefaultLock,
  type Persona,
  type PersonaDefault,
  type PersonaVersionDiff,
} from "@/api/personas";
import { useAuthStore } from "@/stores/authStore";
import { useToastStore } from "@/stores/toastStore";
import { PersonaDiffSections } from "@/components/settings/personas/PersonaDiffSections";
import { personaToCardItem } from "@/components/settings/personas/personaAdapter";
import { PersonaPublishReviewAck } from "@/components/settings/personas/PersonaPublishReviewAck";

const PAGE_SIZE = 20;

type PublishTarget = {
  persona: Persona;
  diff: PersonaVersionDiff;
  compare: { original: string; suggested: string } | null;
};

export function PersonasAdmin() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const isAdmin = useAuthStore((state) => Boolean(state.user?.is_admin));
  const pushToast = useToastStore((state) => state.push);
  const [rows, setRows] = useState<Persona[]>([]);
  const [adminDefault, setAdminDefaultRow] = useState<PersonaDefault | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [tagFilter, setTagFilter] = useState<string[]>([]);
  const [page, setPage] = useState(1);
  const [archiveTarget, setArchiveTarget] = useState<Persona | null>(null);
  const [lockOpen, setLockOpen] = useState(false);
  const [publishTarget, setPublishTarget] = useState<PublishTarget | null>(null);
  const [publishNote, setPublishNote] = useState("");
  const [publishBusy, setPublishBusy] = useState(false);
  const [publishError, setPublishError] = useState<string | null>(null);
  const [publishUnreviewedMachine, setPublishUnreviewedMachine] = useState<string[]>([]);
  const [publishReviewAck, setPublishReviewAck] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    if (isAdmin) return;
    pushToast({
      title: t("personas.admin.noAccessTitle"),
      body: t("personas.admin.noAccessBody"),
      severity: "warning",
      link: "/settings/general",
    });
  }, [isAdmin, pushToast, t]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [list, defaults] = await Promise.all([
        listAdminPersonas(),
        fetchAdminDefault().catch(() => null),
      ]);
      setRows(list);
      setAdminDefaultRow(defaults);
    } catch (err) {
      setError(asPersonaApiError(err).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!isAdmin) return;
    void load();
  }, [isAdmin, load]);

  const statusOptions = useMemo(
    () => [
      { value: "all", label: t("personas.list.allStatuses") },
      { value: "draft", label: t("personas.status.draft") },
      { value: "published", label: t("personas.status.published") },
      { value: "archived", label: t("personas.status.archived") },
    ],
    [t],
  );

  const tagOptions = useMemo(() => {
    const labels = new Set<string>();
    for (const persona of rows) {
      for (const tag of persona.tags ?? []) labels.add(tag.label);
    }
    return [...labels].sort((a, b) => a.localeCompare(b)).map((label) => ({
      value: label,
      label,
    }));
  }, [rows]);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const selected = tagFilter.map((tag) => tag.toLowerCase());
    return rows.filter((row) => {
      if (statusFilter !== "all" && row.status !== statusFilter) return false;
      if (selected.length > 0) {
        const tags = (row.tags ?? []).map((tag) => tag.label.toLowerCase());
        if (!selected.some((tag) => tags.includes(tag))) return false;
      }
      if (!needle) return true;
      const tagText = (row.tags ?? []).map((tag) => tag.label).join(" ");
      return (
        row.name.toLowerCase().includes(needle) ||
        row.description.toLowerCase().includes(needle) ||
        tagText.toLowerCase().includes(needle)
      );
    });
  }, [query, rows, statusFilter, tagFilter]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const pageRows = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  const items = useMemo(
    () =>
      pageRows.map((persona) =>
        personaToCardItem(persona, {
          t,
          admin: true,
          defaultLocked: Boolean(adminDefault?.locked),
          lockedDefault: Boolean(
            adminDefault?.locked && adminDefault.persona_id === persona.id,
          ),
        }),
      ),
    [adminDefault, pageRows, t],
  );

  const busyActionFor = useCallback(
    (persona: PersonaCardItem) => {
      if (!busy) return null;
      const [action, id] = busy.split(/-(.*)/s);
      return id === persona.id ? action : null;
    },
    [busy],
  );

  const openPublish = async (persona: Persona) => {
    setBusy(`publish-${persona.id}`);
    setNotice(null);
    try {
      const detail = await fetchAdminPersona(persona.id);
      const latest = detail.versions?.[detail.versions.length - 1];
      if (!latest) {
        setNotice(t("personas.editor.notice.noVersion"));
        return;
      }
      const diff = await diffPersonaVersion(persona.id, latest.version, {
        scope: "system",
      });
      const from = detail.versions?.find((row) => row.version === diff.from_version);
      const to = detail.versions?.find((row) => row.version === diff.to_version);
      setPublishTarget({
        persona: detail,
        diff,
        compare:
          from && to
            ? { original: from.prompt_template, suggested: to.prompt_template }
            : null,
      });
      setPublishUnreviewedMachine(
        (detail.locales ?? [])
          .filter((row) => row.source === "machine" && !row.reviewed_at)
          .map((row) => row.locale)
          .sort(),
      );
      setPublishReviewAck(false);
      setPublishNote("");
      setPublishError(null);
    } catch (err) {
      setNotice(asPersonaApiError(err).message);
    } finally {
      setBusy(null);
    }
  };

  const confirmPublish = async () => {
    if (!publishTarget) return;
    setPublishBusy(true);
    setPublishError(null);
    try {
      await publishPersona(publishTarget.persona.id, {
        change_note: publishNote.trim(),
        confirm_diff_hash: publishTarget.diff.diff_hash,
        expected_revision: publishTarget.persona.draft_revision ?? 0,
      });
      setPublishTarget(null);
      setNotice(t("personas.list.notice.published", { name: publishTarget.persona.name }));
      await load();
    } catch (err) {
      const error = asPersonaApiError(err);
      if (error.code === "diff_changed") {
        try {
          const detail = await fetchAdminPersona(publishTarget.persona.id);
          const latest = detail.versions?.[detail.versions.length - 1];
          if (latest) {
            const diff = await diffPersonaVersion(
              publishTarget.persona.id,
              latest.version,
              { scope: "system" },
            );
            const from = detail.versions?.find(
              (row) => row.version === diff.from_version,
            );
            const to = detail.versions?.find(
              (row) => row.version === diff.to_version,
            );
            setPublishTarget({
              persona: detail,
              diff,
              compare:
                from && to
                  ? { original: from.prompt_template, suggested: to.prompt_template }
                  : null,
            });
            setPublishUnreviewedMachine(
              (detail.locales ?? [])
                .filter((row) => row.source === "machine" && !row.reviewed_at)
                .map((row) => row.locale)
                .sort(),
            );
            setPublishReviewAck(false);
          }
        } catch {
          // keep the stale-hash message actionable even if the refresh fails
        }
        setPublishError(t("personas.editor.publishStale"));
      } else {
        setPublishError(error.message);
      }
    } finally {
      setPublishBusy(false);
    }
  };

  const makeDefault = async (persona: Persona) => {
    setBusy(`default-${persona.id}`);
    setNotice(null);
    try {
      setAdminDefaultRow(await setAdminDefault(persona.id));
      setNotice(t("personas.list.notice.default", { name: persona.name }));
      await load();
    } catch (err) {
      setNotice(asPersonaApiError(err).message);
    } finally {
      setBusy(null);
    }
  };

  const toggleLock = async () => {
    if (!adminDefault) return;
    setBusy("lock");
    try {
      setAdminDefaultRow(await setAdminDefaultLock(!adminDefault.locked));
      setLockOpen(false);
      await load();
    } catch (err) {
      setNotice(asPersonaApiError(err).message);
    } finally {
      setBusy(null);
    }
  };

  const confirmArchive = async () => {
    if (!archiveTarget) return;
    setBusy(`archive-${archiveTarget.id}`);
    try {
      await archivePersona(archiveTarget.id);
      setArchiveTarget(null);
      setNotice(t("personas.list.notice.archived", { name: archiveTarget.name }));
      await load();
    } catch (err) {
      setNotice(asPersonaApiError(err).message);
    } finally {
      setBusy(null);
    }
  };

  const duplicate = async (persona: Persona) => {
    setBusy(`duplicate-${persona.id}`);
    setNotice(null);
    try {
      const copy = await duplicateAdminPersona(persona.id);
      setNotice(t("personas.list.notice.duplicated", { name: copy.name }));
      await load();
    } catch (err) {
      setNotice(asPersonaApiError(err).message);
    } finally {
      setBusy(null);
    }
  };

  const findPersona = (item: PersonaCardItem) =>
    rows.find((entry) => entry.id === item.id);
  const hasActiveFilter =
    query.trim().length > 0 || statusFilter !== "all" || tagFilter.length > 0;

  const labels = useMemo(
    () => ({
      gridLabel: t("personas.admin.title"),
      loading: t("personas.list.loading"),
      empty: t("personas.admin.empty"),
      emptyDescription: t("personas.list.emptyDescription"),
      noResults: t("personas.list.noResults"),
      noResultsDescription: t("personas.list.noResultsDescription"),
      create: t("personas.admin.new"),
      retry: t("common.retry"),
      clearFilters: t("personas.list.clearFilters"),
      clearSearch: t("personas.list.clearSearch"),
      searchLabel: t("personas.list.search"),
      searchPlaceholder: t("personas.list.searchPlaceholder"),
      filterByTags: t("personas.list.filterByTags"),
      tagsCount: (count: number) => t("personas.list.tagsCount", { count }),
      tagChipLabel: (tag: { label: string }) => tag.label,
      showAllTags: (count: number) => t("personas.list.showAllTags", { count }),
      showFewerTags: t("personas.list.showFewerTags"),
      actionsNamed: (name: string) => t("personas.list.actionsNamed", { name }),
      editNamed: (name: string) => t("personas.list.editLabel", { name }),
      openNamed: (name: string) => t("personas.list.openNamed", { name }),
      viewNamed: (name: string) => t("personas.list.viewNamed", { name }),
      duplicateNamed: (name: string) => t("personas.list.duplicateLabel", { name }),
      defaultNamed: (name: string) => t("personas.list.defaultLabel", { name }),
      deleteNamed: (name: string) => t("personas.admin.deleteLabel", { name }),
      archiveNamed: (name: string) => t("personas.admin.archiveLabel", { name }),
      publishNamed: (name: string) => t("personas.admin.publishLabel", { name }),
      lockNamed: () => t("personas.admin.lockDefault"),
      unlockNamed: () => t("personas.admin.unlockDefault"),
      historyNamed: (name: string) => t("personas.list.historyNamed", { name }),
      scopeLabel: (scope: "user" | "organization" | "system" | "builtin") =>
        t(`personas.scope.${scope}`),
      defaultBadge: t("personas.list.defaultBadge"),
      importedBadge: t("personas.list.importedBadge"),
      archivedBadge: t("personas.status.archived"),
      unavailableBadge: t("personas.list.unavailableBadge"),
      managedByOrg: t("chat.persona.managedByOrg"),
      rowLocked: t("chat.persona.rowLocked"),
      replyLanguage: (language: string) =>
        t("chat.persona.replyLanguage", { language }),
      secondaryOverflow: (count: number) =>
        t("personas.list.secondaryOverflow", { count }),
    }),
    [t],
  );

  if (!isAdmin) {
    return <Navigate to="/settings/general" replace />;
  }

  return (
    <div className="ca-settings space-y-5" data-testid="settings-personas-admin">
      <SettingsPageHeader
        icon={UsersRound}
        title={t("personas.admin.title")}
        description={t("personas.admin.description")}
        scopeLabel={t("personas.scope.system")}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              size="sm"
              className="max-sm:min-h-11"
              onClick={() => navigate("/settings/personas-admin/new")}
            >
              <Plus className="h-4 w-4" aria-hidden />
              {t("personas.admin.new")}
            </Button>
            {adminDefault?.persona_id ? (
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="max-sm:min-h-11"
                onClick={() => setLockOpen(true)}
                disabled={busy === "lock"}
              >
                {adminDefault.locked ? (
                  <LockOpen className="h-4 w-4" aria-hidden />
                ) : (
                  <Lock className="h-4 w-4" aria-hidden />
                )}
                {adminDefault.locked
                  ? t("personas.admin.unlockDefault")
                  : t("personas.admin.lockDefault")}
              </Button>
            ) : null}
          </div>
        }
        status={
          adminDefault?.locked ? (
            <Badge variant="warning">{t("personas.admin.defaultLocked")}</Badge>
          ) : null
        }
      />

      <p className="text-xs text-[var(--as-muted-fg)]">
        {adminDefault?.persona_id
          ? t("personas.admin.currentDefault", {
              name:
                rows.find((row) => row.id === adminDefault.persona_id)?.name ??
                t("personas.editor.default.unknown"),
            })
          : t("personas.admin.noDefault")}
      </p>

      {notice ? (
        <p role="status" className="rounded-[var(--as-radius)] border border-[var(--as-border)] bg-[var(--as-muted)] px-3 py-2 text-sm">
          {notice}
        </p>
      ) : null}

      <PersonaCardGrid
        personas={items}
        onOpen={(item) => navigate(`/settings/personas-admin/${item.id}`)}
        onCreate={() => navigate("/settings/personas-admin/new")}
        onDuplicate={(item) => {
          const persona = findPersona(item);
          if (persona) void duplicate(persona);
        }}
        onSetDefault={(item) => {
          const persona = findPersona(item);
          if (persona) void makeDefault(persona);
        }}
        onArchive={(item) => {
          const persona = findPersona(item);
          if (persona) setArchiveTarget(persona);
        }}
        onVersionHistory={(item) =>
          navigate(`/settings/personas-admin/${item.id}#history`)
        }
        renderActions={(item) => {
          const persona = findPersona(item);
          if (!persona) return null;
          const archived = persona.status === "archived";
          const publishable =
            !archived && (persona.status === "draft" || persona.has_draft);
          const isLockedDefault = Boolean(
            adminDefault?.locked && adminDefault.persona_id === persona.id,
          );
          return (
            <>
              {publishable ? (
                <Button
                  type="button"
                  size="icon"
                  variant="ghost"
                  className="size-8 rounded-[var(--as-radius-sm)] max-sm:size-11"
                  aria-label={t("personas.admin.publishLabel", { name: persona.name })}
                  title={t("personas.admin.publishLabel", { name: persona.name })}
                  disabled={busy === `publish-${persona.id}`}
                  onClick={() => void openPublish(persona)}
                >
                  <Send className="size-4" aria-hidden />
                </Button>
              ) : null}
              {adminDefault?.persona_id === persona.id ? (
                <Button
                  type="button"
                  size="icon"
                  variant="ghost"
                  className="size-8 rounded-[var(--as-radius-sm)] max-sm:size-11"
                  aria-label={
                    isLockedDefault
                      ? t("personas.list.unlockNamed")
                      : t("personas.list.lockNamed", { name: persona.name })
                  }
                  title={
                    isLockedDefault
                      ? t("personas.list.unlockNamed")
                      : t("personas.list.lockNamed", { name: persona.name })
                  }
                  disabled={busy === "lock"}
                  onClick={() => setLockOpen(true)}
                >
                  {isLockedDefault ? (
                    <LockOpen className="size-4" aria-hidden />
                  ) : (
                    <Lock className="size-4" aria-hidden />
                  )}
                </Button>
              ) : null}
            </>
          );
        }}
        busyAction={busyActionFor}
        loading={loading}
        error={error}
        onRetry={() => void load()}
        emptyLabel={hasActiveFilter ? t("personas.list.noResults") : t("personas.admin.empty")}
        searchable
        searchValue={query}
        onSearchChange={(value) => {
          setQuery(value);
          setPage(1);
        }}
        selectedTags={tagFilter}
        onSelectedTagsChange={(tags) => {
          setTagFilter(tags);
          setPage(1);
        }}
        labels={labels}
        icons={{
          empty: UsersRound,
          create: Plus,
          duplicate: Copy,
          setDefault: Star,
          archive: Archive,
        }}
        toolbar={
          <div
            data-testid="personas-admin-filter-bar"
            className="flex min-w-0 flex-wrap items-end gap-3"
          >
            <div className="min-w-44 flex-1 sm:max-w-56">
              <Combobox
                label={t("personas.list.statusFilter")}
                options={statusOptions}
                value={statusFilter}
                onChange={(value) => {
                  setStatusFilter(value || "all");
                  setPage(1);
                }}
              />
            </div>
            {tagOptions.length > 0 ? (
              <div className="min-w-44 flex-1 sm:max-w-64">
                <ComboboxMulti
                  label={t("personas.list.filterByTags")}
                  options={tagOptions}
                  value={tagFilter}
                  onChange={(values) => {
                    setTagFilter(values);
                    setPage(1);
                  }}
                  placeholder={t("personas.list.filterByTags")}
                  searchLabel={t("personas.list.filterByTags")}
                  searchPlaceholder={t("personas.list.filterByTags")}
                  emptyLabel={t("personas.list.noResults")}
                />
              </div>
            ) : null}
          </div>
        }
        footer={
          <div
            data-testid="personas-admin-pagination"
            className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--as-muted-fg)]"
          >
            <span>
              {t("personas.list.count", {
                shown: pageRows.length,
                total: filtered.length,
              })}
            </span>
            <span className="flex items-center gap-2">
              <span>
                {t("personas.list.page", {
                  current: safePage,
                  totalPages,
                })}
              </span>
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="max-sm:min-h-11"
                disabled={safePage <= 1}
                onClick={() => setPage(Math.max(1, safePage - 1))}
              >
                {t("personas.list.previous")}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="max-sm:min-h-11"
                disabled={safePage >= totalPages}
                onClick={() => setPage(Math.min(totalPages, safePage + 1))}
              >
                {t("personas.list.next")}
              </Button>
            </span>
          </div>
        }
      />

      <p className="flex items-center gap-1 text-xs text-[var(--as-muted-fg)]">
        <ArrowUpRight className="h-3 w-3" aria-hidden />
        {t("personas.admin.auditHint")}
      </p>

      <PersonaPublishDialog
        open={publishTarget !== null}
        onOpenChange={(open) => {
          if (!open) setPublishTarget(null);
        }}
        diff={
          publishTarget ? (
            <div className="space-y-3">
              <PersonaPublishReviewAck
                locales={publishUnreviewedMachine}
                checked={publishReviewAck}
                onCheckedChange={setPublishReviewAck}
              />
              <PersonaDiffSections
                diff={publishTarget.diff}
              promptSlot={
                publishTarget.compare ? (
                  <TextDiffView
                    original={publishTarget.compare.original}
                    suggested={publishTarget.compare.suggested}
                    labels={{
                      original: t("personas.editor.history.diffOriginal"),
                      suggested: t("personas.editor.history.diffSuggested"),
                      unchangedLines: (count) =>
                        t("personas.editor.history.unchangedLines", { count }),
                      showLess: t("personas.editor.history.showLess"),
                      prevChange: t("personas.editor.history.prevChange"),
                      nextChange: t("personas.editor.history.nextChange"),
                      changePosition: (index, total) =>
                        t("personas.editor.history.changePosition", {
                          index,
                          total,
                        }),
                    }}
                    bodyClassName="max-h-64"
                  />
                ) : undefined
              }
              />
            </div>
          ) : undefined
        }
        changeNote={publishNote}
        onChangeNote={setPublishNote}
        noteRequired
        submitting={publishBusy}
        submitDisabled={
          !publishTarget ||
          (publishUnreviewedMachine.length > 0 && !publishReviewAck)
        }
        error={publishError}
        onSubmit={() => void confirmPublish()}
        labels={{
          title: t("personas.admin.publishTitle", {
            name: publishTarget?.persona.name ?? "",
          }),
          description: t("personas.admin.publishBody", {
            name: publishTarget?.persona.name ?? "",
          }),
          changeNoteLabel: t("personas.admin.publishNote"),
          changeNotePlaceholder: t("personas.editor.publishChangeNotePlaceholder"),
          changeNoteRequired: t("personas.editor.publishNoteRequired"),
          dirtyNotice: (reason) =>
            t("personas.editor.publishDirtyNoticeWithReason", {
              reason: reason ?? "",
            }),
          diffLabel: t("personas.editor.publishDiff"),
          diffEmpty: t("personas.editor.publishDiffEmpty"),
          publish: t("personas.admin.publishConfirm"),
          cancel: t("personas.editor.cancel"),
          close: t("personas.editor.publishClose"),
        }}
      />

      <ConfirmationModal
        open={archiveTarget !== null}
        onOpenChange={(open) => {
          if (!open) setArchiveTarget(null);
        }}
        title={t("personas.admin.archiveTitle", { name: archiveTarget?.name ?? "" })}
        description={t("personas.admin.archiveBody", { name: archiveTarget?.name ?? "" })}
        confirmLabel={t("personas.admin.archive")}
        cancelLabel={t("personas.editor.cancel")}
        busy={busy?.startsWith("archive-") ?? false}
        typedEcho={
          archiveTarget
            ? {
                label: t("personas.admin.deleteEcho", { name: archiveTarget.name }),
                expected: archiveTarget.name,
                placeholder: archiveTarget.name,
              }
            : undefined
        }
        onConfirm={() => void confirmArchive()}
      />

      <ConfirmationModal
        open={lockOpen}
        onOpenChange={setLockOpen}
        title={
          adminDefault?.locked
            ? t("personas.admin.unlockTitle")
            : t("personas.admin.lockTitle")
        }
        description={
          adminDefault?.locked
            ? t("personas.admin.unlockBody")
            : t("personas.admin.lockBody")
        }
        confirmLabel={
          adminDefault?.locked
            ? t("personas.admin.unlockDefault")
            : t("personas.admin.lockDefault")
        }
        cancelLabel={t("personas.editor.cancel")}
        busy={busy === "lock"}
        onConfirm={() => void toggleLock()}
      />
    </div>
  );
}

export default PersonasAdmin;
