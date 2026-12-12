import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Pencil, Plus, Repeat, Star, Sparkles, Trash2, UsersRound } from "lucide-react";
import {
  Button,
  ConfirmationModal,
  SettingsPageHeader,
} from "@neuronection/assistant-ui";
import {
  AdminResourceTable,
  type AdminResourceBadge,
  type AdminResourceColumn,
  type AdminResourceFilter,
  type AdminResourceRow,
} from "@neuronection/assistant-ui/admin-resource-table";

import {
  asPersonaApiError,
  deletePersona,
  duplicatePersona,
  fetchPersonas,
  setPersonaDefault,
  type Persona,
} from "@/api/personas";
import {
  personaIcon,
  personaScopeKind,
  personaStatus,
} from "@/components/settings/personas/personaMeta";

const PAGE_SIZE = 20;

function statusBadge(t: (key: string) => string, status: string): AdminResourceBadge | undefined {
  if (!personaStatus(status)) return undefined;
  return {
    label: t(`personas.status.${status}`),
    variant:
      status === "published" ? "success" : status === "archived" ? "secondary" : "warning",
  };
}

function scopeBadge(
  t: (key: string) => string,
  persona: Persona,
): AdminResourceBadge {
  return {
    label: t(`personas.scope.${personaScopeKind(persona)}`),
    variant: personaScopeKind(persona) === "user" ? "default" : "outline",
  };
}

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

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return rows.filter((row) => {
      if (statusFilter !== "all" && row.status !== statusFilter) return false;
      if (scopeFilter !== "all" && personaScopeKind(row) !== scopeFilter) return false;
      if (!needle) return true;
      return (
        row.name.toLowerCase().includes(needle) ||
        row.description.toLowerCase().includes(needle)
      );
    });
  }, [query, rows, scopeFilter, statusFilter]);

  const pageRows = filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  const columns: AdminResourceColumn[] = [
    { key: "name", label: t("personas.list.name") },
    { key: "updated", label: t("personas.list.updated") },
  ];

  const filters: AdminResourceFilter[] = [
    {
      key: "status",
      label: t("personas.list.statusFilter"),
      value: statusFilter,
      options: [
        { value: "all", label: t("personas.list.allStatuses") },
        { value: "draft", label: t("personas.status.draft") },
        { value: "published", label: t("personas.status.published") },
        { value: "archived", label: t("personas.status.archived") },
      ],
    },
    {
      key: "scope",
      label: t("personas.list.scopeFilter"),
      value: scopeFilter,
      options: [
        { value: "all", label: t("personas.list.allScopes") },
        { value: "user", label: t("personas.scope.user") },
        { value: "organization", label: t("personas.scope.organization") },
        { value: "builtin", label: t("personas.scope.builtin") },
      ],
    },
  ];

  const tableRows: AdminResourceRow[] = pageRows.map((persona) => {
    const Icon = personaIcon(persona.icon) ?? Sparkles;
    return {
      id: persona.id,
      label: persona.name,
      isDefault: persona.is_default,
      status: statusBadge(t, persona.status),
      scope: scopeBadge(t, persona),
      cells: {
        name: (
          <div className="flex items-start gap-2">
            <span className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-[var(--as-radius)] bg-[color-mix(in_srgb,var(--as-primary)_12%,var(--as-surface-raised))] text-[var(--as-primary)]">
              <Icon className="h-4 w-4" aria-hidden />
            </span>
            <div className="min-w-0">
              <p className="font-medium text-[var(--as-fg)]">
                <bdi>{persona.name}</bdi>
              </p>
              {persona.description ? (
                <p className="text-xs text-[var(--as-muted-fg)]">
                  <bdi>{persona.description}</bdi>
                </p>
              ) : null}
            </div>
          </div>
        ),
        updated: (
          <span className="text-xs text-[var(--as-muted-fg)]">
            {new Date(persona.updated_at).toLocaleDateString()}
          </span>
        ),
      },
    };
  });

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

  return (
    <div className="ca-settings space-y-5" data-testid="settings-personas">
      <SettingsPageHeader
        icon={UsersRound}
        title={t("personas.list.title")}
        description={t("personas.list.description")}
        actions={
          <Button type="button" size="sm" onClick={() => navigate("/settings/personas/new")}>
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

      <AdminResourceTable
        caption={t("personas.list.caption")}
        columns={columns}
        rows={tableRows}
        query={query}
        total={filtered.length}
        page={page}
        pageSize={PAGE_SIZE}
        onQueryChange={(value) => {
          setQuery(value);
          setPage(1);
        }}
        onPageChange={setPage}
        filters={filters}
        onFilterChange={(key, value) => {
          if (key === "status") setStatusFilter(value);
          if (key === "scope") setScopeFilter(value);
          setPage(1);
        }}
        loading={loading}
        error={error}
        onRetry={() => void load()}
        emptyIcon={Sparkles}
        labels={{
          searchLabel: t("personas.list.search"),
          searchPlaceholder: t("personas.list.searchPlaceholder"),
          filtersLabel: t("personas.list.filters"),
          actions: t("personas.list.actions"),
          status: t("personas.list.status"),
          scope: t("personas.list.scope"),
          defaultBadge: t("personas.list.defaultBadge"),
          empty: t("personas.list.empty"),
          emptyFiltered: t("personas.list.emptyFiltered"),
          loading: t("personas.list.loading"),
          resultCount: (shown, total) => t("personas.list.count", { shown, total }),
          previousPage: t("personas.list.previous"),
          nextPage: t("personas.list.next"),
          page: (current, totalPages) => t("personas.list.page", { current, totalPages }),
          retry: t("common.retry"),
        }}
        rowActions={(row) => {
          const persona = rows.find((entry) => entry.id === row.id);
          if (!persona) return null;
          const isMine = personaScopeKind(persona) === "user" && persona.is_mine;
          return (
            <>
              {isMine ? (
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  aria-label={t("personas.list.editLabel", { name: persona.name })}
                  onClick={() => navigate(`/settings/personas/${persona.id}`)}
                >
                  <Pencil className="h-4 w-4" aria-hidden />
                  {t("personas.list.edit")}
                </Button>
              ) : null}
              {persona.copyable ? (
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  aria-label={t("personas.list.duplicateLabel", { name: persona.name })}
                  disabled={busy === `duplicate-${persona.id}`}
                  onClick={() => void duplicate(persona)}
                >
                  <Repeat className="h-4 w-4" aria-hidden />
                  {t("personas.list.duplicate")}
                </Button>
              ) : null}
              {!persona.is_default && persona.status !== "archived" ? (
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  aria-label={t("personas.list.defaultLabel", { name: persona.name })}
                  disabled={busy === `default-${persona.id}`}
                  onClick={() => void makeDefault(persona)}
                >
                  <Star className="h-4 w-4" aria-hidden />
                  {t("personas.list.makeDefault")}
                </Button>
              ) : null}
              {isMine ? (
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  className="text-[var(--as-danger)]"
                  aria-label={t("personas.list.deleteLabel", { name: persona.name })}
                  onClick={() => setDeleteTarget(persona)}
                >
                  <Trash2 className="h-4 w-4" aria-hidden />
                  {t("personas.list.delete")}
                </Button>
              ) : null}
            </>
          );
        }}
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
