import { useCallback, useEffect, useMemo, useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  Archive,
  ArrowUpRight,
  Copy,
  Lock,
  LockOpen,
  Pencil,
  Plus,
  Send,
  Sparkles,
  Star,
  Trash2,
  UsersRound,
} from "lucide-react";

import {
  Badge,
  Button,
  ConfirmationModal,
  FormModal,
  SettingsPageHeader,
} from "@neuronection/assistant-ui";
import {
  AdminResourceTable,
  type AdminResourceColumn,
  type AdminResourceFilter,
  type AdminResourceRow,
} from "@neuronection/assistant-ui/admin-resource-table";

import {
  archivePersona,
  asPersonaApiError,
  createAdminPersona,
  diffPersonaVersion,
  fetchAdminDefault,
  fetchAdminPersona,
  listAdminPersonas,
  publishPersona,
  setAdminDefault,
  setAdminDefaultLock,
  type Persona,
  type PersonaCreate,
  type PersonaDefault,
  type PersonaVersionDiff,
} from "@/api/personas";
import { useAuthStore } from "@/stores/authStore";
import { useToastStore } from "@/stores/toastStore";
import {
  personaIcon,
  personaStatus,
} from "@/components/settings/personas/personaMeta";

const PAGE_SIZE = 20;

type PublishTarget = {
  persona: Persona;
  diff: PersonaVersionDiff;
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
  const [page, setPage] = useState(1);
  const [deleteTarget, setDeleteTarget] = useState<Persona | null>(null);
  const [archiveTarget, setArchiveTarget] = useState<Persona | null>(null);
  const [lockOpen, setLockOpen] = useState(false);
  const [publishTarget, setPublishTarget] = useState<PublishTarget | null>(null);
  const [publishNote, setPublishNote] = useState("");
  const [publishBusy, setPublishBusy] = useState(false);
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

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return rows.filter((row) => {
      if (statusFilter !== "all" && row.status !== statusFilter) return false;
      if (!needle) return true;
      return (
        row.name.toLowerCase().includes(needle) ||
        row.description.toLowerCase().includes(needle)
      );
    });
  }, [query, rows, statusFilter]);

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
  ];

  const tableRows: AdminResourceRow[] = pageRows.map((persona) => {
    const Icon = personaIcon(persona.icon) ?? Sparkles;
    const status = personaStatus(persona.status);
    return {
      id: persona.id,
      label: persona.name,
      isDefault: persona.is_default,
      status: status
        ? {
            label: t(`personas.status.${status}`),
            variant:
              persona.status === "published"
                ? "success"
                : persona.status === "archived"
                  ? "secondary"
                  : "warning",
          }
        : undefined,
      scope: {
        label: t("personas.scope.system"),
        variant: "outline",
      },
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
    } satisfies AdminResourceRow;
  });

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
      const diff = await diffPersonaVersion(persona.id, latest.version);
      setPublishTarget({ persona, diff });
      setPublishNote("");
    } catch (err) {
      setNotice(asPersonaApiError(err).message);
    } finally {
      setBusy(null);
    }
  };

  const confirmPublish = async () => {
    if (!publishTarget) return;
    setPublishBusy(true);
    try {
      await publishPersona(publishTarget.persona.id, {
        change_note: publishNote.trim(),
        confirm_diff_hash: publishTarget.diff.diff_hash,
      });
      setPublishTarget(null);
      setNotice(t("personas.list.notice.published", { name: publishTarget.persona.name }));
      await load();
    } catch (err) {
      setNotice(asPersonaApiError(err).message);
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

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setBusy(`delete-${deleteTarget.id}`);
    try {
      await archivePersona(deleteTarget.id);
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

  const duplicate = async (persona: Persona) => {
    setBusy(`duplicate-${persona.id}`);
    setNotice(null);
    try {
      const detail = await fetchAdminPersona(persona.id);
      const version = detail.current_version;
      if (!version) {
        setNotice(t("personas.editor.notice.noVersion"));
        return;
      }
      const copy = await createAdminPersona({
        name: t("personas.editor.duplicateName", { name: persona.name }).slice(0, 40),
        description: detail.description,
        icon: detail.icon as PersonaCreate["icon"],
        accent: detail.accent as PersonaCreate["accent"],
        prompt_template: version.prompt_template,
        default_locale: version.default_locale,
        response_language: version.response_language,
        language_notes: version.language_notes,
        generation_config: version.generation_config,
        copyable: detail.copyable,
        tool_rules: (detail.tools ?? []).map((row) => ({
          tool_key: row.tool_key,
          mode: row.mode as "inherit" | "allow" | "deny",
        })),
        skill_defaults: (detail.skills ?? []).map((row) => ({
          skill_key: row.skill_key,
          skill_version_id: row.skill_version_id ?? null,
          activation: row.activation as "always" | "available" | "manual" | "off",
          variables: Object.fromEntries(
            Object.entries(row.variables ?? {}).map(([key, value]) => [key, String(value)]),
          ),
          priority: row.priority ?? 0,
        })),
        locales: (detail.locales ?? []).map((row) => ({
          locale: row.locale,
          name: row.name,
          description: row.description,
          language_notes: row.language_notes,
        })),
      });
      setNotice(t("personas.list.notice.duplicated", { name: copy.name }));
      await load();
    } catch (err) {
      setNotice(asPersonaApiError(err).message);
    } finally {
      setBusy(null);
    }
  };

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
            <Button type="button" size="sm" onClick={() => navigate("/settings/personas-admin/new")}>
              <Plus className="h-4 w-4" aria-hidden />
              {t("personas.admin.new")}
            </Button>
            {adminDefault?.persona_id ? (
              <Button
                type="button"
                size="sm"
                variant="outline"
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

      <AdminResourceTable
        caption={t("personas.admin.caption")}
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
          setPage(1);
        }}
        loading={loading}
        error={error}
        onRetry={() => void load()}
        emptyIcon={UsersRound}
        labels={{
          searchLabel: t("personas.list.search"),
          searchPlaceholder: t("personas.list.searchPlaceholder"),
          filtersLabel: t("personas.list.filters"),
          actions: t("personas.list.actions"),
          status: t("personas.list.status"),
          scope: t("personas.list.scope"),
          defaultBadge: t("personas.list.defaultBadge"),
          empty: t("personas.admin.empty"),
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
          const archived = persona.status === "archived";
          return (
            <>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                aria-label={t("personas.list.editLabel", { name: persona.name })}
                onClick={() => navigate(`/settings/personas-admin/${persona.id}`)}
              >
                <Pencil className="h-4 w-4" aria-hidden />
                {t("personas.list.edit")}
              </Button>
              {!archived ? (
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  aria-label={t("personas.admin.publishLabel", { name: persona.name })}
                  disabled={busy === `publish-${persona.id}`}
                  onClick={() => void openPublish(persona)}
                >
                  <Send className="h-4 w-4" aria-hidden />
                  {t("personas.admin.publish")}
                </Button>
              ) : null}
              {!persona.is_default && !archived ? (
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
              {!archived ? (
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  aria-label={t("personas.admin.archiveLabel", { name: persona.name })}
                  onClick={() => setArchiveTarget(persona)}
                >
                  <Archive className="h-4 w-4" aria-hidden />
                  {t("personas.admin.archive")}
                </Button>
              ) : null}
              <Button
                type="button"
                size="sm"
                variant="ghost"
                aria-label={t("personas.list.duplicateLabel", { name: persona.name })}
                disabled={busy === `duplicate-${persona.id}`}
                onClick={() => void duplicate(persona)}
              >
                <Copy className="h-4 w-4" aria-hidden />
                {t("personas.list.duplicate")}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                className="text-[var(--as-danger)]"
                aria-label={t("personas.admin.deleteLabel", { name: persona.name })}
                onClick={() => setDeleteTarget(persona)}
              >
                <Trash2 className="h-4 w-4" aria-hidden />
                {t("personas.admin.delete")}
              </Button>
            </>
          );
        }}
      />

      <p className="flex items-center gap-1 text-xs text-[var(--as-muted-fg)]">
        <ArrowUpRight className="h-3 w-3" aria-hidden />
        {t("personas.admin.auditHint")}
      </p>

      <FormModal
        open={publishTarget !== null}
        onOpenChange={(open) => {
          if (!open) setPublishTarget(null);
        }}
        title={t("personas.admin.publishTitle")}
        description={t("personas.admin.publishBody", {
          name: publishTarget?.persona.name ?? "",
        })}
        icon={Send}
        onSubmit={() => void confirmPublish()}
        submitting={publishBusy}
        submitDisabled={publishNote.trim().length === 0}
        submitLabel={t("personas.admin.publishConfirm")}
        cancelLabel={t("personas.editor.cancel")}
        size="lg"
      >
        <p className="text-sm text-[var(--as-muted-fg)]">
          {t("personas.editor.publishAudience")}
        </p>
        <p className="mt-1 text-sm">
          {t("personas.editor.publishVersion", {
            version: String(publishTarget?.diff.to_version ?? ""),
          })}
        </p>
        <pre className="mt-3 max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-[var(--as-radius)] border border-[var(--as-border)] bg-[var(--as-surface-raised)] p-2 font-mono text-xs">
          {publishTarget?.diff.prompt_diff || t("personas.editor.history.noDiff")}
        </pre>
        <label className="mt-3 block space-y-1 text-sm">
          <span className="font-medium text-[var(--as-fg)]">
            {t("personas.admin.publishNote")}
          </span>
          <textarea
            value={publishNote}
            onChange={(event) => setPublishNote(event.target.value)}
            rows={3}
            maxLength={500}
            required
            className="w-full rounded-[var(--as-radius)] border border-[var(--as-border)] bg-[var(--as-surface)] p-2 text-sm text-[var(--as-fg)]"
          />
        </label>
      </FormModal>

      <ConfirmationModal
        open={archiveTarget !== null}
        onOpenChange={(open) => {
          if (!open) setArchiveTarget(null);
        }}
        title={t("personas.admin.archiveTitle")}
        description={t("personas.admin.archiveBody", { name: archiveTarget?.name ?? "" })}
        confirmLabel={t("personas.admin.archive")}
        cancelLabel={t("personas.editor.cancel")}
        busy={busy?.startsWith("archive-") ?? false}
        onConfirm={() => void confirmArchive()}
      />

      <ConfirmationModal
        open={deleteTarget !== null}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null);
        }}
        title={t("personas.admin.deleteTitle")}
        description={t("personas.admin.deleteBody", { name: deleteTarget?.name ?? "" })}
        confirmLabel={t("personas.admin.delete")}
        cancelLabel={t("personas.editor.cancel")}
        destructive
        busy={busy?.startsWith("delete-") ?? false}
        typedEcho={
          deleteTarget
            ? {
                label: t("personas.admin.deleteEcho", { name: deleteTarget.name }),
                expected: deleteTarget.name,
                placeholder: deleteTarget.name,
              }
            : undefined
        }
        onConfirm={() => void confirmDelete()}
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
