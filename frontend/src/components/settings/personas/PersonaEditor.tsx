import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Navigate, useLocation, useNavigate, useParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  ArrowLeft,
  Archive,
  Braces,
  Copy,
  ExternalLink,
  Eye,
  EyeOff,
  History,
  Info,
  Lock,
  LockOpen,
  RefreshCw,
  RotateCcw,
  Send,
  Sparkles,
  Trash2,
} from "lucide-react";
import {
  Badge,
  Button,
  ConfirmationModal,
  Input,
  SettingsPageHeader,
  SwitchRow,
  TemplatePromptField,
} from "@neuronection/assistant-ui";
import { AdminResourceEditor } from "@neuronection/assistant-ui/admin-resource-editor";
import { Combobox } from "@neuronection/assistant-ui/combobox";
import {
  PERSONA_DESCRIPTION_MAX,
  PERSONA_LANGUAGE_NOTES_MAX,
  PERSONA_LOCALE_DESCRIPTION_MAX,
  PERSONA_LOCALE_LANGUAGE_NOTES_MAX,
  PERSONA_LOCALE_NAME_MAX,
  PERSONA_NAME_MAX,
  PersonaAccentPicker,
  PersonaAvatarPicker,
  PersonaIconPicker,
  PersonaImageError,
  PersonaResponseLanguageField,
  PersonaTagEditor,
  type PersonaMediaValue,
  type PersonaUploadHandler,
} from "@neuronection/assistant-ui/persona-fields";
import { PersonaLocalesEditor } from "@neuronection/assistant-ui/persona-locales";
import {
  PersonaPublishDialog,
  PersonaVersionHistory,
  type PersonaVersion as LibraryPersonaVersion,
} from "@neuronection/assistant-ui/persona-version-history";
import { Skeleton } from "@neuronection/assistant-ui/skeleton";
import { TextDiffView } from "@neuronection/assistant-ui/text-diff-view";
import { Textarea } from "@neuronection/assistant-ui/textarea";
import { localeOptions } from "@neuronection/assistant-ui/languages";

import {
  archivePersona,
  asPersonaApiError,
  createAdminPersona,
  createPersona,
  deletePersona,
  diffPersonaVersion,
  discardAdminDraft,
  duplicateAdminPersona,
  duplicatePersona,
  fetchAdminDefault,
  fetchAdminPersona,
  fetchPersona,
  fetchPersonaBootstrap,
  fetchPersonaDefault,
  fetchPersonas,
  fetchSkillPacks,
  listAdminPersonas,
  localizeAdminPersona,
  localizePersona,
  previewAdminPersona,
  publishPersona,
  restorePersonaVersion,
  reviewAdminLocale,
  setAdminDefault,
  setAdminDefaultLock,
  setPersonaDefault,
  updateAdminPersona,
  updatePersona,
  uploadPersonaMedia,
  PERSONA_MEDIA_UPLOAD_MAX_BYTES,
  type PersonaLocale,
  type Persona,
  type PersonaCreate,
  type PersonaDefault,
  type PersonaDetail,
  type PersonaLocalizePayload,
  type PersonaSkillPack,
  type PersonaToolCatalogEntry,
  type PersonaVersionDiff,
} from "@/api/personas";
import { SettingsSectionCard } from "@/components/settings/SettingsSectionCard";
import { useAuthStore } from "@/stores/authStore";
import { PersonaDiffSections } from "@/components/settings/personas/PersonaDiffSections";
import {
  PersonaToolMatrix,
  type PersonaToolRuleDraft,
  type PersonaToolRuleMode,
} from "@/components/settings/personas/PersonaToolMatrix";
import {
  libraryAvatarToApi,
  apiAvatarToLibrary,
  apiTagsToLibrary,
  libraryTagsToApi,
} from "@/components/settings/personas/personaAdapter";
import { buildPersonaPack } from "@/components/settings/personas/personaPack";
import { PersonaGenerateLocalesDialog } from "@/components/settings/personas/PersonaGenerateLocalesDialog";
import { PersonaPublishReviewAck } from "@/components/settings/personas/PersonaPublishReviewAck";
import {
  personaAccent,
  personaIcon,
  personaIconOptions,
  personaScopeKind,
  personaStatus,
} from "@/components/settings/personas/personaMeta";
import type { PersonaTag as LibraryTag } from "@neuronection/assistant-ui/persona-fields";

export const PRODUCT_LOCALES = ["en", "de", "el", "es", "fr", "zh-Hans"] as const;

/** Mirrors `backend/app/schemas/personas.py::LOCALE_PATTERN` (2–35 chars). */
export const LOCALE_PATTERN = /^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$/;

export function isValidLocaleTag(value: string): boolean {
  return value.length >= 2 && value.length <= 35 && LOCALE_PATTERN.test(value);
}

/** Mirrors backend `normalize_name`: NFKC + casefold + whitespace collapse. */
export function normalizePersonaName(value: string): string {
  return value
    .normalize("NFKC")
    .toLowerCase()
    .replace(/ß/g, "ss")
    .replace(/ς/g, "σ")
    .replace(/\s+/g, " ")
    .trim();
}

/** The restricted template allowlist (mirrors `app/ai/personas/variables.py`). */
export const PERSONA_VARIABLES = [
  "now",
  "today",
  "time",
  "timezone",
  "day_of_week",
  "locale",
  "ui_locale",
  "user.display_name",
  "user.first_name",
  "product.name",
  "product.version",
  "conversation.title",
  "response_language",
  "profile.headline",
  "page.route",
] as const;

const SAMPLE_VALUES: Record<string, string> = {
  now: "2026-01-15T09:00:00",
  today: "2026-01-15",
  time: "09:00",
  timezone: "UTC",
  day_of_week: "Thursday",
  locale: "en",
  ui_locale: "en",
  "user.display_name": "Alex Rivera",
  "user.first_name": "Alex",
  "product.name": "Career Assistant",
  "product.version": "0.22",
  "conversation.title": "Interview preparation",
  response_language: "English",
  "profile.headline": "Product designer",
  "page.route": "/chat",
};

