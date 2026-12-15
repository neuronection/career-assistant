import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Plus, Sparkles, UsersRound } from "lucide-react";
import {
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
  asPersonaApiError,
  deletePersona,
  duplicatePersona,
  fetchPersonas,
  setPersonaDefault,
  type Persona,
} from "@/api/personas";
import {
  personaToCardItem,
} from "@/components/settings/personas/personaAdapter";
import {
  personaScopeKind,
} from "@/components/settings/personas/personaMeta";

const PAGE_SIZE = 20;

export function Personas() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [rows, setRows] = useState<Persona[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [scopeFilter, setScopeFilter] = useState("all");
  const [tagFilter, setTagFilter] = useState<string[]>([]);
  const [page, setPage] = useState(1);
  const [deleteTarget, setDeleteTarget] = useState<Persona | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setRows(await fetchPersonas());
    } catch (err) {
      setError(asPersonaApiError(err).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const scopeOptions = useMemo(
    () => [
      { value: "all", label: t("personas.list.allScopes") },
      { value: "user", label: t("personas.scope.user") },
      { value: "organization", label: t("personas.scope.organization") },
      { value: "builtin", label: t("personas.scope.builtin") },
    ],
    [t],
  );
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
      if (scopeFilter !== "all" && personaScopeKind(row) !== scopeFilter) return false;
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
  }, [query, rows, scopeFilter, statusFilter, tagFilter]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const pageRows = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  const items = useMemo(
    () =>
      pageRows.map((persona) => personaToCardItem(persona, { t })),
    [pageRows, t],
  );

  const busyActionFor = useCallback(
    (persona: PersonaCardItem) => {
      if (!busy) return null;
      const [action, id] = busy.split(/-(.*)/s);
      return id === persona.id ? action : null;
    },
    [busy],
  );

  const makeDefault = async (persona: Persona) => {
    setBusy(`default-${persona.id}`);
    setNotice(null);
    try {
      await setPersonaDefault(persona.id);
      setNotice(t("personas.list.notice.default", { name: persona.name }));
      await load();
    } catch (err) {
      const personaError = asPersonaApiError(err);
      setNotice(
        personaError.code === "default_locked"
          ? t("personas.editor.defaultLocked")
          : personaError.message,
      );
    } finally {
      setBusy(null);
    }
  };

  const duplicate = async (persona: Persona) => {
    setBusy(`duplicate-${persona.id}`);
    setNotice(null);
    try {
      const copy = await duplicatePersona(persona.id);
      const dropped = copy.dropped_tool_keys ?? [];
      setNotice(
        dropped.length > 0
          ? t("personas.list.notice.duplicatedDropped", {
              name: copy.name,
              tools: dropped.join(", "),
            })
          : t("personas.list.notice.duplicated", { name: copy.name }),
      );
      await load();
    } catch (err) {
      setNotice(asPersonaApiError(err).message);
    } finally {
      setBusy(null);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setBusy(`delete-${deleteTarget.id}`);
    try {
      await deletePersona(deleteTarget.id);
      setDeleteTarget(null);
      setNotice(t("personas.list.notice.deleted", { name: deleteTarget.name }));
      await load();
    } catch (err) {
      setNotice(asPersonaApiError(err).message);
      setDeleteTarget(null);
    } finally {
      setBusy(null);
    }
  };

  const findPersona = (item: PersonaCardItem) =>
    rows.find((entry) => entry.id === item.id);

  const hasActiveFilter =
    query.trim().length > 0 ||
    statusFilter !== "all" ||
    scopeFilter !== "all" ||
    tagFilter.length > 0;

  const labels = useMemo(
    () => ({
      gridLabel: t("personas.list.title"),
      loading: t("personas.list.loading"),
      empty: t("personas.list.empty"),
      emptyDescription: t("personas.list.emptyDescription"),
      noResults: t("personas.list.noResults"),
      noResultsDescription: t("personas.list.noResultsDescription"),
      create: t("personas.list.new"),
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
      deleteNamed: (name: string) => t("personas.list.deleteLabel", { name }),
      archiveNamed: (name: string) => t("personas.admin.archiveLabel", { name }),
      publishNamed: (name: string) => t("personas.admin.publishLabel", { name }),
      lockNamed: (name: string) => t("personas.list.lockNamed", { name }),
      unlockNamed: (name: string) => t("personas.list.unlockNamed", { name }),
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

  return (
    <div className="ca-settings space-y-5" data-testid="settings-personas">
      <SettingsPageHeader
        icon={UsersRound}
        title={t("personas.list.title")}
        description={t("personas.list.description")}
        actions={
          <Button
            type="button"
            size="sm"
            className="max-sm:min-h-11"
            onClick={() => navigate("/settings/personas/new")}
          >
            <Plus className="h-4 w-4" aria-hidden />
            {t("personas.list.new")}
          </Button>
        }
      />

      {notice ? (
        <p role="status" className="rounded-[var(--as-radius)] border border-[var(--as-border)] bg-[var(--as-muted)] px-3 py-2 text-sm">
          {notice}
        </p>
      ) : null}

      <PersonaCardGrid
        personas={items}
        onOpen={(item) => navigate(`/settings/personas/${item.id}`)}
        onCreate={() => navigate("/settings/personas/new")}
        onDuplicate={(item) => {
          const persona = findPersona(item);
          if (persona) void duplicate(persona);
        }}
        onSetDefault={(item) => {
          const persona = findPersona(item);
          if (persona) void makeDefault(persona);
        }}
        onDelete={(item) => {
          const persona = findPersona(item);
          if (persona) setDeleteTarget(persona);
        }}
        onVersionHistory={(item) => navigate(`/settings/personas/${item.id}#history`)}
        busyAction={busyActionFor}
        loading={loading}
        error={error}
        onRetry={() => void load()}
        emptyLabel={hasActiveFilter ? t("personas.list.noResults") : t("personas.list.empty")}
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
        icons={{ empty: Sparkles, create: Plus }}
        toolbar={
          <div
            data-testid="personas-filter-bar"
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
            <div className="min-w-44 flex-1 sm:max-w-56">
              <Combobox
                label={t("personas.list.scopeFilter")}
                options={scopeOptions}
                value={scopeFilter}
                onChange={(value) => {
                  setScopeFilter(value || "all");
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
            data-testid="personas-pagination"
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

      <ConfirmationModal
        open={deleteTarget !== null}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null);
        }}
        title={t("personas.list.deleteTitle")}
        description={t("personas.list.deleteBody", { name: deleteTarget?.name ?? "" })}
        confirmLabel={t("personas.list.delete")}
        cancelLabel={t("personas.editor.cancel")}
        destructive
        busy={busy?.startsWith("delete-") ?? false}
        typedEcho={
          deleteTarget
            ? {
                label: t("personas.list.deleteEcho", { name: deleteTarget.name }),
                expected: deleteTarget.name,
                placeholder: deleteTarget.name,
              }
            : undefined
        }
        onConfirm={() => void confirmDelete()}
      />
    </div>
  );
}

export default Personas;