const PROMPT_SOFT_MAX = 4_000;
const PROMPT_HARD_MAX = 8_192;
const TOKEN_RE = /\{\{[ \t\n\r\f\v]*([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)[ \t\n\r\f\v]*\}\}/g;

export type PersonaEditorScope = "user" | "system";

export interface PersonaEditorProps {
  scope: PersonaEditorScope;
  personaId?: string;
}

interface LocaleDraft {
  locale: string;
  name: string;
  description: string;
  language_notes: string;
  status?: string;
  source?: string;
  revision?: number;
  reviewed_at?: string | null;
  reviewed_by?: string | null;
}

interface SkillDraft {
  skill_key: string;
  skill_version_id: string | null;
  activation: "always" | "available" | "manual" | "off";
  variables: Record<string, string>;
  priority: number;
}

interface EditorDraft {
  name: string;
  description: string;
  icon: string;
  accent: string;
  avatar: PersonaMediaValue;
  tags: LibraryTag[];
  promptTemplate: string;
  defaultLocale: string;
  responseLanguage: string;
  languageNotes: string;
  generationConfig: Record<string, unknown>;
  copyable: boolean;
  inheritTools: boolean;
  toolRules: PersonaToolRuleDraft[];
  skills: SkillDraft[];
  locales: LocaleDraft[];
}

type EditorErrors = Partial<
  Record<"name" | "description" | "prompt" | "languageNotes" | "tools" | "locales" | "skills", string>
>;

function emptyDraft(): EditorDraft {
  return {
    name: "",
    description: "",
    icon: "sparkles",
    accent: "neutral",
    avatar: null,
    tags: [],
    promptTemplate: "",
    defaultLocale: "en",
    responseLanguage: "auto",
    languageNotes: "",
    generationConfig: {},
    copyable: true,
    inheritTools: true,
    toolRules: [],
    skills: [],
    locales: [],
  };
}

function normalizeRuleMode(value: string): PersonaToolRuleMode {
  return value === "allow" || value === "deny" || value === "inherit"
    ? (value as PersonaToolRuleMode)
    : "inherit";
}

function draftFromDetail(detail: PersonaDetail): EditorDraft {
  const version = detail.current_version;
  const toolRules: PersonaToolRuleDraft[] = (detail.tools ?? []).map((row) => ({
    tool_key: row.tool_key,
    mode: normalizeRuleMode(row.mode),
  }));
  return {
    name: detail.name,
    description: detail.description,
    icon: detail.icon,
    accent: detail.accent,
    avatar: apiAvatarToLibrary(detail.avatar),
    tags: apiTagsToLibrary(detail.tags),
    promptTemplate: version?.prompt_template ?? "",
    defaultLocale: version?.default_locale ?? "en",
    responseLanguage: version?.response_language ?? "auto",
    languageNotes: version?.language_notes ?? "",
    generationConfig: { ...(version?.generation_config ?? {}) },
    copyable: detail.copyable,
    inheritTools: !toolRules.some((row) => row.mode !== "inherit"),
    toolRules,
    skills: (detail.skills ?? [])
      .filter((row) => row.available !== false)
      .map((row) => ({
        skill_key: row.skill_key,
        skill_version_id: row.skill_version_id ?? null,
        activation: (["always", "available", "manual", "off"].includes(row.activation)
          ? row.activation
          : "off") as SkillDraft["activation"],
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
      status: row.status,
      source: row.source,
      revision: row.revision,
      reviewed_at: row.reviewed_at,
      reviewed_by: row.reviewed_by,
    })),
  };
}

function draftPayload(draft: EditorDraft): PersonaCreate {
  return {
    name: draft.name.trim(),
    description: draft.description.trim(),
    icon: draft.icon as PersonaCreate["icon"],
    accent: draft.accent as PersonaCreate["accent"],
    avatar: libraryAvatarToApi(draft.avatar),
    tags: libraryTagsToApi(draft.tags),
    prompt_template: draft.promptTemplate,
    default_locale: draft.defaultLocale,
    response_language: draft.responseLanguage,
    language_notes: draft.languageNotes,
    generation_config: draft.generationConfig,
    copyable: draft.copyable,
    tool_rules: draft.toolRules.map((row) => ({
      tool_key: row.tool_key,
      mode: row.mode,
    })),
    skill_defaults: draft.skills
      .filter((skill) => skill.activation !== "off")
      .map((skill) => ({
        skill_key: skill.skill_key,
        skill_version_id: skill.skill_version_id,
        activation: skill.activation,
        variables: skill.variables,
        priority: skill.priority,
      })),
    locales: draft.locales
      .filter((row) => row.name.trim().length > 0)
      .map((row) => ({
        locale: row.locale,
        name: row.name.trim(),
        description: row.description.trim(),
        language_notes: row.language_notes,
        ...(row.source === "machine" ? { source: "machine" as const } : {}),
      })),
  };
}

function bytes(value: string): number {
  return new TextEncoder().encode(value).length;
}

function templateTokens(value: string): { tokens: string[]; unsupported: boolean } {
  const matches = Array.from(value.matchAll(TOKEN_RE));
  const tokens = matches.map((match) => match[1] ?? "");
  const withoutMatches = value.replace(TOKEN_RE, "");
  return {
    tokens,
    unsupported: /\{\{|\{%|\{#/.test(withoutMatches),
  };
}

export function renderPreview(
  template: string,
  notes: string,
  sample: Record<string, string> = SAMPLE_VALUES,
): { text: string; tokens: string; estimate: number } {
  const rendered = template.replace(TOKEN_RE, (_match, key: string) => sample[key] ?? `{{${key}}}`);
  const text = notes.trim() ? `${rendered}\n\n${notes.trim()}` : rendered;
  return {
    text,
    tokens: text,
    estimate: text.trim() ? Math.max(1, Math.ceil(text.length / 4)) : 0,
  };
}

function errorText(error: unknown): string {
  return asPersonaApiError(error).message;
}

function unreviewedMachineLocales(detail: PersonaDetail | null): string[] {
  return (detail?.locales ?? [])
    .filter((row) => row.source === "machine" && !row.reviewed_at)
    .map((row) => row.locale)
    .sort();
}

function prettyValue(value: unknown): string {
  if (typeof value === "string") return value;
  if (value === null || value === undefined) return "—";
  return JSON.stringify(value);
}

function overflowSummary(items: readonly string[], max: number, overflowLabel: (count: number) => string): string {
  if (items.length <= max) return items.join(", ");
  return `${items.slice(0, max).join(", ")} ${overflowLabel(items.length - max)}`;
}

export function PersonaEditor({ scope, personaId: personaIdProp }: PersonaEditorProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const params = useParams<{ id?: string }>();
  const personaId = personaIdProp ?? params.id;
  const admin = scope === "system";
  const authUser = useAuthStore((state) => state.user);
  const isAdmin = Boolean(authUser?.is_admin);
  const listHref = admin ? "/settings/personas-admin" : "/settings/personas";
  const routeHash = location.hash;
  const [hash, setHash] = useState<string>(
    () => routeHash || (typeof window === "undefined" ? "" : window.location.hash),
  );

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [detail, setDetail] = useState<PersonaDetail | null>(null);
  const [draft, setDraft] = useState<EditorDraft>(emptyDraft);
  const [savedJson, setSavedJson] = useState<string>(() =>
    JSON.stringify(draftPayload(emptyDraft())),
  );
  const [catalog, setCatalog] = useState<PersonaToolCatalogEntry[]>([]);
  const [packs, setPacks] = useState<PersonaSkillPack[]>([]);
  const [personas, setPersonas] = useState<Persona[]>([]);
  const [adminDefault, setAdminDefaultRow] = useState<PersonaDefault | null>(null);
  const [userDefault, setUserDefault] = useState<PersonaDefault | null>(null);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [saveError, setSaveError] = useState<string | null>(null);
  const [mediaError, setMediaError] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const [errors, setErrors] = useState<EditorErrors>({});
  const [notice, setNotice] = useState<string | null>(null);
  const [compareOpen, setCompareOpen] = useState(false);
  const [jsonOpen, setJsonOpen] = useState(hash === "#preview-json");
  const [copyState, setCopyState] = useState<"idle" | "copied" | "error">("idle");
  const [leaveOpen, setLeaveOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [archiveOpen, setArchiveOpen] = useState(false);
  const [restoreTarget, setRestoreTarget] = useState<{
    id: string;
    version: string | number;
  } | null>(null);
  const [customLocale, setCustomLocale] = useState("");
  const [localizeAvailable, setLocalizeAvailable] = useState(false);
  const [localizeDisabledReason, setLocalizeDisabledReason] = useState<
    "disabled" | "unassigned" | null
  >(null);
  const [generateDialogOpen, setGenerateDialogOpen] = useState(false);
  const [generatingLocale, setGeneratingLocale] = useState<string | null>(null);
  const [generationErrors, setGenerationErrors] = useState<Record<string, string>>({});
  const [generationNotice, setGenerationNotice] = useState<string | null>(null);
  const [publishOpen, setPublishOpen] = useState(false);
  const [publishNote, setPublishNote] = useState("");
  const [publishDiff, setPublishDiff] = useState<PersonaVersionDiff | null>(null);
  const [publishUnreviewedMachine, setPublishUnreviewedMachine] = useState<string[]>([]);
  const [publishReviewAck, setPublishReviewAck] = useState(false);
  const [publishCompare, setPublishCompare] = useState<{
    original: string;
    suggested: string;
  } | null>(null);
  const [publishError, setPublishError] = useState<string | null>(null);
  const [publishBusy, setPublishBusy] = useState(false);
  const [discardOpen, setDiscardOpen] = useState(false);
  const [versionDiff, setVersionDiff] = useState<PersonaVersionDiff | null>(null);
  const [versionCompare, setVersionCompare] = useState<{
    original: string;
    suggested: string;
  } | null>(null);
  const [selectedVersionId, setSelectedVersionId] = useState<string | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [activeLocale, setActiveLocale] = useState<string>("");
  const [adminPreview, setAdminPreview] = useState<{
    text: string;
    estimate: number;
    error: string | null;
  } | null>(null);
  const [adminPreviewState, setAdminPreviewState] = useState<"idle" | "loading" | "error">(
    "idle",
  );
  const nameRef = useRef<HTMLInputElement>(null);

  const payload = useMemo(() => draftPayload(draft), [draft]);
  const payloadJson = useMemo(() => JSON.stringify(payload), [payload]);
  const dirty = payloadJson !== savedJson;

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const [nextPacks, bootstrap, list] = await Promise.all([
        fetchSkillPacks().catch(() => [] as PersonaSkillPack[]),
        fetchPersonaBootstrap().catch(() => null),
        (admin ? listAdminPersonas() : fetchPersonas()).catch(() => [] as Persona[]),
      ]);
      setPacks(nextPacks);
      setCatalog(bootstrap?.tool_catalog ?? []);
      setLocalizeAvailable(Boolean(bootstrap?.localize_available));
      setLocalizeDisabledReason(
        bootstrap?.localize_disabled_reason === "unassigned"
          ? "unassigned"
          : bootstrap?.localize_disabled_reason === "disabled"
            ? "disabled"
            : null,
      );
      setPersonas(list);
      if (admin) {
        setAdminDefaultRow(await fetchAdminDefault().catch(() => null));
      } else {
        setUserDefault(await fetchPersonaDefault().catch(() => null));
      }
      if (personaId) {
        const nextDetail = admin
          ? await fetchAdminPersona(personaId)
          : await fetchPersona(personaId);
        const nextDraft = draftFromDetail(nextDetail);
        setDetail(nextDetail);
        setDraft(nextDraft);
        setActiveLocale((current) =>
          nextDraft.locales.some((row) => row.locale === current)
            ? current
            : nextDraft.locales[0]?.locale ?? nextDraft.defaultLocale,
        );
        setSavedJson(JSON.stringify(draftPayload(nextDraft)));
      } else {
        const empty = emptyDraft();
        setDetail(null);
        setDraft(empty);
        setActiveLocale(empty.defaultLocale);
        setSavedJson(JSON.stringify(draftPayload(empty)));
      }
      setSaveState("idle");
      setSaveError(null);
      setConflict(false);
      setErrors({});
    } catch (error) {
      setLoadError(errorText(error));
    } finally {
      setLoading(false);
    }
  }, [admin, personaId]);

  useEffect(() => {
    if (admin && !isAdmin) return;
    void load();
  }, [admin, isAdmin, load]);

  useEffect(() => {
    setHash(routeHash || window.location.hash);
  }, [routeHash]);

  useEffect(() => {
    const onHashChange = () => setHash(window.location.hash);
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  useEffect(() => {
    if (loading) return;
    const targetId = hash.replace(/^#/, "");
    if (!targetId) return;
    if (targetId === "preview-json") setJsonOpen(true);
    const target =
      document.getElementById(targetId) ??
      document.getElementById(`settings-section-${targetId}`);
    if (!target) return;
    const reduced =
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    target.scrollIntoView({
      behavior: reduced ? "auto" : "smooth",
      block: "start",
    });
  }, [hash, loading]);

  const setField = useCallback(<K extends keyof EditorDraft>(key: K, value: EditorDraft[K]) => {
    setDraft((prev) => ({ ...prev, [key]: value }));
    setSaveState("idle");
    setSaveError(null);
    setMediaError(null);
    setConflict(false);
    setErrors({});
  }, []);

  const validate = useCallback(
    (next: EditorDraft): EditorErrors => {
      const found: EditorErrors = {};
      const name = next.name.trim();
      if (name.length < 1 || name.length > PERSONA_NAME_MAX) {
        found.name = t("personas.editor.validation.nameLength");
      } else {
        const normalizedName = normalizePersonaName(name);
        const collides = personas.some((row) => {
          if (row.id === personaId) return false;
          const visible = admin
            ? row.scope === "system"
            : row.scope === "user" ||
              (row.scope === "system" && row.status === "published");
          return visible && normalizePersonaName(row.name) === normalizedName;
        });
        if (collides) {
          found.name = t("personas.editor.validation.nameDuplicate");
        }
      }
      if (next.description.length > PERSONA_DESCRIPTION_MAX) {
        found.description = t("personas.editor.validation.descriptionLength");
      }
      if (next.languageNotes.length > PERSONA_LANGUAGE_NOTES_MAX) {
        found.languageNotes = t("personas.editor.validation.languageNotesLength");
      }
      const { tokens, unsupported } = templateTokens(next.promptTemplate);
      const unknown = tokens.filter(
        (token) => !(PERSONA_VARIABLES as readonly string[]).includes(token),
      );
      if (bytes(next.promptTemplate) > PROMPT_HARD_MAX) {
        found.prompt = t("personas.editor.validation.promptTooLong");
      } else if (unsupported) {
        found.prompt = t("personas.editor.validation.promptSyntax");
      } else if (unknown.length > 0) {
        found.prompt = t("personas.editor.validation.promptUnknown", {
          tokens: unknown.join(", "),
        });
      }
      const ruleKeys = next.toolRules.map((row) => row.tool_key);
      const stale = ruleKeys.filter((key) => !catalog.some((row) => row.key === key));
      const unavailable = ruleKeys.filter((key) => {
        const row = catalog.find((entry) => entry.key === key);
        return row && (!row.available || !row.entitled);
      });
      if (stale.length > 0) {
        found.tools = t("personas.editor.validation.toolsStale", { tools: stale.join(", ") });
      } else if (unavailable.length > 0) {
        found.tools = t("personas.editor.validation.toolsUnavailable", {
          tools: unavailable.join(", "),
        });
      }
      const staleSkills = next.skills.filter(
        (row) =>
          row.activation !== "off" &&
          row.skill_version_id !== null &&
          !packs.some((pack) => pack.id === row.skill_version_id),
      );
      if (staleSkills.length > 0) {
        found.skills = t("personas.editor.validation.skillsStale", {
          skills: staleSkills.map((row) => row.skill_key).join(", "),
        });
      }
      for (const row of next.locales) {
        if (!isValidLocaleTag(row.locale)) {
          found.locales = t("personas.editor.validation.localeUnsupported");
          break;
        }
        if (row.name.trim().length === 0) {
          found.locales = t("personas.editor.validation.localeName");
          break;
        }
        if (
          row.name.length > PERSONA_LOCALE_NAME_MAX ||
          row.description.length > PERSONA_LOCALE_DESCRIPTION_MAX ||
          row.language_notes.length > PERSONA_LOCALE_LANGUAGE_NOTES_MAX
        ) {
          found.locales = t("personas.editor.validation.localeLength");
          break;
        }
      }
      if (
        !isValidLocaleTag(next.defaultLocale) ||
        (next.responseLanguage !== "auto" && !isValidLocaleTag(next.responseLanguage))
      ) {
        found.locales = t("personas.editor.validation.responseLanguage");
      }
      return found;
    },
    [admin, catalog, packs, personaId, personas, t],
  );

  const save = useCallback(async (): Promise<boolean> => {
    if (!admin && detail && !detail.is_mine) return false;
    if (saveState === "saving" || conflict) return false;
    const found = validate(draft);
    setErrors(found);
    if (Object.keys(found).length > 0) {
      setSaveState("error");
      setSaveError(null);
      if (found.name) nameRef.current?.focus();
      return false;
    }
    setSaveState("saving");
    setSaveError(null);
    setConflict(false);
    try {
      const body = draftPayload(draft);
      if (personaId) {
        const saved = admin
          ? await updateAdminPersona(personaId, {
              ...body,
              expected_revision: detail?.draft_revision ?? 0,
            })
          : await updatePersona(personaId, body);
        setDetail((prev) => (prev ? { ...prev, ...saved } : prev));
        setSavedJson(JSON.stringify(body));
        setSaveState("saved");
        const fresh = admin
          ? await fetchAdminPersona(personaId)
          : await fetchPersona(personaId);
        setDetail(fresh);
        const freshDraft = draftFromDetail(fresh);
        setDraft(freshDraft);
        setActiveLocale((current) =>
          freshDraft.locales.some((row) => row.locale === current)
            ? current
            : freshDraft.locales[0]?.locale ?? freshDraft.defaultLocale,
        );
        setSavedJson(JSON.stringify(draftPayload(freshDraft)));
      } else {
        const created = admin
          ? await createAdminPersona(body)
          : await createPersona(body);
        setSavedJson(JSON.stringify(body));
        setSaveState("saved");
        navigate(`${listHref}/${created.id}`, { replace: true });
      }
      return true;
    } catch (error) {
      const personaError = asPersonaApiError(error);
      setSaveState("error");
      if (personaError.code === "duplicate_name") {
        setErrors((prev) => ({ ...prev, name: t("personas.editor.validation.nameDuplicate") }));
      } else if (personaError.code === "draft_conflict") {
        setConflict(true);
        setSaveError(t("personas.editor.validation.draftConflict"));
      } else if (personaError.code === "invalid_locale" || personaError.code === "invalid_response_language") {
        setErrors((prev) => ({ ...prev, locales: personaError.message }));
      } else if (
        personaError.code === "invalid_template" ||
        personaError.code === "unknown_variable" ||
        personaError.code === "unsupported_syntax"
      ) {
        setErrors((prev) => ({ ...prev, prompt: personaError.message }));
      } else if (personaError.code === "skill_unavailable") {
        setErrors((prev) => ({ ...prev, skills: personaError.message }));
      } else {
        setSaveError(personaError.message || t("personas.editor.saveError"));
      }
      return false;
    }
  }, [admin, conflict, detail, draft, listHref, navigate, personaId, saveState, t, validate]);

  // Dirty guard (A22): beforeunload + Cmd/Ctrl+S.
  useEffect(() => {
    if (!dirty) return;
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [dirty]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== "s") return;
      event.preventDefault();
      void save();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [save]);

  const leave = useCallback(() => {
    if (dirty) setLeaveOpen(true);
    else navigate(listHref);
  }, [dirty, listHref, navigate]);

  const toggleAdminDefault = useCallback(async () => {
    if (!personaId) return;
    setBusyAction("default");
    try {
      const next = await setAdminDefault(personaId);
      setAdminDefaultRow(next);
      setDetail((prev) => (prev ? { ...prev, is_default: true } : prev));
      setNotice(t("personas.editor.notice.defaultSet"));
    } catch (error) {
      setNotice(errorText(error));
    } finally {
      setBusyAction(null);
    }
  }, [personaId, t]);

  const toggleUserDefault = useCallback(async () => {
    if (!personaId) return;
    setBusyAction("default");
    try {
      const next = await setPersonaDefault(personaId);
      setUserDefault(next);
      setDetail((prev) => (prev ? { ...prev, is_default: true } : prev));
      setNotice(t("personas.editor.notice.defaultSet"));
    } catch (error) {
      const personaError = asPersonaApiError(error);
      setNotice(
        personaError.code === "default_locked"
          ? t("personas.editor.defaultLocked")
          : personaError.message,
      );
    } finally {
      setBusyAction(null);
    }
  }, [personaId, t]);

  const toggleLock = useCallback(async () => {
    if (!adminDefault) return;
    setBusyAction("lock");
    try {
      const next = await setAdminDefaultLock(!adminDefault.locked);
      setAdminDefaultRow(next);
      setNotice(
        next.locked
          ? t("personas.editor.notice.defaultLocked")
          : t("personas.editor.notice.defaultUnlocked"),
      );
    } catch (error) {
      setNotice(errorText(error));
    } finally {
      setBusyAction(null);
    }
  }, [adminDefault, t]);

  const preparePublish = useCallback(async () => {
    if (!personaId) return;
    setBusyAction("publish");
    setPublishDiff(null);
    setPublishCompare(null);
    setPublishError(null);
    setPublishUnreviewedMachine([]);
    setPublishReviewAck(false);
    try {
      const fresh = admin ? await fetchAdminPersona(personaId) : await fetchPersona(personaId);
      setDetail(fresh);
      setPublishUnreviewedMachine(unreviewedMachineLocales(fresh));
      const latest = fresh.versions?.[fresh.versions.length - 1];
      if (!latest) {
        setNotice(t("personas.editor.notice.noVersion"));
        return;
      }
      const diff = await diffPersonaVersion(personaId, latest.version, {
        scope: admin ? "system" : "user",
      });
      setPublishDiff(diff);
      const from = fresh.versions?.find((row) => row.version === diff.from_version);
      const to = fresh.versions?.find((row) => row.version === diff.to_version);
      setPublishCompare(
        from && to
          ? { original: from.prompt_template, suggested: to.prompt_template }
          : null,
      );
      setPublishNote("");
      setPublishOpen(true);
    } catch (error) {
      setNotice(errorText(error));
    } finally {
      setBusyAction(null);
    }
  }, [admin, personaId, t]);

  const confirmPublish = useCallback(async () => {
    if (!personaId || !publishDiff) return;
    setPublishBusy(true);
    setPublishError(null);
    try {
      await publishPersona(personaId, {
        change_note: publishNote.trim(),
        confirm_diff_hash: publishDiff.diff_hash,
        expected_revision: detail?.draft_revision ?? 0,
      });
      setPublishOpen(false);
      setNotice(t("personas.editor.notice.published"));
      await load();
    } catch (error) {
      const personaError = asPersonaApiError(error);
      if (personaError.code === "diff_changed") {
        try {
          const fresh = admin
            ? await fetchAdminPersona(personaId)
            : await fetchPersona(personaId);
          setDetail(fresh);
          setPublishUnreviewedMachine(unreviewedMachineLocales(fresh));
          const latest = fresh.versions?.[fresh.versions.length - 1];
          if (latest) {
            const diff = await diffPersonaVersion(personaId, latest.version, {
              scope: admin ? "system" : "user",
            });
            setPublishDiff(diff);
            const from = fresh.versions?.find((row) => row.version === diff.from_version);
            const to = fresh.versions?.find((row) => row.version === diff.to_version);
            setPublishCompare(
              from && to
                ? { original: from.prompt_template, suggested: to.prompt_template }
                : null,
            );
          }
        } catch {
          // keep the stale-hash message actionable even if the refresh fails
        }
        setPublishError(t("personas.editor.publishStale"));
      } else {
        setPublishError(personaError.message || t("personas.editor.saveError"));
      }
    } finally {
      setPublishBusy(false);
    }
  }, [admin, detail?.draft_revision, load, personaId, publishDiff, publishNote, t]);

  const confirmDiscard = useCallback(async () => {
    if (!personaId) return;
    setBusyAction("discard");
    try {
      await discardAdminDraft(personaId);
      setDiscardOpen(false);
      setNotice(t("personas.editor.discardDraftNotice"));
      await load();
    } catch (error) {
      setNotice(errorText(error));
      setDiscardOpen(false);
    } finally {
      setBusyAction(null);
    }
  }, [load, personaId, t]);

  const toggleLocaleReview = useCallback(
    async (locale: string, reviewed: boolean) => {
      if (!personaId || !admin) return;
      setBusyAction(`review-${locale}`);
      try {
        const updated: PersonaLocale = await reviewAdminLocale(
          personaId,
          locale,
          reviewed,
        );
        // Review staging bumps the draft revision. Refresh the detail metadata
        // (revision, has_draft, locale review row) without touching the local
        // draft, so unsaved edits survive and the next save sends the new CAS.
        let fresh: PersonaDetail | null = null;
        try {
          fresh = await fetchAdminPersona(personaId);
        } catch {
          // fall back to merging the review row into the current detail
        }
        setDetail((prev) => {
          if (!prev) return prev;
          const base = fresh ?? prev;
          return {
            ...base,
            locales: (base.locales ?? []).some((row) => row.locale === locale)
              ? (base.locales ?? []).map((row) =>
                  row.locale === locale ? updated : row,
                )
              : [...(base.locales ?? []), updated],
          };
        });
        setNotice(
          t(
            reviewed
              ? "personas.editor.locales.reviewNotice"
              : "personas.editor.locales.unreviewNotice",
          ),
        );
      } catch (error) {
        setNotice(errorText(error));
      } finally {
        setBusyAction(null);
      }
    },
    [admin, personaId, t],
  );

  const localizeErrorText = useCallback(
    (code: string | null): string => {
      switch (code) {
        case "localize_disabled":
          return t("personas.editor.locales.errors.disabled");
        case "localize_unassigned":
          return t("personas.editor.locales.errors.unassigned");
        case "localize_rate_limited":
          return t("personas.editor.locales.errors.rateLimited");
        case "localize_budget_exceeded":
          return t("personas.editor.locales.errors.budgetExceeded");
        case "localize_in_progress":
          return t("personas.editor.locales.errors.inProgress");
        case "localize_provider_error":
          return t("personas.editor.locales.errors.provider");
        case "localize_invalid_output":
          return t("personas.editor.locales.errors.invalidOutput");
        case "invalid_locale":
        case "localize_invalid_request":
        case "localize_invalid_source":
          return t("personas.editor.locales.errors.invalidRequest");
        default:
          return t("personas.editor.locales.errors.generic");
      }
    },
    [t],
  );

  const runLocalize = useCallback(
    async (targets: string[]) => {
      const sourceLocale = draft.defaultLocale;
      const ordered = targets.filter((target) => target !== sourceLocale);
      if (ordered.length === 0) return;
      const source = {
        name: draft.name.trim(),
        description: draft.description.trim(),
        language_notes: draft.languageNotes.trim(),
      };
      if (!source.name) return;
      const succeeded: string[] = [];
      const failed: string[] = [];
      const existingLocales = new Set(draft.locales.map((row) => row.locale));
      setGenerationNotice(null);
      for (const target of ordered) {
        setGeneratingLocale(target);
        setGenerationErrors((prev) => {
          const next = { ...prev };
          delete next[target];
          return next;
        });
        try {
          const payload: PersonaLocalizePayload = {
            source_locale: sourceLocale,
            source,
            target_locales: [target],
            ...(personaId ? { persona_id: personaId } : {}),
          };
          const result = admin
            ? await localizeAdminPersona(payload)
            : await localizePersona(payload);
          const localized = (result.localizations ?? []).find(
            (row) => row.locale === target,
          );
          if (!localized) {
            throw new Error("missing localization");
          }
          setDraft((prev) => {
            const existing = prev.locales.find((row) => row.locale === target);
            const nextRow: LocaleDraft = {
              ...(existing ?? { locale: target, revision: 1 }),
              locale: target,
              name: localized.name,
              description: localized.description,
              language_notes: localized.language_notes,
              source: "machine",
              status: "needs-review",
              reviewed_at: null,
              reviewed_by: null,
            };
            return {
              ...prev,
              locales: existing
                ? prev.locales.map((row) =>
                    row.locale === target ? nextRow : row,
                  )
                : [...prev.locales, nextRow],
            };
          });
          setSaveState("idle");
          setSaveError(null);
          setMediaError(null);
          setConflict(false);
          setErrors({});
          setActiveLocale(target);
          succeeded.push(target);
        } catch (error) {
          const personaError = asPersonaApiError(error);
          setGenerationErrors((prev) => ({
            ...prev,
            [target]: localizeErrorText(personaError.code),
          }));
          failed.push(target);
        } finally {
          setGeneratingLocale(null);
        }
      }
      if (failed.length > 0) {
        const failedWithRow = failed.find((locale) => existingLocales.has(locale));
        if (failedWithRow) setActiveLocale(failedWithRow);
        setGenerationNotice(
          succeeded.length > 0
            ? t("personas.editor.locales.generatePartial", {
                done: succeeded.join(", "),
                failed: failed.join(", "),
              })
            : null,
        );
      } else {
        setGenerationNotice(
          t("personas.editor.locales.generateNotice", {
            locales: succeeded.join(", "),
          }),
        );
      }
    },
    [
      admin,
      draft.defaultLocale,
      draft.description,
      draft.languageNotes,
      draft.locales,
      draft.name,
      localizeErrorText,
      personaId,
      t,
    ],
  );

  const confirmArchive = useCallback(async () => {
    if (!personaId) return;
    setBusyAction("archive");
    try {
      await archivePersona(personaId);
      setArchiveOpen(false);
      setNotice(t("personas.editor.notice.archived"));
      await load();
    } catch (error) {
      setNotice(errorText(error));
    } finally {
      setBusyAction(null);
    }
  }, [load, personaId, t]);

  const confirmDelete = useCallback(async () => {
    if (!personaId) return;
    setBusyAction("delete");
    try {
      await deletePersona(personaId);
      setDeleteOpen(false);
      navigate(listHref, { replace: true });
    } catch (error) {
      setNotice(errorText(error));
      setDeleteOpen(false);
    } finally {
      setBusyAction(null);
    }
  }, [listHref, navigate, personaId]);

  const duplicate = useCallback(async () => {
    if (!detail || !personaId) return;
    setBusyAction("duplicate");
    try {
      const copy = admin
        ? await duplicateAdminPersona(personaId)
        : await duplicatePersona(personaId);
      navigate(`${listHref}/${copy.id}`, { replace: true });
    } catch (error) {
      setNotice(errorText(error));
    } finally {
      setBusyAction(null);
    }
  }, [admin, detail, listHref, navigate, personaId]);

  const confirmRestore = useCallback(async () => {
    if (!personaId || !restoreTarget) return;
    const version = restoreTarget;
    setRestoreTarget(null);
    setBusyAction(`restore-${version.version}`);
    try {
      await restorePersonaVersion(personaId, Number(version.version));
      setNotice(t("personas.editor.notice.restored", { version: String(version.version) }));
      await load();
    } catch (error) {
      setNotice(errorText(error));
    } finally {
      setBusyAction(null);
    }
  }, [load, personaId, restoreTarget, t]);

  const showDiff = useCallback(
    async (version: { id: string; version: number | string }) => {
      if (!personaId) return;
      setSelectedVersionId(version.id);
      try {
        const diff = await diffPersonaVersion(personaId, Number(version.version), {
          scope: admin ? "system" : "user",
        });
        setVersionDiff(diff);
        const from = detail?.versions?.find((row) => row.version === diff.from_version);
        const to = detail?.versions?.find((row) => row.version === diff.to_version);
        setVersionCompare(
          from && to
            ? { original: from.prompt_template, suggested: to.prompt_template }
            : null,
        );
      } catch (error) {
        setNotice(errorText(error));
      }
    },
    [admin, detail?.versions, personaId],
  );

  const skillGroups = useMemo(() => {
    const groups = new Map<
      string,
      { key: string; title: string; task: string; versions: PersonaSkillPack[] }
    >();
    for (const pack of packs) {
      const group =
        groups.get(pack.key) ??
        ({ key: pack.key, title: pack.title, task: pack.task, versions: [] } as {
          key: string;
          title: string;
          task: string;
          versions: PersonaSkillPack[];
        });
      group.versions.push(pack);
      if (pack.active) group.title = pack.title;
      groups.set(pack.key, group);
    }
    const rows = [...groups.values()];
    for (const group of rows) group.versions.sort((a, b) => b.version - a.version);
    return rows.sort((a, b) => a.key.localeCompare(b.key));
  }, [packs]);

  const preview = useMemo(
    () => renderPreview(draft.promptTemplate, draft.languageNotes),
    [draft.languageNotes, draft.promptTemplate],
  );

  useEffect(() => {
    if (!admin || !personaId) {
      setAdminPreview(null);
      setAdminPreviewState("idle");
      return;
    }
    setAdminPreviewState("loading");
    let cancelled = false;
    const timer = window.setTimeout(() => {
      void previewAdminPersona(personaId, {
        prompt_template: draft.promptTemplate,
        language_notes: draft.languageNotes,
        sample: SAMPLE_VALUES,
      })
        .then((result) => {
          if (cancelled) return;
          setAdminPreview({
            text: result.rendered_persona_layer,
            estimate: result.token_estimate,
            error: null,
          });
          setAdminPreviewState("idle");
        })
        .catch((error: unknown) => {
          if (cancelled) return;
          setAdminPreview({
            text: "",
            estimate: 0,
            error: errorText(error),
          });
          setAdminPreviewState("error");
        });
    }, 300);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [admin, draft.languageNotes, draft.promptTemplate, personaId]);

  const shownPreview =
    admin && personaId && adminPreview && !adminPreview.error ? adminPreview : preview;

  const title = personaId ? draft.name || t("personas.editor.untitled") : t("personas.editor.newTitle");
  const lockedDefault = Boolean((admin ? adminDefault : userDefault)?.locked);
  const readOnly = Boolean(!admin && detail && !detail.is_mine);

  const liveErrors = useMemo(() => validate(draft), [draft, validate]);
  const visibleErrors = useMemo<EditorErrors>(() => {
    if (readOnly) return {};
    if (dirty) return { ...liveErrors, ...errors };
    return errors;
  }, [dirty, errors, liveErrors, readOnly]);
  const hasBlockingErrors = Object.keys(visibleErrors).length > 0;
  const submitting = saveState === "saving";
  const saveDisabled = readOnly || submitting || conflict || hasBlockingErrors || !dirty;
  const saveDisabledReason = submitting
    ? t("personas.editor.saving")
    : conflict
      ? t("personas.editor.saveDisabledConflict")
      : hasBlockingErrors
        ? t("personas.editor.saveDisabledInvalid")
        : !dirty
          ? t("personas.editor.saveDisabledClean")
          : null;

  const handleUpload = useCallback<PersonaUploadHandler>(async (file, context) => {
    setMediaError(null);
    if (file.size > PERSONA_MEDIA_UPLOAD_MAX_BYTES) {
      throw new PersonaImageError("too-large");
    }
    try {
      const asset = await uploadPersonaMedia(file, context.kind, context.onProgress);
      return {
        asset_id: asset.asset_id,
        url: asset.url,
        thumb_url: asset.thumb_url,
      };
    } catch (error) {
      const personaError = asPersonaApiError(error);
      if (personaError.status === 413 || personaError.code === "payload_too_large") {
        throw new PersonaImageError("too-large");
      }
      const fallbackAllowed =
        personaError.status === 0 ||
        personaError.status === 404 ||
        (personaError.status === 503 && personaError.code === "media_upload_disabled");
      if (fallbackAllowed) {
        // Offline/missing endpoint or the rollback kill-switch: fall through
        // to the library's client data_url encode path.
        throw personaError;
      }
      // Validation (403/413/422), rate-limit (429) and server (5xx) errors
      // must surface instead of silently bypassing server validation/limits.
      setMediaError(personaError.message || t("personas.fields.uploadFailed"));
      throw new PersonaImageError("decode");
    }
  }, [t]);

  const mediaUploadLabels = useMemo(
    () => ({
      uploading: t("personas.fields.uploading"),
      uploadProgress: (percent: number) =>
        t("personas.fields.uploadProgress", { percent }),
      errorUploadFailed: t("personas.fields.uploadFailed"),
      dropActive: t("personas.fields.dropActive"),
      cropTitle: t("personas.fields.cropTitle"),
      cropDescription: t("personas.fields.cropDescription"),
      cropArea: t("personas.fields.cropArea"),
      cropZoom: t("personas.fields.cropZoom"),
      cropZoomIn: t("personas.fields.cropZoomIn"),
      cropZoomOut: t("personas.fields.cropZoomOut"),
      cropReset: t("personas.fields.cropReset"),
      cropApply: t("personas.fields.cropApply"),
      cropCancel: t("personas.fields.cancel"),
      cropClose: t("personas.fields.cropClose"),
    }),
    [t],
  );

  const overflowLabel = useCallback(
    (count: number) => t("personas.editor.summary.overflow", { count }),
    [t],
  );

  const localeSummary = useMemo(() => {
    if (draft.locales.length === 0) return t("personas.editor.summary.none");
    const countLabel = t("personas.editor.summary.localized", {
      count: draft.locales.length,
    });
    if (draft.locales.length <= 2) return countLabel;
    return `${countLabel} · ${overflowSummary(
      draft.locales.map((row) => row.locale),
      2,
      overflowLabel,
    )}`;
  }, [draft.locales, overflowLabel, t]);

  const toolsSummary = useMemo(() => {
    if (catalog.length === 0) return t("personas.editor.summary.none");
    const available = catalog.filter(
      (row) => row.available && row.entitled && !row.always_on,
    ).length;
    return t("personas.editor.summary.available", { count: available });
  }, [catalog, t]);

  const toolRulesSummary = useMemo(() => {
    if (draft.inheritTools) return t("personas.editor.summary.none");
    const active = draft.toolRules.filter((row) => row.mode !== "inherit");
    if (active.length === 0) return t("personas.editor.summary.none");
    const labels = active.map(
      (row) => catalog.find((entry) => entry.key === row.tool_key)?.title ?? row.tool_key,
    );
    return overflowSummary(labels, 2, overflowLabel);
  }, [catalog, draft.inheritTools, draft.toolRules, overflowLabel, t]);

  const skillsSummary = useMemo(() => {
    const enabled = draft.skills.filter((row) => row.activation !== "off");
    if (enabled.length === 0) return t("personas.editor.summary.none");
    const countLabel = t("personas.editor.summary.enabled", { count: enabled.length });
    if (enabled.length <= 2) return countLabel;
    return `${countLabel} · ${overflowSummary(
      enabled.map(
        (row) => packs.find((pack) => pack.key === row.skill_key)?.title ?? row.skill_key,
      ),
      2,
      overflowLabel,
    )}`;
  }, [draft.skills, overflowLabel, packs, t]);

  const generationSummary = useMemo(() => {
    const keys = Object.keys(draft.generationConfig);
    if (keys.length === 0) return t("personas.editor.summary.default");
    return overflowSummary(keys, 2, overflowLabel);
  }, [draft.generationConfig, overflowLabel, t]);

  const personaPack = useMemo(
    () =>
      buildPersonaPack({
        draft,
        detail,
        scope: admin ? "system" : "user",
        userRef: authUser?.id,
        variables: PERSONA_VARIABLES,
      }),
    [admin, authUser?.id, detail, draft],
  );
  const payloadJsonPretty = useMemo(
    () => JSON.stringify(personaPack, null, 2),
    [personaPack],
  );

  const copyJson = useCallback(async () => {
    try {
      if (!navigator.clipboard?.writeText) throw new Error("clipboard unavailable");
      await navigator.clipboard.writeText(payloadJsonPretty);
      setCopyState("copied");
    } catch {
      setCopyState("error");
    }
  }, [payloadJsonPretty]);

  const compareOriginal = useMemo(() => {
    const publishedPrompt = detail?.current_version?.prompt_template ?? "";
    const publishedNotes = (detail?.current_version?.language_notes ?? "").trim();
    return publishedNotes ? `${publishedPrompt}\n\n${publishedNotes}` : publishedPrompt;
  }, [detail?.current_version?.language_notes, detail?.current_version?.prompt_template]);
  const compareSuggested = useMemo(() => {
    const notes = draft.languageNotes.trim();
    return notes ? `${draft.promptTemplate}\n\n${notes}` : draft.promptTemplate;
  }, [draft.languageNotes, draft.promptTemplate]);
  const compareChanged = compareOriginal !== compareSuggested;
  const sectionHashOpen = useCallback((name: string) => hash === `#${name}`, [hash]);
  const syncSectionHash = useCallback(
    (name: string, open: boolean) => {
      const nextHash = open ? `#${name}` : hash === `#${name}` ? "" : hash;
      if (nextHash === hash) return;
      navigate(
        {
          pathname: location.pathname,
          search: location.search,
          hash: nextHash,
        },
        { replace: true },
      );
    },
    [hash, location.pathname, location.search, navigate],
  );
  const toggleJson = useCallback(() => {
    const next = !jsonOpen;
    setJsonOpen(next);
    syncSectionHash("preview-json", next);
  }, [jsonOpen, syncSectionHash]);

  const libraryLocales = useMemo(
    () =>
      draft.locales.map((row) => ({
        locale: row.locale,
        name: row.name,
        description: row.description,
        languageNotes: row.language_notes,
        source:
          row.locale === draft.defaultLocale
            ? ("source" as const)
            : row.source === "machine"
              ? ("machine" as const)
              : row.source === "authored"
                ? ("authored" as const)
                : undefined,
        status: row.status,
        localized: true,
        removable: row.locale !== draft.defaultLocale,
      })),
    [draft.defaultLocale, draft.locales],
  );

  const sourceLocaleOptions = useMemo(() => {
    const codes = new Set<string>(PRODUCT_LOCALES);
    if (isValidLocaleTag(draft.defaultLocale)) codes.add(draft.defaultLocale);
    for (const row of draft.locales) {
      if (isValidLocaleTag(row.locale)) codes.add(row.locale);
    }
    const options = localeOptions([...codes]);
    const known = new Set(options.map((option) => option.value));
    for (const code of codes) {
      if (!known.has(code)) options.push({ value: code, label: code });
    }
    return options;
  }, [draft.defaultLocale, draft.locales]);

  const sourceLanguageLabel = useMemo(
    () => localeOptions([draft.defaultLocale])[0]?.label ?? draft.defaultLocale,
    [draft.defaultLocale],
  );

  const generateDisabledReason = useMemo(() => {
    if (!localizeAvailable) {
      return localizeDisabledReason === "unassigned"
        ? t("personas.editor.locales.generateUnassigned")
        : t("personas.editor.locales.generateDisabled");
    }
    if (!isValidLocaleTag(draft.defaultLocale) || !draft.name.trim()) {
      return t("personas.editor.locales.generateSourceRequired");
    }
    return undefined;
  }, [draft.defaultLocale, draft.name, localizeAvailable, localizeDisabledReason, t]);

  const activeDraftLocale = useMemo(
    () => draft.locales.find((row) => row.locale === activeLocale) ?? null,
    [activeLocale, draft.locales],
  );

  const responseLanguageCodes = useMemo(() => {
    const codes = new Set<string>(PRODUCT_LOCALES);
    if (
      draft.responseLanguage !== "auto" &&
      isValidLocaleTag(draft.responseLanguage)
    ) {
      codes.add(draft.responseLanguage);
    }
    return [...codes];
  }, [draft.responseLanguage]);

  const activeLocaleMeta = detail?.locales?.find((row) => row.locale === activeLocale);

  const libraryVersions: LibraryPersonaVersion[] = useMemo(
    () =>
      [...(detail?.versions ?? [])].reverse().map((version) => ({
        id: version.id,
        version: version.version,
        createdAt: version.created_at,
        published: Boolean(version.published_at),
        current:
          version.id === detail?.current_version_id ||
          version.version === detail?.current_version?.version,
        contentHash: version.content_hash,
      })),
    [detail?.current_version?.version, detail?.current_version_id, detail?.versions],
  );

  const restoringVersionId =
    busyAction?.startsWith("restore-") && detail?.versions
      ? detail.versions.find((row) => `restore-${row.version}` === busyAction)?.id ?? null
      : null;

  const addLocaleRow = (locale: string) => {
    const nextLocale = locale.trim();
    if (!isValidLocaleTag(nextLocale)) return;
    if (draft.locales.some((row) => row.locale === nextLocale)) {
      setActiveLocale(nextLocale);
      return;
    }
    setField("locales", [
      ...draft.locales,
      {
        locale: nextLocale,
        name: draft.name,
        description: draft.description,
        language_notes: "",
        source: "authored",
        revision: 1,
      },
    ]);
    setActiveLocale(nextLocale);
  };

  const customLocaleError = useMemo(() => {
    const candidate = customLocale.trim();
    if (!candidate) return undefined;
    if (!isValidLocaleTag(candidate)) {
      return t("personas.editor.validation.localeUnsupported");
    }
    if (draft.locales.some((row) => row.locale === candidate)) {
      return t("personas.editor.locales.customLocaleDuplicate");
    }
    return undefined;
  }, [customLocale, draft.locales, t]);

  const patchLocaleRow = (locale: string, patch: Partial<LocaleDraft>) => {
    setField(
      "locales",
      draft.locales.map((row) =>
        row.locale === locale
          ? {
              ...row,
              ...(patch.name !== undefined ? { name: patch.name } : {}),
              ...(patch.description !== undefined
                ? { description: patch.description }
                : {}),
              ...(patch.language_notes !== undefined
                ? { language_notes: patch.language_notes }
                : {}),
              ...(patch.source !== undefined ? { source: patch.source } : {}),
              ...(patch.status !== undefined ? { status: patch.status } : {}),
            }
          : row,
      ),
    );
  };

  if (admin && !isAdmin) {
    return <Navigate to="/settings/general" replace />;
  }

  if (loading) {
    return (
      <div
        className="ca-settings space-y-3"
        data-testid="persona-editor-loading"
        aria-busy="true"
      >
        <span role="status" className="sr-only">
          {t("personas.editor.loading")}
        </span>
        <Skeleton className="h-8 w-1/3" />
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-40 w-full" />
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="ca-settings space-y-4" data-testid="persona-editor-error">
        <SettingsPageHeader title={t("personas.editor.title")} />
        <div role="alert" className="text-sm text-[var(--as-danger)]">
          {loadError}
        </div>
        <Button type="button" variant="outline" onClick={() => void load()}>
          {t("common.retry")}
        </Button>
      </div>
    );
  }

  return (
    <div className="ca-settings" data-testid="persona-editor">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="max-sm:min-h-11"
            onClick={leave}
          >
            <ArrowLeft className="h-4 w-4" aria-hidden />
            {t("personas.editor.back")}
          </Button>
          {detail ? (
            <>
              <Badge variant="outline">{t(`personas.scope.${personaScopeKind(detail)}`)}</Badge>
              {personaStatus(detail.status) ? (
                <Badge variant={detail.status === "published" ? "success" : detail.status === "archived" ? "secondary" : "warning"}>
                  {t(`personas.status.${detail.status}`)}
                </Badge>
              ) : null}
              {detail.has_draft ? (
                <Badge variant="warning">{t("personas.list.draftPending")}</Badge>
              ) : null}
              {detail.is_default ? (
                <Badge variant="secondary">
                  {detail.default_locked
                    ? t("personas.editor.default.lockedHint")
                    : t("personas.list.defaultBadge")}
                </Badge>
              ) : null}
              {readOnly ? (
                <Badge variant="outline">{t("chat.persona.rowLocked")}</Badge>
              ) : null}
              {detail.copyable ? null : <Badge variant="secondary">{t("personas.editor.notCopyable")}</Badge>}
            </>
          ) : null}
          {dirty && !readOnly ? (
            <Badge variant="warning">{t("personas.editor.dirty")}</Badge>
          ) : null}
        </div>
        {personaId && detail ? (
          <div
            data-testid="persona-quick-actions"
            className="flex flex-wrap items-center gap-2"
          >
            {admin ? (
              <>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="max-sm:min-h-11"
                  onClick={() => setArchiveOpen(true)}
                  disabled={detail.status === "archived" || busyAction === "archive"}
                >
                  <Archive className="h-4 w-4" aria-hidden />
                  {t("personas.editor.archive")}
                </Button>
                {detail.has_draft ? (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    className="max-sm:min-h-11"
                    onClick={() => setDiscardOpen(true)}
                    disabled={busyAction === "discard"}
                  >
                    {t("personas.editor.discardDraft")}
                  </Button>
                ) : null}
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="max-sm:min-h-11"
                  onClick={() => void toggleAdminDefault()}
                  disabled={busyAction === "default" || Boolean(detail.is_default)}
                >
                  {t("personas.editor.makeDefault")}
                </Button>
                {adminDefault ? (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    className="max-sm:min-h-11"
                    onClick={() => void toggleLock()}
                    disabled={busyAction === "lock"}
                  >
                    {adminDefault.locked ? (
                      <LockOpen className="h-4 w-4" aria-hidden />
                    ) : (
                      <Lock className="h-4 w-4" aria-hidden />
                    )}
                    {adminDefault.locked
                      ? t("personas.editor.unlockDefault")
                      : t("personas.editor.lockDefault")}
                  </Button>
                ) : null}
              </>
            ) : (
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="max-sm:min-h-11"
                onClick={() => void toggleUserDefault()}
                disabled={busyAction === "default" || Boolean(detail.is_default)}
              >
                {t("personas.editor.makeDefault")}
              </Button>
            )}
            {!(admin && detail.has_draft) ? (
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="max-sm:min-h-11"
                onClick={() => void duplicate()}
                disabled={!detail.copyable || busyAction === "duplicate"}
              >
                <Copy className="h-4 w-4" aria-hidden />
                {t("personas.editor.duplicate")}
              </Button>
            ) : null}
            {!admin && !readOnly ? (
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="max-sm:min-h-11 text-[var(--as-danger)]"
                onClick={() => setDeleteOpen(true)}
                disabled={busyAction === "delete"}
              >
                <Trash2 className="h-4 w-4" aria-hidden />
                {t("personas.editor.delete")}
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>

      {notice ? (
        <p role="status" className="mb-3 rounded-[var(--as-radius)] border border-[var(--as-border)] bg-[var(--as-muted)] px-3 py-2 text-sm">
          {notice}
        </p>
      ) : null}
      {mediaError ? (
        <p
          role="alert"
          data-testid="persona-media-error"
          className="mb-3 rounded-[var(--as-radius)] border border-[var(--as-border)] px-3 py-2 text-sm text-[var(--as-danger)]"
        >
          {mediaError}
        </p>
      ) : null}

      <AdminResourceEditor
        mode="save-bar"
        className="[&_[data-as=admin-resource-editor-actions]]:sticky [&_[data-as=admin-resource-editor-actions]]:bottom-0 [&_[data-as=admin-resource-editor-actions]]:z-20 [&_[data-as=admin-resource-editor-actions]]:bg-[var(--as-surface)] [&_[data-as=admin-resource-editor-actions]]:py-3"
        title={title}
        description={t(
          admin ? "personas.editor.descriptionAdmin" : "personas.editor.descriptionUser",
        )}
        dirty={dirty}
        saving={submitting}
        saved={saveState === "saved"}
        error={saveError}
        validation={
          Object.keys(visibleErrors).length > 0 ? (
            <div role="alert" className="space-y-1 text-sm text-[var(--as-danger)]">
              {Object.entries(visibleErrors).map(([key, message]) => (
                <p key={key}>{message}</p>
              ))}
            </div>
          ) : null
        }
        onRetry={readOnly ? undefined : () => void save()}
        labels={{
          save: t("personas.editor.save"),
          saving: t("personas.editor.saving"),
          saved: t("personas.editor.saved"),
          cancel: t("personas.editor.cancel"),
          retry: t("common.retry"),
          unsavedChanges: t("personas.editor.dirty"),
        }}
        footer={
          readOnly ? undefined : (
            <div
              data-testid="persona-sticky-footer"
              className="sticky bottom-0 z-20 flex w-full flex-wrap items-center gap-2 rounded-[var(--as-radius)] border border-[var(--as-border)] bg-[var(--as-surface)] px-3 py-2 shadow-sm"
            >
              <Button
                type="button"
                size="sm"
                className="max-sm:min-h-11"
                onClick={() => void save()}
                loading={submitting}
                disabled={saveDisabled}
                aria-describedby={saveDisabledReason ? "persona-save-reason" : undefined}
              >
                {personaId ? t("personas.editor.save") : t("personas.editor.saveCreate")}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="max-sm:min-h-11"
                onClick={leave}
                disabled={submitting}
              >
                {t("personas.editor.cancel")}
              </Button>
              {admin && personaId ? (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="max-sm:min-h-11"
                  onClick={() => void preparePublish()}
                  disabled={
                    dirty ||
                    submitting ||
                    busyAction === "publish" ||
                    conflict ||
                    hasBlockingErrors
                  }
                  title={
                    dirty
                      ? t("personas.editor.saveBeforePublish")
                      : conflict
                        ? t("personas.editor.saveDisabledConflict")
                        : submitting
                          ? t("personas.editor.saving")
                          : hasBlockingErrors
                            ? t("personas.editor.saveDisabledInvalid")
                            : undefined
                  }
                >
                  <Send className="h-4 w-4" aria-hidden />
                  {t("personas.editor.publish")}
                </Button>
              ) : null}
              {conflict ? (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="max-sm:min-h-11"
                  onClick={() => void load()}
                >
                  <RefreshCw className="h-4 w-4" aria-hidden />
                  {t("personas.editor.reload")}
                </Button>
              ) : null}
              {saveDisabledReason ? (
                <span
                  id="persona-save-reason"
                  data-testid="persona-save-reason"
                  className="ms-auto text-xs text-[var(--as-muted-fg)]"
                >
                  {saveDisabledReason}
                </span>
              ) : null}
            </div>
          )
        }
      >
        <SettingsSectionCard
          name="identity"
          title={t("personas.editor.identity")}
          description={t("personas.editor.identityHint")}
          icon={personaIcon(draft.icon) ?? Sparkles}
        >
          <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,18rem)]">
            <div className="space-y-4">
              <div className="space-y-1.5">
                <Input
                  ref={nameRef}
                  label={t("personas.editor.name")}
                  value={draft.name}
                  maxLength={PERSONA_NAME_MAX}
                  disabled={readOnly}
                  error={visibleErrors.name}
                  className="text-lg font-semibold"
                  onChange={(event) => setField("name", event.target.value)}
                />
                {personaId && detail ? (
                  <p
                    data-testid="persona-key"
                    className="text-xs text-[var(--as-muted-fg)]"
                  >
                    {t("personas.editor.immutableKey", {
                      key: detail.key,
                      id: detail.id,
                    })}
                  </p>
                ) : null}
              </div>
              <div className="space-y-1">
                <Input
                  label={t("personas.editor.description")}
                  value={draft.description}
                  maxLength={PERSONA_DESCRIPTION_MAX}
                  disabled={readOnly}
                  hint={t("personas.editor.descriptionHint")}
                  error={visibleErrors.description}
                  onChange={(event) => setField("description", event.target.value)}
                />
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--as-muted-fg)]">
                  <span data-testid="persona-description-count">
                    {t("personas.editor.descriptionCounter", {
                      count: draft.description.length,
                      max: PERSONA_DESCRIPTION_MAX,
                    })}
                  </span>
                  {detail ? (
                    draft.description === detail.description ? (
                      <Badge variant="outline">{t("personas.editor.sourceBadge")}</Badge>
                    ) : (
                      <span className="flex items-center gap-1.5">
                        <Badge variant="warning">{t("personas.editor.customBadge")}</Badge>
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          className="max-sm:min-h-11"
                          disabled={readOnly}
                          onClick={() => setField("description", detail.description)}
                        >
                          <RotateCcw className="h-3.5 w-3.5" aria-hidden />
                          {t("personas.editor.resetDescription")}
                        </Button>
                      </span>
                    )
                  ) : null}
                </div>
              </div>
              <PersonaIconPicker
                options={personaIconOptions(t)}
                value={draft.icon}
                onChange={(key) => {
                  if (key) setField("icon", key);
                }}
                clearable={false}
                disabled={readOnly}
                labels={{
                  label: t("personas.editor.icon"),
                  clear: t("personas.fields.iconClear"),
                }}
              />
              <PersonaAccentPicker
                value={personaAccent(draft.accent)}
                onChange={(accent) => setField("accent", accent)}
                disabled={readOnly}
                labels={{
                  label: t("personas.editor.accent"),
                  accents: {
                    primary: t("personas.editor.accentName.primary"),
                    ai: t("personas.editor.accentName.ai"),
                    success: t("personas.editor.accentName.success"),
                    warning: t("personas.editor.accentName.warning"),
                    neutral: t("personas.editor.accentName.neutral"),
                  },
                }}
              />
              <PersonaTagEditor
                tags={draft.tags}
                onChange={(tags) => setField("tags", tags)}
                onUpload={handleUpload}
                fallbackToEncode
                cropPreview
                disabled={readOnly}
                labels={{
                  ...mediaUploadLabels,
                  label: t("personas.fields.tags"),
                  hint: (maxTags) => t("personas.fields.tagsHint", { max: maxTags }),
                  addTag: t("personas.fields.addTag"),
                  empty: t("personas.fields.tagsEmpty"),
                  labelField: t("personas.fields.tagLabel"),
                  iconField: t("personas.fields.tagIcon"),
                  iconPlaceholder: t("personas.fields.tagIconPlaceholder"),
                  logoField: t("personas.fields.tagLogo"),
                  uploadLogo: t("personas.fields.uploadLogo"),
                  removeLogo: (label) =>
                    label
                      ? t("personas.fields.removeLogoNamed", { label })
                      : t("personas.fields.removeLogo"),
                  removeTag: (tag) =>
                    t("personas.fields.removeTagNamed", { label: tag.label }),
                  count: (count, max) =>
                    t("personas.fields.tagCount", { count, max }),
                  errorEmptyLabel: t("personas.fields.tagErrorEmpty"),
                  errorDuplicateLabel: (label) =>
                    t("personas.fields.tagErrorDuplicate", { label }),
                  errorLabelTooLong: t("personas.fields.tagErrorTooLong"),
                  errorIconTooLong: t("personas.fields.tagErrorIconTooLong"),
                  errorMaxTags: (max) =>
                    t("personas.fields.tagErrorMax", { max }),
                  errorLogoUnsupportedType: t("personas.fields.tagLogoUnsupported"),
                  errorLogoTooLarge: t("personas.fields.tagLogoTooLarge"),
                  errorLogoReadFailed: t("personas.fields.tagLogoReadFailed"),
                }}
              />
            </div>
            <div className="space-y-3">
              <PersonaAvatarPicker
                value={draft.avatar}
                icon={personaIcon(draft.icon)}
                name={draft.name}
                accent={personaAccent(draft.accent)}
                onChange={(avatarValue) => setField("avatar", avatarValue)}
                onChangeAsset={(asset) => setField("avatar", asset)}
                onUpload={handleUpload}
                fallbackToEncode
                cropPreview
                disabled={readOnly}
                labels={{
                  ...mediaUploadLabels,
                  label: t("personas.fields.avatar"),
                  upload: t("personas.fields.avatarUpload"),
                  remove: t("personas.fields.avatarRemove"),
                  hint: t("personas.fields.avatarHint"),
                  errorUnsupportedType: t("personas.fields.imageUnsupported"),
                  errorTooLarge: t("personas.fields.imageTooLarge"),
                  errorReadFailed: t("personas.fields.imageReadFailed"),
                }}
              />
            </div>
          </div>
        </SettingsSectionCard>

        <div
          data-testid="persona-context-row"
          className="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-[var(--as-border)] bg-[var(--as-surface)] px-4 py-3 text-sm"
        >
          <div className="min-w-0 space-y-1">
            <p className="flex items-center gap-1.5 font-medium text-[var(--as-fg)]">
              <Info className="h-4 w-4 text-[var(--as-muted-fg)]" aria-hidden />
              {t("personas.editor.contextTitle")}
            </p>
            <p className="text-xs text-[var(--as-muted-fg)]">
              {t("personas.editor.modelInfo")}
            </p>
          </div>
          <a
            href={admin ? "/settings/ai-admin" : "/settings/ai"}
            className="inline-flex min-h-11 items-center gap-1 text-xs font-medium underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--as-focus-ring)] sm:min-h-0"
          >
            {t("personas.editor.openAiSettings")}
            <ExternalLink className="h-3.5 w-3.5" aria-hidden />
          </a>
        </div>

        <SettingsSectionCard
          name="instructions"
          title={t("personas.editor.instructions")}
          description={t("personas.editor.instructionsHint")}
          icon={Sparkles}
          saveState={saveState === "saved" ? "saved" : saveState === "error" ? "error" : "idle"}
          saveError={saveError ?? undefined}
          onRetrySave={() => void save()}
        >
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              {dirty && !readOnly ? (
                <Badge variant="warning">{t("personas.editor.dirty")}</Badge>
              ) : null}
            </div>
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="max-sm:min-h-11"
              onClick={() => setCompareOpen((prev) => !prev)}
              aria-expanded={compareOpen}
              aria-controls="persona-compare-panel"
              disabled={!detail}
            >
              {compareOpen ? (
                <EyeOff className="h-4 w-4" aria-hidden />
              ) : (
                <Eye className="h-4 w-4" aria-hidden />
              )}
              {compareOpen
                ? t("personas.editor.compareHide")
                : t("personas.editor.compareRevision")}
            </Button>
          </div>
          {compareOpen && detail ? (
            <div
              id="persona-compare-panel"
              data-testid="persona-compare-panel"
              className="mb-3 space-y-2 rounded-[var(--as-radius)] border border-[var(--as-border)] bg-[var(--as-surface-raised)] p-3"
            >
              <p className="text-xs font-medium text-[var(--as-fg)]">
                {t("personas.editor.compareTitle")}
              </p>
              {compareChanged ? (
                <TextDiffView
                  original={compareOriginal}
                  suggested={compareSuggested}
                  labels={{
                    original: t("personas.editor.publishedVersion"),
                    suggested: t("personas.editor.unsavedDraft"),
                    unchangedLines: (count) =>
                      t("personas.editor.history.unchangedLines", { count }),
                    showLess: t("personas.editor.history.showLess"),
                    prevChange: t("personas.editor.history.prevChange"),
                    nextChange: t("personas.editor.history.nextChange"),
                    changePosition: (index, total) =>
                      t("personas.editor.history.changePosition", { index, total }),
                  }}
                  bodyClassName="max-h-64"
                />
              ) : (
                <p className="text-xs text-[var(--as-muted-fg)]">
                  {t("personas.editor.compareEmpty")}
                </p>
              )}
            </div>
          ) : null}
          <TemplatePromptField
            value={draft.promptTemplate}
            onChange={(value) => setField("promptTemplate", value)}
            variables={PERSONA_VARIABLES.map((key) => ({ key }))}
            maxLength={PROMPT_HARD_MAX}
            softMax={PROMPT_SOFT_MAX}
            disabled={readOnly}
            label={t("personas.editor.promptLabel")}
            hint={t("personas.editor.promptHint", { soft: PROMPT_SOFT_MAX, hard: PROMPT_HARD_MAX })}
            error={visibleErrors.prompt}
            labels={{
              variablesLabel: t("personas.editor.variables"),
              variablesHint: t("personas.editor.variablesHint"),
              insertVariable: (key) => t("personas.editor.insertVariable", { key }),
              byteCount: (value, max) => t("personas.editor.byteCount", { value, max }),
              softWarning: (max) => t("personas.editor.softWarning", { max }),
              overLimit: (max) => t("personas.editor.overLimit", { max }),
              tooManySubstitutions: (max) => t("personas.editor.tooManySubstitutions", { max }),
              unsupportedSyntax: t("personas.editor.unsupportedSyntax"),
              invalidEncoding: t("personas.editor.invalidEncoding"),
              unknownTokens: (tokens) => t("personas.editor.unknownTokens", { tokens: tokens.join(", ") }),
              preview: t("personas.editor.preview"),
              emptyVariables: t("personas.editor.emptyVariables"),
            }}
          />
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <div className="min-w-0">
              <PersonaResponseLanguageField
                value={draft.responseLanguage}
                onChange={(value) => setField("responseLanguage", value)}
                label={t("personas.editor.replyLanguage")}
                codes={responseLanguageCodes}
                disabled={readOnly}
                labels={{
                  label: t("personas.editor.replyLanguage"),
                  autoLabel: t("personas.editor.languageAuto"),
                  placeholder: t("personas.fields.replyLanguagePlaceholder"),
                  searchLabel: t("personas.fields.searchLanguages"),
                  searchPlaceholder: t("personas.fields.searchLanguagesPlaceholder"),
                  clearLabel: t("personas.fields.clear"),
                  emptyLabel: t("personas.fields.noLanguages"),
                }}
              />
            </div>
            <Textarea
              label={t("personas.editor.languageNotes")}
              value={draft.languageNotes}
              maxLength={PERSONA_LANGUAGE_NOTES_MAX}
              disabled={readOnly}
              rows={3}
              hint={t("personas.editor.languageNotesHint")}
              error={visibleErrors.languageNotes}
              onChange={(event) => setField("languageNotes", event.target.value)}
            />
          </div>
          <div className="mt-3 rounded-[var(--as-radius)] border border-[var(--as-border)] bg-[var(--as-surface-raised)] p-3">
            <p className="text-xs font-medium text-[var(--as-fg)]">
              {t("personas.editor.preview")}
            </p>
            <p className="mt-0.5 text-xs text-[var(--as-muted-fg)]">
              {admin && personaId && adminPreviewState === "loading"
                ? t("personas.editor.previewLoading")
                : t("personas.editor.previewHint", { tokens: String(shownPreview.estimate) })}
            </p>
            {admin && personaId && adminPreview?.error ? (
              <p role="alert" className="mt-1 text-xs text-[var(--as-danger)]">
                {adminPreview.error}
              </p>
            ) : null}
            <pre
              data-testid="persona-preview"
              className="mt-2 whitespace-pre-wrap break-words font-mono text-xs text-[var(--as-fg)]"
            >
              {shownPreview.text || t("personas.editor.previewEmpty")}
            </pre>
          </div>
        </SettingsSectionCard>

        <SettingsSectionCard
          name="tools"
          title={t("personas.editor.tools.title")}
          description={t("personas.editor.tools.hint")}
          icon={Sparkles}
          collapsible
          defaultOpen={sectionHashOpen("tools") || !draft.inheritTools}
          openRequest={sectionHashOpen("tools")}
          onOpenChange={(open) => syncSectionHash("tools", open)}
          summaryValue={toolsSummary}
        >
          <div className="mb-2">
            <SwitchRow
              label={t("personas.editor.inheritTools")}
              checked={draft.inheritTools}
              disabled={readOnly}
              onCheckedChange={(checked) => {
                setDraft((prev) => ({
                  ...prev,
                  inheritTools: checked,
                  toolRules: checked
                    ? prev.toolRules.map((row) => ({
                        tool_key: row.tool_key,
                        mode: "inherit" as const,
                      }))
                    : prev.toolRules,
                }));
                setSaveState("idle");
                setSaveError(null);
                setConflict(false);
                setErrors({});
              }}
              currentValue={t(
                draft.inheritTools
                  ? "personas.editor.inheritToolsOn"
                  : "personas.editor.inheritToolsOff",
              )}
            />
          </div>
          <p className="text-xs text-[var(--as-muted-fg)]">
            {catalog.length === 0
              ? t("personas.editor.tools.noCatalog")
              : t("personas.editor.tools.count", {
                  available: String(
                    catalog.filter((row) => row.available && row.entitled).length,
                  ),
                  total: String(catalog.length),
                })}
          </p>
          <p className="mt-2 text-xs text-[var(--as-muted-fg)]">
            {t("personas.editor.tools.grantHint")}{" "}
            <a className="underline" href={admin ? "/settings/tools" : "/settings/ai"}>
              {t(admin ? "personas.editor.tools.openGrants" : "personas.editor.tools.openAi")}
            </a>
          </p>
        </SettingsSectionCard>

        <SettingsSectionCard
          name="tool-rules"
          title={t("personas.editor.toolRules.title")}
          description={t("personas.editor.toolRules.hint")}
          icon={Sparkles}
          collapsible
          defaultOpen={sectionHashOpen("tool-rules") || !draft.inheritTools}
          openRequest={sectionHashOpen("tool-rules")}
          onOpenChange={(open) => syncSectionHash("tool-rules", open)}
          summaryValue={toolRulesSummary}
        >
          {!draft.inheritTools ? (
            <>
              <PersonaToolMatrix
                catalog={catalog}
                rules={draft.toolRules}
                onChange={(rules) => setField("toolRules", rules)}
                disabled={readOnly}
              />
              {visibleErrors.tools ? (
                <p role="alert" className="mt-2 text-sm text-[var(--as-danger)]">
                  {visibleErrors.tools}
                </p>
              ) : null}
            </>
          ) : (
            <p className="text-xs text-[var(--as-muted-fg)]">
              {t("personas.editor.inheritToolsOn")}
            </p>
          )}
        </SettingsSectionCard>

        {skillGroups.length > 0 ? (
          <SettingsSectionCard
            name="skills"
            title={t("personas.editor.skills.title")}
            description={t("personas.editor.skills.hint")}
            icon={Sparkles}
            collapsible
            defaultOpen={
              sectionHashOpen("skills") ||
              draft.skills.some((entry) => entry.activation !== "off")
            }
            openRequest={sectionHashOpen("skills")}
            onOpenChange={(open) => syncSectionHash("skills", open)}
            summaryValue={skillsSummary}
          >
            <p className="mb-3 text-xs text-[var(--as-muted-fg)]">
              {t("personas.editor.skills.manualUnsupported")}
            </p>
            <div className="space-y-3">
              {skillGroups.map((group) => {
                const row =
                  draft.skills.find((entry) => entry.skill_key === group.key) ?? {
                    skill_key: group.key,
                    skill_version_id: null,
                    activation: "off" as const,
                    variables: {},
                    priority: 0,
                  };
                const pinned = row.skill_version_id
                  ? group.versions.find((version) => version.id === row.skill_version_id)
                  : undefined;
                const stale = Boolean(row.skill_version_id && !pinned);
                const latest = group.versions[0];
                const updateRow = (patch: Partial<SkillDraft>) => {
                  const next = [...draft.skills];
                  const index = next.findIndex((entry) => entry.skill_key === group.key);
                  const updated: SkillDraft = { ...row, ...patch };
                  if (index >= 0) next[index] = updated;
                  else next.push(updated);
                  setField("skills", next);
                };
                return (
                  <div
                    key={group.key}
                    className="rounded-[var(--as-radius)] border border-[var(--as-border)] p-3"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <p className="text-sm font-medium text-[var(--as-fg)]">{group.title}</p>
                        <p className="text-xs text-[var(--as-muted-fg)]">
                          {t("personas.editor.skills.version", {
                            version: String(latest?.version ?? 1),
                          })}
                        </p>
                      </div>
                      <div className="min-w-44">
                        <Combobox
                          label={t("personas.editor.skills.activationFor", {
                            name: group.title,
                          })}
                          hideLabel
                          options={(["always", "available", "manual", "off"] as const).map(
                            (value) => ({
                              value,
                              label: t(
                                value === "manual"
                                  ? "personas.editor.skills.activation.manualUnsupportedOption"
                                  : `personas.editor.skills.activation.${value}`,
                              ),
                              disabled: value === "manual",
                            }),
                          )}
                          value={row.activation}
                          onChange={(value) =>
                            updateRow({
                              activation: value as SkillDraft["activation"],
                            })
                          }
                          disabled={readOnly}
                        />
                      </div>
                    </div>
                    <div className="mt-2 block space-y-1 text-xs">
                      <span className="text-[var(--as-muted-fg)]">
                        {t("personas.editor.skills.versionLabel")}
                      </span>
                      <Combobox
                        label={t("personas.editor.skills.versionFor", {
                          name: group.title,
                        })}
                        hideLabel
                        options={[
                          {
                            value: "",
                            label: t("personas.editor.skills.versionLatest"),
                          },
                          ...group.versions.map((version) => ({
                            value: version.id,
                            label: version.active
                              ? t("personas.editor.skills.versionCurrent", {
                                  version: String(version.version),
                                })
                              : t("personas.editor.skills.versionOption", {
                                  version: String(version.version),
                                }),
                          })),
                          ...(stale && row.skill_version_id
                            ? [
                                {
                                  value: row.skill_version_id,
                                  label: t("personas.editor.skills.versionMissing"),
                                },
                              ]
                            : []),
                        ]}
                        value={row.skill_version_id ?? ""}
                        onChange={(value) =>
                          updateRow({ skill_version_id: value || null })
                        }
                        disabled={readOnly}
                      />
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-2">
                      {pinned ? (
                        <Badge variant={pinned.active ? "success" : "outline"}>
                          {pinned.active
                            ? t("personas.editor.skills.current")
                            : t("personas.editor.skills.pinnedVersion", {
                                version: String(pinned.version),
                              })}
                        </Badge>
                      ) : null}
                      {stale ? (
                        <Badge variant="warning">{t("personas.editor.skills.stale")}</Badge>
                      ) : null}
                      {!row.skill_version_id ? (
                        <span className="text-xs text-[var(--as-muted-fg)]">
                          {t("personas.editor.skills.followLatest")}
                        </span>
                      ) : null}
                    </div>
                    <label className="mt-2 block space-y-1 text-xs">
                      <span className="text-[var(--as-muted-fg)]">
                        {t("personas.editor.skills.variables")}
                      </span>
                      <textarea
                        value={Object.entries(row.variables)
                          .map(([key, value]) => `${key}=${value}`)
                          .join("\n")}
                        onChange={(event) => {
                          const variables = Object.fromEntries(
                            event.target.value
                              .split("\n")
                              .map((line) => line.split("="))
                              .filter(([key]) => key && key.trim())
                              .map(([key, ...rest]) => [key!.trim(), rest.join("=").trim()]),
                          );
                          updateRow({ variables });
                        }}
                        disabled={readOnly}
                        rows={2}
                        placeholder={t("personas.editor.skills.variablesHint")}
                        className="w-full rounded-[var(--as-radius)] border border-[var(--as-border)] bg-[var(--as-surface)] p-2 font-mono text-xs text-[var(--as-fg)] disabled:opacity-60"
                      />
                    </label>
                  </div>
                );
              })}
            </div>
            {visibleErrors.skills ? (
              <p role="alert" className="mt-2 text-sm text-[var(--as-danger)]">
                {visibleErrors.skills}
              </p>
            ) : null}
          </SettingsSectionCard>
        ) : null}

        <SettingsSectionCard
          name="generation"
          title={t("personas.editor.generation")}
          description={t("personas.editor.generationHint")}
          icon={Braces}
          collapsible
          defaultOpen={sectionHashOpen("generation")}
          openRequest={sectionHashOpen("generation")}
          onOpenChange={(open) => syncSectionHash("generation", open)}
          summaryValue={generationSummary}
        >
          {Object.keys(draft.generationConfig).length > 0 ? (
            <dl className="space-y-1 text-xs">
              {Object.entries(draft.generationConfig).map(([key, value]) => (
                <div key={key} className="flex justify-between gap-2">
                  <dt className="text-[var(--as-muted-fg)]">{key}</dt>
                  <dd className="tabular-nums text-[var(--as-fg)]">{prettyValue(value)}</dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className="text-xs text-[var(--as-muted-fg)]">
              {t("personas.editor.generationDefault")}
            </p>
          )}
        </SettingsSectionCard>

        <SettingsSectionCard
          name="locales"
          title={t("personas.editor.locales.title")}
          description={t("personas.editor.locales.hint")}
          icon={Sparkles}
          collapsible
          defaultOpen={sectionHashOpen("locales")}
          openRequest={sectionHashOpen("locales")}
          onOpenChange={(open) => syncSectionHash("locales", open)}
          summaryValue={localeSummary}
        >
          <PersonaLocalesEditor
            locales={libraryLocales}
            activeLocale={activeLocale}
            onActiveLocaleChange={setActiveLocale}
            sourceLocale={draft.defaultLocale}
            onSourceLocaleChange={(locale) => {
              if (locale && locale !== draft.defaultLocale) {
                setField("defaultLocale", locale);
              }
            }}
            sourceLocaleOptions={sourceLocaleOptions}
            availableLocales={[...PRODUCT_LOCALES]}
            onAddLocale={addLocaleRow}
            onRemoveLocale={(locale) => {
              const next = draft.locales.filter((row) => row.locale !== locale);
              setField("locales", next);
              setGenerationErrors((prev) => {
                const copy = { ...prev };
                delete copy[locale];
                return copy;
              });
              if (activeLocale === locale) {
                setActiveLocale(next[0]?.locale ?? draft.defaultLocale);
              }
            }}
            onChange={(locale, patch) => patchLocaleRow(locale, patch)}
            generateAction={
              readOnly ? undefined : () => setGenerateDialogOpen(true)
            }
            generatingLocale={generatingLocale}
            generationErrors={generationErrors}
            generateDisabledReason={readOnly ? undefined : generateDisabledReason}
            maxLengths={{
              name: PERSONA_LOCALE_NAME_MAX,
              description: PERSONA_LOCALE_DESCRIPTION_MAX,
              languageNotes: PERSONA_LOCALE_LANGUAGE_NOTES_MAX,
            }}
            disabled={readOnly}
            error={visibleErrors.locales}
            labels={{
              title: t("personas.editor.locales.editorTitle"),
              localeSwitcherLabel: t("personas.editor.locales.switcherLabel"),
              localeOptionLabel: (endonym, code, badge) =>
                badge
                  ? t("personas.editor.locales.optionWithBadge", {
                      endonym,
                      code,
                      badge,
                    })
                  : t("personas.editor.locales.option", { endonym, code }),
              sourceBadge: t("personas.editor.locales.sourceBadge"),
              authoredBadge: t("personas.editor.locales.authored"),
              machineBadge: t("personas.editor.locales.machine"),
              needsReviewBadge: t("personas.editor.locales.needsReview"),
              notLocalizedBadge: t("personas.editor.locales.notLocalized"),
              publishedBadge: t("personas.editor.locales.published"),
              sourceLanguageLabel: t("personas.editor.sourceLanguage"),
              sourceLanguagePlaceholder: t("personas.editor.locales.sourcePlaceholder"),
              sourceLanguageDisabledHint: t("personas.editor.locales.sourceDisabledHint"),
              nameLabel: t("personas.editor.locales.name"),
              descriptionLabel: t("personas.editor.locales.description"),
              languageNotesLabel: t("personas.editor.locales.notes"),
              sourceFallback: (value) =>
                t("personas.editor.locales.sourceFallback", { value }),
              nameTooLong: () => t("personas.editor.validation.localeLength"),
              descriptionTooLong: () => t("personas.editor.validation.localeLength"),
              languageNotesTooLong: () => t("personas.editor.validation.localeLength"),
              generate: t("personas.editor.locales.generateFrom", {
                language: sourceLanguageLabel,
              }),
              generating: t("personas.editor.locales.generating"),
              generateNamed: (locale) =>
                t("personas.editor.locales.generateNamed", { locale }),
              addLocaleLabel: t("personas.editor.locales.add"),
              addLocalePlaceholder: t("personas.editor.locales.choose"),
              addLocale: t("personas.editor.locales.addAction"),
              removeLocale: t("personas.editor.locales.removeAction"),
              removeNamed: (locale) =>
                t("personas.editor.locales.remove", { locale }),
              empty: t("personas.editor.locales.empty"),
            }}
          />
          <p
            role="status"
            aria-live="polite"
            data-testid="persona-locale-generate-status"
            className="mt-2 min-h-4 text-xs text-[var(--as-muted-fg)]"
          >
            {generatingLocale
              ? t("personas.editor.locales.generatingLocale", {
                  locale: generatingLocale,
                })
              : generationNotice ?? ""}
          </p>
          {Object.entries(generationErrors).map(([locale, message]) => (
            <div
              key={locale}
              role="alert"
              data-testid={`persona-locale-generate-error-${locale}`}
              className="mt-1 flex flex-wrap items-center gap-2 text-xs text-[var(--as-danger)]"
            >
              <span>
                {t("personas.editor.locales.generateErrorFor", {
                  locale,
                  message,
                })}
              </span>
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="max-sm:min-h-11"
                disabled={Boolean(generatingLocale)}
                aria-label={t("personas.editor.locales.retryLocale", { locale })}
                onClick={() => void runLocalize([locale])}
              >
                {t("common.retry")}
              </Button>
            </div>
          ))}
          {activeDraftLocale?.source === "machine" ? (
            <div className="mt-2">
              <Badge variant="warning" data-testid="persona-locale-ai-review">
                {t("personas.editor.locales.aiGeneratedReview")}
              </Badge>
            </div>
          ) : null}
          <div
            data-testid="persona-locale-custom-add"
            className="mt-3 flex max-w-lg flex-wrap items-start gap-2"
          >
            <div className="min-w-48 flex-1">
              <Input
                label={t("personas.editor.locales.customLocale")}
                placeholder={t("personas.editor.locales.customLocalePlaceholder")}
                value={customLocale}
                disabled={readOnly}
                error={customLocaleError}
                onChange={(event) => setCustomLocale(event.target.value)}
              />
            </div>
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="max-sm:min-h-11"
              disabled={
                readOnly ||
                !isValidLocaleTag(customLocale.trim()) ||
                draft.locales.some((row) => row.locale === customLocale.trim())
              }
              onClick={() => {
                addLocaleRow(customLocale);
                setCustomLocale("");
              }}
            >
              {t("personas.editor.locales.addAction")}
            </Button>
          </div>
          {admin && activeLocaleMeta ? (
            <div
              data-testid="persona-locale-review"
              className="mt-4 flex flex-wrap items-center gap-2 rounded-[var(--as-radius)] border border-[var(--as-border)] bg-[var(--as-surface-raised)] px-3 py-2 text-xs"
            >
              <span className="font-medium text-[var(--as-fg)]">
                {t("personas.editor.locales.reviewTitle")}
              </span>
              <Badge variant={activeLocaleMeta.reviewed_at ? "success" : "outline"}>
                {activeLocaleMeta.reviewed_at
                  ? t("personas.editor.locales.reviewed")
                  : t("personas.editor.locales.notReviewed")}
              </Badge>
              {activeLocaleMeta.status !== "published" &&
              !activeLocaleMeta.reviewed_at ? (
                <Badge variant="warning">
                  {t("personas.editor.locales.needsReview")}
                </Badge>
              ) : null}
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="max-sm:min-h-11"
                disabled={busyAction === `review-${activeLocaleMeta.locale}`}
                onClick={() =>
                  void toggleLocaleReview(
                    activeLocaleMeta.locale,
                    !activeLocaleMeta.reviewed_at,
                  )
                }
              >
                {activeLocaleMeta.reviewed_at
                  ? t("personas.editor.locales.unmarkReviewed")
                  : t("personas.editor.locales.markReviewed")}
              </Button>
            </div>
          ) : null}
        </SettingsSectionCard>

        <section
          id="preview-json"
          data-testid="persona-json-section"
          aria-labelledby="persona-json-title"
          className="scroll-mt-4 rounded-xl border border-[var(--as-border)] bg-[var(--as-surface)] px-4 py-3 sm:px-5"
        >
          <span id="preview-json-anchor" className="sr-only" aria-hidden="true" />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="min-w-0">
              <h3
                id="persona-json-title"
                className="text-sm font-semibold text-[var(--as-fg)]"
              >
                {t("personas.editor.previewJson.title")}
              </h3>
              <p className="mt-0.5 text-xs text-[var(--as-muted-fg)]">
                {t("personas.editor.previewJson.description")}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="max-sm:min-h-11"
                aria-expanded={jsonOpen}
                aria-controls="persona-json-preview"
                onClick={toggleJson}
              >
                {jsonOpen ? (
                  <EyeOff className="h-4 w-4" aria-hidden />
                ) : (
                  <Eye className="h-4 w-4" aria-hidden />
                )}
                {jsonOpen
                  ? t("personas.editor.previewJson.hide")
                  : t("personas.editor.previewJson.show")}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="max-sm:min-h-11"
                onClick={() => void copyJson()}
              >
                <Copy className="h-4 w-4" aria-hidden />
                {t("personas.editor.previewJson.copy")}
              </Button>
            </div>
          </div>
          {jsonOpen ? (
            <pre
              id="persona-json-preview"
              data-testid="persona-json-preview"
              className="mt-3 max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-[var(--as-radius)] border border-[var(--as-border)] bg-[var(--as-surface-raised)] p-3 font-mono text-xs text-[var(--as-fg)]"
            >
              {payloadJsonPretty}
            </pre>
          ) : null}
          <p
            role="status"
            aria-live="polite"
            data-testid="persona-json-copy-status"
            className="mt-2 text-xs text-[var(--as-muted-fg)]"
          >
            {copyState === "copied"
              ? t("personas.editor.previewJson.copied")
              : copyState === "error"
                ? t("personas.editor.previewJson.copyFailed")
                : ""}
          </p>
        </section>

        {detail && (detail.versions ?? []).length > 0 ? (
          <SettingsSectionCard
            name="history"
            title={t("personas.editor.history.title")}
            description={t("personas.editor.history.hint")}
            icon={History}
            collapsible
            defaultOpen={sectionHashOpen("history")}
            openRequest={sectionHashOpen("history")}
            onOpenChange={(open) => syncSectionHash("history", open)}
          >
            <PersonaVersionHistory
              versions={libraryVersions}
              selectedVersionId={selectedVersionId}
              onCompare={(version) => void showDiff(version)}
              onRestore={admin ? (version) => setRestoreTarget(version) : undefined}
              restoringVersion={restoringVersionId}
              labels={{
                title: t("personas.editor.history.versionListLabel"),
                empty: t("personas.editor.history.empty"),
                versionLabel: (version) =>
                  t("personas.editor.history.versionLabel", {
                    version: String(version),
                  }),
                publishedBadge: t("personas.editor.history.published"),
                currentBadge: t("personas.editor.history.current"),
                compare: t("personas.editor.history.compare"),
                compareNamed: (version) =>
                  t("personas.editor.history.compareNamed", {
                    version: String(version),
                  }),
                restore: t("personas.editor.history.restore"),
                restoreNamed: (version) =>
                  t("personas.editor.history.restoreNamed", {
                    version: String(version),
                  }),
                restoring: t("personas.editor.history.restoring"),
                diffLabel: t("personas.editor.history.diffLabel"),
                diffEmpty: t("personas.editor.history.diffEmpty"),
              }}
              diffSlot={
                versionDiff ? (
                  <div className="space-y-2">
                    <p className="text-xs font-medium text-[var(--as-fg)]">
                      {t("personas.editor.history.diffTitle", {
                        from: String(versionDiff.from_version),
                        to: String(versionDiff.to_version),
                      })}
                    </p>
                    <PersonaDiffSections
                      diff={versionDiff}
                      promptSlot={
                        versionCompare ? (
                          <TextDiffView
                            original={versionCompare.original}
                            suggested={versionCompare.suggested}
                            labels={{
                              original: t("personas.editor.history.diffOriginal"),
                              suggested: t("personas.editor.history.diffSuggested"),
                              unchangedLines: (count) =>
                                t("personas.editor.history.unchangedLines", {
                                  count,
                                }),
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
            />
          </SettingsSectionCard>
        ) : null}

        {admin ? (
          <SettingsSectionCard
            name="default"
            title={t("personas.editor.default.title")}
            description={t("personas.editor.default.hint")}
            icon={Lock}
          >
            <p className="text-sm text-[var(--as-fg)]">
              {adminDefault?.persona_id
                ? t("personas.editor.default.current", {
                    name:
                      personas.find((row) => row.id === adminDefault.persona_id)?.name ??
                      t("personas.editor.default.unknown"),
                  })
                : t("personas.editor.default.none")}
            </p>
            <div className="mt-2 flex flex-wrap gap-2">
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="max-sm:min-h-11"
                disabled={!personaId || detail?.is_default || busyAction === "default"}
                onClick={() => void toggleAdminDefault()}
              >
                {t("personas.editor.default.set")}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="max-sm:min-h-11"
                disabled={!adminDefault?.persona_id || busyAction === "lock"}
                onClick={() => void toggleLock()}
              >
                {adminDefault?.locked
                  ? t("personas.editor.default.unlock")
                  : t("personas.editor.default.lock")}
              </Button>
            </div>
            {adminDefault?.locked ? (
              <p className="mt-2 text-xs text-[var(--as-muted-fg)]">
                {t("personas.editor.default.lockedHint")}
              </p>
            ) : null}
          </SettingsSectionCard>
        ) : lockedDefault ? (
          <p className="text-sm text-[var(--as-muted-fg)]">
            {t("personas.editor.defaultLocked")}
          </p>
        ) : null}
      </AdminResourceEditor>

      <ConfirmationModal
        open={leaveOpen}
        onOpenChange={setLeaveOpen}
        title={t("personas.editor.leaveTitle")}
        description={t("personas.editor.leaveBody")}
        confirmLabel={t("personas.editor.leaveConfirm")}
        cancelLabel={t("personas.editor.cancel")}
        destructive
        onConfirm={() => {
          setLeaveOpen(false);
          navigate(listHref);
        }}
      />

      <ConfirmationModal
        open={archiveOpen}
        onOpenChange={setArchiveOpen}
        title={t("personas.editor.archiveTitle")}
        description={t("personas.editor.archiveBody")}
        confirmLabel={t("personas.editor.archive")}
        cancelLabel={t("personas.editor.cancel")}
        destructive
        busy={busyAction === "archive"}
        typedEcho={{
          label: t("personas.editor.deleteEcho", { name: draft.name }),
          expected: draft.name,
          placeholder: draft.name,
        }}
        onConfirm={() => void confirmArchive()}
      />

      <ConfirmationModal
        open={restoreTarget !== null}
        onOpenChange={(open) => {
          if (!open) setRestoreTarget(null);
        }}
        title={t("personas.editor.restoreTitle", {
          version: String(restoreTarget?.version ?? ""),
        })}
        description={t("personas.editor.restoreBody", {
          version: String(restoreTarget?.version ?? ""),
        })}
        confirmLabel={t("personas.editor.restoreConfirm")}
        cancelLabel={t("personas.editor.cancel")}
        destructive
        busy={Boolean(busyAction?.startsWith("restore-"))}
        onConfirm={() => void confirmRestore()}
      />

      <ConfirmationModal
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title={t("personas.editor.deleteTitle")}
        description={t("personas.editor.deleteBody")}
        confirmLabel={t("personas.editor.delete")}
        cancelLabel={t("personas.editor.cancel")}
        destructive
        busy={busyAction === "delete"}
        typedEcho={{
          label: t("personas.editor.deleteEcho", { name: draft.name }),
          expected: draft.name,
          placeholder: draft.name,
        }}
        onConfirm={() => void confirmDelete()}
      />

      <ConfirmationModal
        open={discardOpen}
        onOpenChange={setDiscardOpen}
        title={t("personas.editor.discardDraftTitle")}
        description={t("personas.editor.discardDraftBody")}
        confirmLabel={t("personas.editor.discardDraft")}
        cancelLabel={t("personas.editor.cancel")}
        destructive
        busy={busyAction === "discard"}
        typedEcho={{
          label: t("personas.editor.deleteEcho", { name: draft.name }),
          expected: draft.name,
          placeholder: draft.name,
        }}
        onConfirm={() => void confirmDiscard()}
      />

      <PersonaPublishDialog
        open={publishOpen}
        onOpenChange={(open) => {
          setPublishOpen(open);
          if (!open) setPublishError(null);
        }}
        diff={
          publishDiff ? (
            <div className="space-y-2">
              <p className="text-sm text-[var(--as-muted-fg)]">
                {t("personas.editor.publishAudience")}
              </p>
              <p className="text-sm">
                {t("personas.editor.publishVersion", {
                  version: String(publishDiff.to_version ?? ""),
                })}
              </p>
              <PersonaPublishReviewAck
                locales={publishUnreviewedMachine}
                checked={publishReviewAck}
                onCheckedChange={setPublishReviewAck}
              />
              <PersonaDiffSections
                diff={publishDiff}
                promptSlot={
                  publishCompare ? (
                    <TextDiffView
                      original={publishCompare.original}
                      suggested={publishCompare.suggested}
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
        dirty={dirty}
        dirtyReason={t("personas.editor.saveBeforePublish")}
        submitting={publishBusy}
        submitDisabled={
          !publishDiff ||
          (publishUnreviewedMachine.length > 0 && !publishReviewAck)
        }
        error={publishError}
        onSubmit={() => void confirmPublish()}
        labels={{
          title: t("personas.editor.publishTitle"),
          description: t("personas.editor.publishBody"),
          changeNoteLabel: t("personas.editor.publishNote"),
          changeNotePlaceholder: t(
            "personas.editor.publishChangeNotePlaceholder",
          ),
          changeNoteRequired: t("personas.editor.publishNoteRequired"),
          dirtyNotice: (reason) =>
            t("personas.editor.publishDirtyNoticeWithReason", {
              reason: reason ?? "",
            }),
          diffLabel: t("personas.editor.publishDiff"),
          diffEmpty: t("personas.editor.publishDiffEmpty"),
          publish: t("personas.editor.publishConfirm"),
          cancel: t("personas.editor.cancel"),
          close: t("personas.editor.publishClose"),
        }}
      />
      <PersonaGenerateLocalesDialog
        open={generateDialogOpen}
        onOpenChange={setGenerateDialogOpen}
        sourceLocale={draft.defaultLocale}
        activeLocale={activeLocale}
        availableLocales={PRODUCT_LOCALES}
        locales={draft.locales}
        onGenerate={(targets) => void runLocalize(targets)}
      />
    </div>
  );
}
