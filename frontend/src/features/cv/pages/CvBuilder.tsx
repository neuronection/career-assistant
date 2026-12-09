import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router-dom";
import { Copy, Eye, FileText, Sparkles, X } from "lucide-react";
import { Button, EmptyState, Modal, ModalContent, ModalHeader, ModalTitle } from "@/components/ui";
import { UndoNotice } from "@neuronection/assistant-ui";
import { apiDetail } from "@/api/client";
import type { VariantGenerateRequest } from "@/features/cv/components/cv/VariantEditor";
import {
  aiAction,
  compileCv,
  createCoverLetter,
  createSynthItem,
  detachSynthPin,
  draftCoverLetter,
  duplicateCv,
  exportCv,
  fetchContextSources,
  fetchContextStatus,
  fetchCoverLetterBrief,
  fetchCv,
  fetchCvDesign,
  fetchSynthItems,
  generateSynthItems,
  fetchVersionPreview,
  fetchLint,
  fetchVersions,
  applyCvOps,
  deleteSynthItem,
  patchCv,
  patchSynthItem,
  previewCv,
  refreshSynthSourceState,
  restoreVersion,
  setContext,
  setContextItem,
  setSynthPin,
} from "@/api/cv";
import { useToastStore } from "@/stores/toastStore";
import { formatAbsolute } from "@/lib/time";
import { fetchTemplates } from "@/api/cvTemplates";
import { fetchPostings } from "@/api/postings";
import { fetchPhotoGallery, uploadGalleryPhoto, type GalleryPhoto } from "@/api/mePhoto";
import { BuilderToolbar, EXPORT_FORMATS, type ExportFormat } from "@/features/cv/components/cv/BuilderToolbar";
import { ParseViewDialog } from "@/features/cv/components/cv/ParseViewDialog";
import { BuildProgressCard } from "@/features/cv/components/cv/BuildProgress";
import { RunsPanelModal } from "@/features/cv/components/cv/RunsPanel";
import { AiToolbarCluster } from "@/features/cv/components/cv/AiToolbarCluster";
import { CritiqueCard } from "@/features/cv/components/cv/CritiqueCard";
import { openCvChat } from "@/features/chat/components/chat/cvChatLink";
import { contextSourceLink } from "@/lib/entityLinks";
import { useCvBuilderLink } from "@/stores/cvBuilderLinkStore";
import type { CvAssistantCritique, CvAssistantState } from "@/types/cvAssistant";
import { BLOCK_TYPES } from "@/features/cv/components/cv/blockTypes";
import { ContextPanel } from "@/features/cv/components/cv/ContextPanel";
import { EntityEditorModal } from "@/features/profile/components/profile/EntityEditorModal";
import { ItemBulletsEditorModal } from "@/features/cv/components/cv/ItemBulletsEditorModal";
import { VariantEditor, type VariantEditorBody } from "@/features/cv/components/cv/VariantEditor";
import { InspectorPanel, type InspectorTab } from "@/features/cv/components/cv/InspectorPanel";
import { ItemDrawer } from "@/features/cv/components/cv/ItemDrawer";
import { isDrawerSource } from "@/features/cv/components/cv/itemFields";
import { PreviewCanvas } from "@/features/cv/components/cv/PreviewCanvas";
import { TemplateGallery } from "@/features/cv/components/cv/TemplateGallery";
import { CommandPalette, type CommandItem } from "@/features/cv/components/cv/CommandPalette";
import { GenerateCvModal } from "@/features/cv/components/cv/GenerateCvModal";
import { LetterBriefPanel } from "@/features/cv/components/cv/LetterBriefPanel";
import { letterPropsOf } from "@/features/cv/components/cv/LetterSectionsEditor";
import { areaOf, areasForDesign, type CvArea } from "@/features/cv/components/cv/areas";
import type { CvTemplateSummary } from "@/types/cvTemplate";
import type { CvDesignTokens } from "@/types/cvTemplate";
import type {
  CoverLetterBriefOut,
  CoverLetterSuggestionOut,
  CvBlock,
  CvContextSelection,
  CvContextSourceOut,
  CvDocumentOut,
  CvLintReport,
  CvOverridePatch,
  CvProposal,
  CvRenderMetrics,
  CvSuggestionOut,
  CvSynthBullet,
  CvSynthItem,
  CvVersionOut,
} from "@/types/cv";
function refKey(sourceKey: string, itemId: string): string {
  return `${sourceKey}:${itemId}`;
}

function toBackendLength(length?: string): "short" | "medium" | "long" {
  if (length === "concise") return "short";
  if (length === "detailed") return "long";
  return "medium";
}

interface BuilderSnapshot {
  blocks: CvBlock[];
  overrides: Record<string, CvOverridePatch>;
  context?: Partial<CvContextSelection>;
}

type PendingSave =
  | { kind: "working"; snapshot: BuilderSnapshot }
  | {
      kind: "override";
      sourceKey: string;
      itemId: string;
      patch: CvOverridePatch;
      detach: boolean;
    }
  | {
      kind: "reset";
      sourceKey: string;
      itemId: string;
      field: string;
    };

interface NoticeState {
  message: string;
  undo?: () => void;
}

function conflictDocFrom(error: unknown): CvDocumentOut | null {
  const response = (
    error as { response?: { status?: number; data?: { detail?: unknown } } }
  )?.response;
  if (!response || response.status !== 409) return null;
  const detail = response.data?.detail;
  if (!detail || typeof detail !== "object") return null;
  const current = (detail as { current?: unknown }).current;
  return current && typeof current === "object"
    ? (current as CvDocumentOut)
    : null;
}

export function CvBuilder() {
  const { t } = useTranslation();
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const pushToast = useToastStore((state) => state.push);
  const [cv, setCv] = useState<CvDocumentOut | null>(null);
  const [sources, setSources] = useState<CvContextSourceOut[]>([]);
  const [allVariants, setAllVariants] = useState<CvSynthItem[]>([]);
  const synthPins = ((cv?.context?.synth_pins ?? {}) as Record<string, string>) ?? {};
  const synthItems = useMemo(
    () => allVariants.filter((item) => item.status !== "archived"),
    [allVariants]
  );
  const archivedVariants = useMemo(
    () => allVariants.filter((item) => item.status === "archived"),
    [allVariants]
  );
  const [variantEditor, setVariantEditor] = useState<{
    open: boolean;
    initial: CvSynthItem | null;
    sourceKey: string;
  }>({ open: false, initial: null, sourceKey: "" });
  const [entityEditor, setEntityEditor] = useState<{
    open: boolean;
    sourceKey: string;
    itemId: string | null;
  }>({ open: false, sourceKey: "", itemId: null });
  const [bulletsEditor, setBulletsEditor] = useState<{
    open: boolean;
    sourceKey: string;
    itemId: string;
  }>({ open: false, sourceKey: "", itemId: "" });
  const [bulletsProposal, setBulletsProposal] = useState<string[] | null>(null);
  const [templates, setTemplates] = useState<CvTemplateSummary[]>([]);
  const [savedPostings, setSavedPostings] = useState<{ id: string; title: string; org: string }[]>([]);
  const [photos, setPhotos] = useState<GalleryPhoto[]>([]);
  const [tailorPostingId, setTailorPostingId] = useState("");
  const [html, setHtml] = useState("");
  const [metrics, setMetrics] = useState<CvRenderMetrics>({});
  const [blocks, setBlocks] = useState<CvBlock[]>([]);
  const [overrides, setOverrides] = useState<Record<string, CvOverridePatch>>({});
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [versions, setVersions] = useState<CvVersionOut[]>([]);
  const polishVersion = versions.find(
    (version) =>
      (version.content as { polish?: unknown } | undefined)?.polish != null
  );
  const [lint, setLint] = useState<CvLintReport | null>(null);
  const [suggestion, setSuggestion] = useState<CvSuggestionOut | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [galleryOpen, setGalleryOpen] = useState(false);
  const [versionsOpen, setVersionsOpen] = useState(false);
  const [parseViewOpen, setParseViewOpen] = useState(false);
  const [runsOpen, setRunsOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [tone, setTone] = useState("");
  const [length, setLength] = useState("");
  const [versionPreview, setVersionPreview] = useState<{ version: number; html: string } | null>(null);
  const [inspectorTab, setInspectorTab] = useState<InspectorTab>("sections");
  const [activePane, setActivePane] = useState<"canvas" | "inspector">("canvas");
  const [previewLoading, setPreviewLoading] = useState(true);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [history, setHistory] = useState<{
    past: BuilderSnapshot[];
    future: BuilderSnapshot[];
  }>({ past: [], future: [] });
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [itemDrawer, setItemDrawer] = useState<{
    open: boolean;
    sourceKey: string;
    itemId: string;
    maxBullets: number;
  }>({ open: false, sourceKey: "", itemId: "", maxBullets: 8 });
  const [conflict, setConflict] = useState<CvDocumentOut | null>(null);
  const [pendingSave, setPendingSave] = useState<PendingSave | null>(null);
  const [critique, setCritique] = useState<CvAssistantCritique | null>(null);
  const [critiqueDismissed, setCritiqueDismissed] = useState(false);
  const [snapshotRows, setSnapshotRows] = useState<Record<string, unknown>>({});
  /** The applied-variant truth from the last preview — `{ref_key:
   * synth_id}` for pins that actually rendered; null until the first
   * resolution lands (stars cross-check it, null never flags). */
  const [synthApplied, setSynthApplied] = useState<Record<string, string> | null>(null);
  const [designState, setDesignState] = useState<CvDesignTokens | null>(null);
  const [designSaved, setDesignSaved] = useState<CvDesignTokens | null>(null);
  const [designMeta, setDesignMeta] = useState<{
    id: string;
    title: string;
    owned: boolean;
    ats_safe: boolean;
  } | null>(null);
  const [designApplying, setDesignApplying] = useState(false);
  const designDirty =
    !!designState &&
    !!designSaved &&
    JSON.stringify(designState) !== JSON.stringify(designSaved);
  void designApplying;
  const [photoUploading, setPhotoUploading] = useState(false);
  const [versionDiff, setVersionDiff] = useState<{
    version: number;
    newHtml: string;
    oldHtml: string;
  } | null>(null);
  const [brief, setBrief] = useState<CoverLetterBriefOut | null>(null);
  const [briefLoading, setBriefLoading] = useState(false);
  const [letterSuggestion, setLetterSuggestion] =
    useState<CoverLetterSuggestionOut | null>(null);
  const [aiDraft, setAiDraft] = useState(false);
  const [generateOpen, setGenerateOpen] = useState(false);
  const isLetter = cv?.kind === "cover_letter";
  const saveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const dragIndex = useRef<number | null>(null);
  const cvRef = useRef<CvDocumentOut | null>(null);
  const blocksRef = useRef<CvBlock[]>([]);
  const overridesRef = useRef<Record<string, CvOverridePatch>>({});
  const lastHistoryKey = useRef<{ key: string; at: number } | null>(null);
  const undoRef = useRef<() => void>(() => {});
  const redoRef = useRef<() => void>(() => {});
  undoRef.current = undo;
  redoRef.current = redo;

  useEffect(() => {
    cvRef.current = cv;
  }, [cv]);
  useEffect(() => {
    blocksRef.current = blocks;
  }, [blocks]);
  useEffect(() => {
    overridesRef.current = overrides;
  }, [overrides]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((open) => !open);
        return;
      }
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z") {
        event.preventDefault();
        if (event.shiftKey) redoRef.current();
        else undoRef.current();
        return;
      }
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "y") {
        event.preventDefault();
        redoRef.current();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const refreshSources = useCallback(async () => {
    try {
      const context = await fetchContextSources();
      setSources(context.sources);
    } catch {
      void undefined;
    }
  }, []);

  const bulletsEditorView = useMemo(() => {
    if (!bulletsEditor.open) return null;
    const rows = snapshotRows[bulletsEditor.sourceKey];
    const row = (Array.isArray(rows) ? rows : []).find(
      (entry) =>
        typeof entry === "object" &&
        entry !== null &&
        (entry as { id?: string }).id === bulletsEditor.itemId
    ) as
      | {
          title?: string;
          org?: string;
          org_name?: string;
          description?: string;
          achievements?: CvSynthBullet[];
        }
      | undefined;
    const key = `${bulletsEditor.sourceKey}:${bulletsEditor.itemId}`;
    const pinnedId = synthPins[key];
    const variant =
      synthItems.find(
        (item) => item.id === pinnedId && item.payload.achievements,
      ) ?? null;
    const patch = overrides[key];
    const overrideBullets = Array.isArray(patch?.achievements)
      ? (patch?.achievements as CvSynthBullet[])
      : null;
    return {
      head: { title: row?.title ?? "", org: row?.org ?? row?.org_name ?? "" },
      base: variant
        ? variant.payload.achievements ?? []
        : row?.achievements ?? [],
      override: overrideBullets,
      variantId: variant?.id ?? null,
      text: String(row?.description ?? ""),
    };
  }, [bulletsEditor, snapshotRows, synthPins, synthItems, overrides]);

  const closeBulletsEditor = useCallback(() => {
    setBulletsEditor({ open: false, sourceKey: "", itemId: "" });
    setBulletsProposal(null);
  }, []);

  const previewSeq = useRef(0);
  const refreshPreview = useCallback(async () => {
    const seq = ++previewSeq.current;
    setPreviewLoading(true);
    try {
      const result = await previewCv(id);
      if (seq !== previewSeq.current) return;
      setHtml(result.html);
      setMetrics(result.metrics);
      setBlocks(result.blocks ?? []);
      setSnapshotRows(result.resolution.snapshot ?? {});
      setSynthApplied(result.resolution.synth_applied ?? {});
      const next = new Set<string>();
      for (const [key, ids] of Object.entries(result.resolution.snapshot_index)) {
        for (const itemId of ids) next.add(refKey(key, itemId));
      }
      setSelected(next);
    } catch (err) {
      if (seq !== previewSeq.current) return;
      setError(apiDetail(err));
    } finally {
      if (seq === previewSeq.current) setPreviewLoading(false);
    }
  }, [id]);

  // Document-write ordering: every writer that installs a server document
  // takes a ticket; only the newest ticket may `setCv`, so a slow older
  // response can never overwrite a newer pin state.
  const docSeq = useRef(0);
  const refreshDocument = useCallback(async () => {
    const seq = ++docSeq.current;
    try {
      const document = await fetchCv(id);
      if (seq === docSeq.current) {
        cvRef.current = document;
        setCv(document);
      }
    } catch {
      // best-effort: the writer paths surface their own errors
    }
  }, [id]);

  const refreshMeta = useCallback(
    async (notifyProfileChanged = true) => {
      try {
        const [rows, report, status] = await Promise.all([
          fetchVersions(id),
          fetchLint(id),
          fetchContextStatus(id),
        ]);
        setVersions(rows);
        setLint(report);
        if (status.stale && notifyProfileChanged) {
          pushToast({
            title: t("cvBuilder.profileChangedTitle"),
            body: t("cvBuilder.profileChangedBody"),
            severity: "info",
            link: "",
          });
        }
      } catch (err) {
        setError(apiDetail(err));
      }
    },
    [id, pushToast]
  );

  const loadDesign = useCallback(async () => {
    try {
      const out = await fetchCvDesign(id);
      setDesignState(out.design);
      setDesignMeta(out.template);
      setDesignSaved(out.design);
    } catch (err) {
      setError(apiDetail(err));
    }
  }, [id]);

  const changeDesign = (patch: Partial<CvDesignTokens>) => {
    setDesignState((current) => (current ? { ...current, ...patch } : current));
  };

  const resetDesign = () => {
    setDesignState(designSaved ? { ...designSaved } : null);
  };

  const applyDesign = async () => {
    if (!designState || !designSaved) return;
    const patch: Record<string, unknown> = {};
    const saved = designSaved as unknown as Record<string, unknown>;
    for (const [key, value] of Object.entries(designState)) {
      if (JSON.stringify(value) !== JSON.stringify(saved[key])) {
        patch[key] = value;
      }
    }
    if (Object.keys(patch).length === 0) return;
    setDesignApplying(true);
    try {
      const out = await applyCvOps(id, [{ op: "update_design", design: patch }]);
      setDesignState(out.state.design ?? designState);
      setDesignSaved(out.state.design ?? designState);
      setHtml(out.state.html);
      setMetrics(out.state.metrics as CvRenderMetrics);
      const nextBlocks = out.state.blocks ?? [];
      setBlocks(nextBlocks);
      blocksRef.current = nextBlocks;
      if (out.state.document?.id) {
        setCv((prev) => {
          const next = prev
            ? ({ ...prev, ...out.state.document } as CvDocumentOut)
            : prev;
          if (next) cvRef.current = next;
          return next;
        });
      }
      void refreshDocument();
      void refreshMeta();
    } catch (err) {
      setError(apiDetail(err));
    } finally {
      setDesignApplying(false);
    }
  };

  const applyDocOptions = async (patch: {
    page_size?: string;
    max_pages?: number;
    language?: string;
  }) => {
    try {
      const out = await applyCvOps(id, [{ op: "set_doc_options", ...patch }]);
      setHtml(out.state.html);
      setMetrics(out.state.metrics as CvRenderMetrics);
      if (out.state.document?.id) {
        setCv((prev) => {
          const next = prev
            ? ({ ...prev, ...out.state.document } as CvDocumentOut)
            : prev;
          if (next) cvRef.current = next;
          return next;
        });
      }
      void refreshDocument();
    } catch (err) {
      setError(apiDetail(err));
    }
  };

  const applyCritiqueFixes = async (fixes: Record<string, string>) => {
    try {
      const out = await applyCvOps(id, [{ op: "update_design", design: fixes }]);
      setHtml(out.state.html);
      setMetrics(out.state.metrics as CvRenderMetrics);
      const nextBlocks = out.state.blocks ?? [];
      setBlocks(nextBlocks);
      blocksRef.current = nextBlocks;
      if (out.state.document?.id) {
        setCv((prev) => {
          const next = prev
            ? ({ ...prev, ...out.state.document } as CvDocumentOut)
            : prev;
          if (next) cvRef.current = next;
          return next;
        });
      }
      void refreshDocument();
      setCritique(null);
      void refreshMeta();
    } catch (err) {
      setError(apiDetail(err));
    }
  };

  useEffect(() => {
    setCritiqueDismissed(false);
  }, [critique]);

  useEffect(() => {
    if (isLetter) setInspectorTab("context");
  }, [isLetter]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [document, context, templateList, postings, photos, variants] = await Promise.all([
          fetchCv(id),
          fetchContextSources(),
          fetchTemplates().catch(() => []),
          fetchPostings({ saved: true }).catch(() => ({ items: [] })),
          fetchPhotoGallery().catch(() => []),
          fetchSynthItems().catch(() => [] as CvSynthItem[]),
        ]);
        if (cancelled) return;
        setCv(document);
        setSources(context.sources);
        setAllVariants(variants);
        setTemplates(templateList);
        setSavedPostings(
          postings.items.map((row) => ({
            id: String(row.id),
            title: row.title,
            org: row.org,
          }))
        );
        setPhotos(photos);
        setOverrides(document.working_content.overrides ?? {});
        setAiDraft(document.working_content?.generated_by === "cv_draft");
        setLoaded(true);
        await refreshPreview();
        await refreshMeta();
        void loadDesign();
      } catch (err) {
        if (!cancelled) {
          setError(apiDetail(err));
          setLoaded(true);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [id, refreshPreview, refreshMeta]);

  const snapshotOf = useCallback(
    (): BuilderSnapshot => ({
      blocks: blocksRef.current,
      overrides: overridesRef.current,
      context: cvRef.current?.context,
    }),
    []
  );

  const pushHistory = useCallback((historyKey?: string) => {
    const now = Date.now();
    if (
      historyKey &&
      lastHistoryKey.current?.key === historyKey &&
      now - lastHistoryKey.current.at < 1500
    ) {
      lastHistoryKey.current = { key: historyKey, at: now };
      return;
    }
    lastHistoryKey.current = historyKey ? { key: historyKey, at: now } : null;
    const snapshot = {
      blocks: blocksRef.current,
      overrides: overridesRef.current,
      context: cvRef.current?.context,
    };
    setHistory((h) => ({
      past: [...h.past.slice(-19), snapshot],
      future: [],
    }));
  }, []);

  const sendWorking = useCallback(
    async (snapshot: BuilderSnapshot) => {
      const expected = cvRef.current?.updated_at;
      const updated = await patchCv(id, {
        working_content: {
          blocks: snapshot.blocks,
          overrides: snapshot.overrides,
        },
        ...(expected ? { expected_updated_at: expected } : {}),
      });
      if (updated?.id) {
        cvRef.current = updated;
        setCv(updated);
      }
      return updated;
    },
    [id]
  );

  const handleSaveFailure = useCallback((err: unknown, pending: PendingSave) => {
    const current = conflictDocFrom(err);
    setSaveState("error");
    setPendingSave(pending);
    if (current) {
      // Keep the local edits; the banner lets the user reload deliberately.
      setConflict(current);
      return;
    }
    setError(apiDetail(err));
  }, []);

  const replayContext = useCallback(
    async (target?: Partial<CvContextSelection>) => {
      if (!target) return;
      const current = cvRef.current?.context ?? {};
      const currentMode = current.mode ?? "all";
      const targetMode = target.mode ?? "custom";
      if (currentMode !== targetMode) return;
      const keyOf = (ref: { source_key: string; item_id: string }) =>
        `${ref.source_key}:${ref.item_id}`;
      const currentInclude = new Set((current.include ?? []).map(keyOf));
      const currentExclude = new Set((current.exclude ?? []).map(keyOf));
      const targetInclude = new Set((target.include ?? []).map(keyOf));
      const targetExclude = new Set((target.exclude ?? []).map(keyOf));
      const includedIn = (
        mode: string,
        include: Set<string>,
        exclude: Set<string>,
        key: string
      ) =>
        mode === "all"
          ? !exclude.has(key)
          : mode === "none"
            ? include.has(key)
            : include.has(key) && !exclude.has(key);
      const keys = new Set([
        ...currentInclude,
        ...currentExclude,
        ...targetInclude,
        ...targetExclude,
      ]);
      try {
        for (const key of keys) {
          const separator = key.indexOf(":");
          const sourceKey = key.slice(0, separator);
          const itemId = key.slice(separator + 1);
          const was = includedIn(
            currentMode,
            currentInclude,
            currentExclude,
            key
          );
          const should = includedIn(
            targetMode,
            targetInclude,
            targetExclude,
            key
          );
          if (was !== should) {
            const updated = await setContextItem(id, sourceKey, itemId, should);
            if (updated?.id) {
              cvRef.current = updated;
              setCv(updated);
            }
          }
        }
        const currentPins = current.synth_pins ?? {};
        const targetPins = target.synth_pins ?? {};
        for (const key of new Set([
          ...Object.keys(currentPins),
          ...Object.keys(targetPins),
        ])) {
          if (currentPins[key] === targetPins[key]) continue;
          const separator = key.indexOf(":");
          const sourceKey = key.slice(0, separator);
          const itemId = key.slice(separator + 1);
          const updated = await setSynthPin(
            id,
            sourceKey,
            itemId,
            targetPins[key] ?? null
          );
          if (updated?.id) {
            cvRef.current = updated;
            setCv(updated);
          }
        }
        await refreshPreview();
      } catch (err) {
        setError(apiDetail(err));
        void refreshDocument();
      }
    },
    [id, refreshPreview, refreshDocument]
  );

  const persistWorking = useCallback(
    (next: BuilderSnapshot, immediate = false, historyKey?: string) => {
      pushHistory(historyKey);
      setBlocks(next.blocks);
      setOverrides(next.overrides);
      blocksRef.current = next.blocks;
      overridesRef.current = next.overrides;
      if (saveTimer.current) clearTimeout(saveTimer.current);
      saveTimer.current = null;
      const run = async () => {
        setSaveState("saving");
        try {
          await sendWorking(next);
          await refreshPreview();
          setSaveState("saved");
          setPendingSave(null);
        } catch (err) {
          handleSaveFailure(err, { kind: "working", snapshot: next });
        }
      };
      if (immediate) void run();
      else saveTimer.current = setTimeout(run, 500);
    },
    [handleSaveFailure, pushHistory, refreshPreview, sendWorking]
  );

  const commitWorking = useCallback(
    async (snapshot: BuilderSnapshot) => {
      if (saveTimer.current) {
        clearTimeout(saveTimer.current);
        saveTimer.current = null;
      }
      setBlocks(snapshot.blocks);
      setOverrides(snapshot.overrides);
      blocksRef.current = snapshot.blocks;
      overridesRef.current = snapshot.overrides;
      try {
        setSaveState("saving");
        await sendWorking(snapshot);
        await refreshPreview();
        setSaveState("saved");
        setPendingSave(null);
      } catch (err) {
        handleSaveFailure(err, { kind: "working", snapshot });
      }
    },
    [handleSaveFailure, refreshPreview, sendWorking]
  );

  function undo() {
    const previous = history.past[history.past.length - 1];
    if (!previous) return;
    if (saveTimer.current) {
      clearTimeout(saveTimer.current);
      saveTimer.current = null;
    }
    setHistory((h) => ({
      past: h.past.slice(0, -1),
      future: [...h.future, snapshotOf()],
    }));
    setNotice(null);
    void (async () => {
      await replayContext(previous.context);
      await commitWorking(previous);
    })();
  }

  function redo() {
    const next = history.future[history.future.length - 1];
    if (!next) return;
    setHistory((h) => ({
      past: [...h.past, snapshotOf()],
      future: h.future.slice(0, -1),
    }));
    void (async () => {
      await replayContext(next.context);
      await commitWorking(next);
    })();
  }

  useEffect(() => {
    return () => {
      if (saveTimer.current) clearTimeout(saveTimer.current);
    };
  }, []);

  const commitContextItem = useCallback(
    async (
      sourceKey: string,
      itemId: string,
      included: boolean,
      refresh = true
    ) => {
      try {
        const seq = ++docSeq.current;
        const updated = await setContextItem(id, sourceKey, itemId, included);
        if (seq === docSeq.current) {
          cvRef.current = updated;
          setCv(updated);
        }
        if (refresh) await refreshPreview();
      } catch (err) {
        setError(apiDetail(err));
        void refreshDocument();
      }
    },
    [id, refreshPreview, refreshDocument]
  );

  const activateVariant = useCallback(
    async (variant: CvSynthItem) => {
      try {
        await patchSynthItem(variant.id, { status: "active" });
        setAllVariants(await fetchSynthItems());
        setNotice({ message: t("cvSynth.activated") });
        await refreshPreview();
      } catch (err) {
        setError(apiDetail(err));
      }
    },
    [refreshPreview, t]
  );

  const resetVariant = useCallback(
    async (variant: CvSynthItem) => {
      try {
        await refreshSynthSourceState(variant.id);
        setAllVariants(await fetchSynthItems());
        await refreshPreview();
      } catch (err) {
        setError(apiDetail(err));
      }
    },
    [refreshPreview]
  );

  const deleteVariant = useCallback(
    async (variant: CvSynthItem) => {
      try {
        // The server pops any pins pointing at the row across ALL of
        // the user's CVs — refetch the document so local stars follow.
        await deleteSynthItem(variant.id);
        setAllVariants(await fetchSynthItems());
        setVariantEditor({ open: false, initial: null, sourceKey: "" });
        await refreshDocument();
        await refreshPreview();
        setNotice({ message: t("cvSynth.deleted", { defaultValue: "Variant deleted" }) });
      } catch (err) {
        setError(apiDetail(err));
      }
    },
    [refreshDocument, refreshPreview, t]
  );

  const commitSynthPin = useCallback(
    async (
      sourceKey: string,
      itemId: string,
      synthId: string | null,
      _slot: "text" | "bullets" = "text",
    ) => {
      const wasDraft =
        synthId !== null && synthItems.some((v) => v.id === synthId && v.status === "draft");
      try {
        // Surgical single-slot write: the server promotes drafts and
        // merges into the stored map — a stale local pin map can never
        // erase other slots' stars.
        const seq = ++docSeq.current;
        const updated = await setSynthPin(id, sourceKey, itemId, synthId);
        if (seq === docSeq.current) setCv(updated);
        if (wasDraft) {
          setAllVariants(await fetchSynthItems());
        }
        await refreshPreview();
      } catch (err) {
        setError(apiDetail(err));
        void refreshDocument();
      }
    },
    [id, synthItems, refreshPreview, refreshDocument]
  );

  // Plan 103 2d: optimistic landing — patch the saved row into the
  // list synchronously; the following fetch reconciles (position,
  // computed state).
  const absorbSynthRow = useCallback((row: CvSynthItem) => {
    setAllVariants((previous) => {
      const rest = previous.filter((item) => item.id !== row.id);
      return [row, ...rest];
    });
  }, []);

  // Plan-106 rework (two-layer model): the bullets editor writes a
  // bullets VARIANT (scope "bullets"), not a CV-local override — the
  // profile stays the base, the pinned variant owns the shown list.
  const saveVariant = useCallback(
    async (body: VariantEditorBody) => {
      try {
        const trackedId = body.persisted_id || variantEditor.initial?.id;
        if (trackedId) {
          await patchSynthItem(trackedId, {
            payload: body.payload,
            variant_key: body.variant_key,
          });
        } else {
          const created = await createSynthItem({
            refs: body.refs,
            scope: body.scope,
            payload: body.payload,
            variant_key: body.variant_key,
            target_posting_id: body.target_posting_id ?? undefined,
            voice: body.voice,
          });
          absorbSynthRow(created);
        }
        setVariantEditor({ open: false, initial: null, sourceKey: "" });
        setNotice({ message: t("cvSynth.saved") });
        setAllVariants(await fetchSynthItems());
        await refreshPreview();
      } catch (err) {
        setError(apiDetail(err));
      }
    },
    [variantEditor.initial, absorbSynthRow, refreshPreview, t]
  );

  const saveVariantAndUse = useCallback(
    async (body: VariantEditorBody) => {
      const trackedId = body.persisted_id;
      try {
        let row: CvSynthItem;
        if (trackedId) {
          row = await patchSynthItem(trackedId, {
            payload: body.payload,
            variant_key: body.variant_key,
            status: "active",
          });
        } else {
          row = await createSynthItem({
            refs: body.refs,
            scope: body.scope,
            payload: body.payload,
            variant_key: body.variant_key,
            target_posting_id: body.target_posting_id ?? undefined,
            voice: body.voice,
          });
        }
        absorbSynthRow(row);
        const promote = await patchSynthItem(row.id, { status: "active" });
        absorbSynthRow(promote);
        const firstRef = body.refs[0];
        if (firstRef) {
          const seq = ++docSeq.current;
          const updated = await setSynthPin(
            id,
            firstRef.source_key,
            firstRef.item_id,
            row.id,
          );
          if (seq === docSeq.current) setCv(updated);
        }
        setVariantEditor({ open: false, initial: null, sourceKey: "" });
        setNotice({ message: t("cvSynth.activated") });
        setAllVariants(await fetchSynthItems());
        await refreshPreview();
      } catch (err) {
        setError(apiDetail(err));
        void refreshDocument();
      }
    },
    [id, absorbSynthRow, refreshPreview, refreshDocument, t]
  );

  const generateVariantDraft = useCallback(
    async (
      request: VariantGenerateRequest,
      refs: { source_key: string; item_id: string }[]
    ) => {
      const out = await generateSynthItems({
        refs,
        action: request.action,
        language: request.language ?? request.target_language ?? "en",
        target_language:
          request.action === "translate" ? request.target_language : undefined,
        tone: request.tone ?? undefined,
        length: toBackendLength(request.length),
        instruction: request.instruction,
        translate_of: request.translate_of,
      });
      const row = out.items[0];
      if (!row) {
        throw new Error(t("cvSynth.noDraft", { defaultValue: "No draft was generated" }));
      }
      return {
        id: row.id,
        description: row.payload.description ?? "",
        achievements: row.payload.achievements ?? [],
        language: row.voice.language ?? "en",
      };
    },
    [t]
  );

  const flushPendingSave = useCallback(async () => {
    if (!saveTimer.current) return;
    clearTimeout(saveTimer.current);
    saveTimer.current = null;
    const snapshot: BuilderSnapshot = {
      blocks: blocksRef.current,
      overrides: overridesRef.current,
    };
    try {
      setSaveState("saving");
      await sendWorking(snapshot);
      setSaveState("saved");
      setPendingSave(null);
    } catch (err) {
      handleSaveFailure(err, { kind: "working", snapshot });
    }
  }, [handleSaveFailure, sendWorking]);

  const applyAssistantState = useCallback(
    (state: CvAssistantState) => {
      docSeq.current += 1;
      if (state.document?.id) {
        setCv((prev) => {
          const next = prev
            ? ({ ...prev, ...state.document } as CvDocumentOut)
            : prev;
          if (next) cvRef.current = next;
          return next;
        });
      }
      void refreshDocument();
      const nextBlocks = state.blocks ?? [];
      const nextOverrides = state.overrides ?? {};
      blocksRef.current = nextBlocks;
      overridesRef.current = nextOverrides;
      setBlocks(nextBlocks);
      setOverrides(nextOverrides);
      setHtml(state.html);
      setMetrics(state.metrics);
      setCritique(state.critique ?? null);
      setSynthApplied(state.resolution?.synth_applied ?? {});
      const next = new Set<string>();
      for (const [key, ids] of Object.entries(state.resolution?.snapshot_index ?? {})) {
        for (const itemId of ids) next.add(refKey(key, itemId));
      }
      setSelected(next);
      void refreshMeta();
    },
    [refreshMeta]
  );

  const lastBuilderState = useCvBuilderLink((state) => state.lastBuilderState);
  const clearBuilderState = useCvBuilderLink((state) => state.clearBuilderState);
  useEffect(() => {
    if (!lastBuilderState) return;
    // Consume it exactly once, and only if it belongs to THIS CV — a
    // leftover state from a chat turn on another CV must never
    // overwrite this builder's fresh data.
    clearBuilderState();
    if (lastBuilderState.document?.id === id) {
      applyAssistantState(lastBuilderState);
    }
  }, [lastBuilderState, applyAssistantState, clearBuilderState, id]);

  const dataRevision = useCvBuilderLink((state) => state.dataRevision);
  const refreshSynthRows = useCallback(async () => {
    try {
      setAllVariants(await fetchSynthItems());
    } catch {
      // best-effort: the preview refresh below is the visible part
    }
  }, []);
  useEffect(() => {
    // Plan 104: chat-side mutations (approved/reverted cards, write tools)
    // land server-side while this page is open — refetch the resolved CV
    // so the Studio stays current without a manual reload. Debounced so a
    // burst of approvals triggers one refresh. Plan 105: context sources
    // ride along (created entities must appear), and local (Studio-driven)
    // bumps skip the "Profile changed" toast — the user made the change.
    if (dataRevision === 0) {
      return;
    }
    const timer = setTimeout(() => {
      // Never race the editor's debounced autosave: commit pending local
      // edits FIRST (awaited), then pull the server's resolved state —
      // the document included, so chat-side pins reach the stars instead
      // of being clobbered by the next stale full-context write.
      void (async () => {
        await flushPendingSave();
        await refreshDocument();
        await refreshPreview();
        void refreshSources();
        void refreshMeta(useCvBuilderLink.getState().lastDataOrigin !== "local");
        void refreshSynthRows();
      })();
    }, 300);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dataRevision]);

  useEffect(() => {
    useCvBuilderLink.getState().registerFlush(() => void flushPendingSave());
    return () => useCvBuilderLink.getState().registerFlush(null);
  }, [flushPendingSave]);

  function applyIncluded(sourceKey: string, itemId: string, included: boolean) {
    const key = refKey(sourceKey, itemId);
    setSelected((previous) => {
      const next = new Set(previous);
      if (included) next.add(key);
      else next.delete(key);
      return next;
    });
  }

  function setItemIncluded(
    sourceKey: string,
    itemId: string,
    included: boolean,
    notifyRemoval = true
  ) {
    pushHistory();
    applyIncluded(sourceKey, itemId, included);
    void (async () => {
      await commitContextItem(sourceKey, itemId, included);
      if (notifyRemoval && !included) {
        const name =
          (sources.find((source) => source.key === sourceKey)?.items ?? []).find(
            (item) => item.item_id === itemId
          )?.label ?? itemId;
        setNotice({
          message: t("cvBuilder.sections.removed", { name }),
          undo: () => setItemIncluded(sourceKey, itemId, true, false),
        });
      }
    })();
  }

  function toggleItem(sourceKey: string, itemId: string) {
    const key = refKey(sourceKey, itemId);
    setItemIncluded(sourceKey, itemId, !selected.has(key));
  }

  function toggleGroup(source: CvContextSourceOut, includeAll: boolean) {
    const items = source.items ?? [];
    if (items.length === 0) return;
    pushHistory();
    setSelected((previous) => {
      const next = new Set(previous);
      for (const item of items) {
        const key = refKey(source.key, item.item_id);
        if (includeAll) next.add(key);
        else next.delete(key);
      }
      return next;
    });
    // One replacement write, not N surgical toggles: the server preserves
    // stored synth pins (replace_context), so a group toggle stays cheap.
    void (async () => {
      try {
        const seq = ++docSeq.current;
        const base = cvRef.current?.context ?? {};
        const mode = base.mode ?? "all";
        const include = new Map(
          (base.include ?? []).map((ref) => [refKey(ref.source_key, ref.item_id), ref])
        );
        const exclude = new Map(
          (base.exclude ?? []).map((ref) => [refKey(ref.source_key, ref.item_id), ref])
        );
        for (const item of items) {
          const key = refKey(source.key, item.item_id);
          const ref = { source_key: source.key, item_id: item.item_id };
          if (mode === "all") {
            if (includeAll) exclude.delete(key);
            else exclude.set(key, ref);
          } else if (mode === "none") {
            if (includeAll) include.set(key, ref);
            else include.delete(key);
          } else if (includeAll) {
            include.set(key, ref);
            exclude.delete(key);
          } else {
            exclude.set(key, ref);
            include.delete(key);
          }
        }
        const updated = await setContext(id, {
          mode,
          include: [...include.values()],
          exclude: [...exclude.values()],
        });
        if (seq === docSeq.current) {
          cvRef.current = updated;
          setCv(updated);
        }
        await refreshPreview();
      } catch (err) {
        setError(apiDetail(err));
        void refreshDocument();
      }
    })();
  }

  useEffect(() => {
    if (cv?.kind !== "cover_letter" || !cv.target_posting_id) {
      setBrief(null);
      return;
    }
    let cancelled = false;
    setBriefLoading(true);
    fetchCoverLetterBrief(cv.target_posting_id)
      .then((result) => {
        if (!cancelled) setBrief(result);
      })
      .catch(() => {
        if (!cancelled) setBrief(null);
      })
      .finally(() => {
        if (!cancelled) setBriefLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [cv?.kind, cv?.target_posting_id]);

  async function runLetterDraft() {
    setBusy("ai:cover_letter");
    setError("");
    try {
      const body: Record<string, unknown> = {};
      if (tone) body.tone = tone;
      if (length) body.length = length;
      setLetterSuggestion(await draftCoverLetter(id, body));
    } catch (err) {
      setError(apiDetail(err));
    } finally {
      setBusy("");
    }
  }

  const applyLetterDraft = useCallback(
    async (paragraphs: string[], draft: CoverLetterSuggestionOut["draft"]) => {
      const current = letterPropsOf(blocks);
      const letterBlock: CvBlock = {
        kind: "letter",
        props: {
          ...(current?.props ?? {}),
          salutation: draft.salutation || current?.props.salutation || "Dear Hiring Team,",
          closing: draft.closing || current?.props.closing || "Sincerely,",
          ...(draft.subject ? { subject: draft.subject } : {}),
          paragraphs,
        },
      };
      let next: CvBlock[];
      if (current) {
        next = blocks.map((block, position) =>
          position === current.index ? letterBlock : block
        );
      } else {
        next = [...blocks, letterBlock];
      }
      setLetterSuggestion(null);
      setNotice({ message: t("cvBuilder.draftApplied") });
      persistWorking({ blocks: next, overrides }, true);
    },
    [blocks, overrides, persistWorking]
  );

  function handleTailorRequest() {
    if (!tailorPostingId) return;
    void runAction("tailor", { posting_id: tailorPostingId });
  }

  function moveBlock(index: number, delta: number) {
    const next = [...blocks];
    const target = index + delta;
    if (target < 0 || target >= next.length) return;
    [next[index], next[target]] = [next[target], next[index]];
    persistWorking({ blocks: next, overrides }, true);
  }

  function moveBlockTo(index: number, to: number) {
    const next = [...blocks];
    if (to < 0 || to > next.length) return;
    const [moved] = next.splice(index, 1);
    next.splice(to > index ? to - 1 : to, 0, moved);
    persistWorking({ blocks: next, overrides }, true);
  }

  function assignArea(index: number, area: CvArea["id"]) {
    const source = blocks[index];
    if (!source || areaOf(source) === area) return;
    const marked = blocks.map((block, position) =>
      position === index
        ? { ...block, area, column: area as CvArea["id"] }
        : block
    );
    const lastInArea = marked.reduce(
      (last, block, position) =>
        position !== index && areaOf(block) === area ? position : last,
      -1
    );
    const [moved] = marked.splice(index, 1);
    marked.splice(lastInArea >= 0 ? lastInArea : marked.length, 0, moved);
    persistWorking({ blocks: marked, overrides }, true);
  }

  function removeBlock(index: number) {
    const next = blocks.filter((_, position) => position !== index);
    setNotice({ message: t("cvBuilder.sectionRemoved"), undo: () => undoRef.current() });
    persistWorking({ blocks: next, overrides }, true);
  }

  function addBlock(
    kind: string,
    area?: CvArea["id"],
    propsOverride?: Record<string, unknown>
  ) {
    const props = {
      ...(BLOCK_TYPES.find((type) => type.value === kind)?.props ?? {}),
      ...(propsOverride ?? {}),
    };
    const target = area ?? areas[0].id;
    const block: CvBlock =
      areas.length > 1 ? { kind, props, area: target, column: target } : { kind, props };
    const next = [...blocks];
    const last = next.map(areaOf).lastIndexOf(target);
    next.splice(last === -1 ? next.length : last + 1, 0, block);
    setNotice({ message: t("cvBuilder.sectionAdded") });
    persistWorking({ blocks: next, overrides }, true);
  }

  function duplicateBlock(index: number) {
    const source = blocks[index];
    if (!source) return;
    const area = areaOf(source);
    const copy: CvBlock = {
      kind: source.kind,
      props: JSON.parse(JSON.stringify(source.props ?? {})) as Record<string, unknown>,
      ...(source.area ? { area: source.area } : {}),
      ...(areas.length > 1 ? { column: area } : {}),
    };
    const next = [...blocks];
    next.splice(index + 1, 0, copy);
    setNotice({ message: t("cvBuilder.sectionDuplicated") });
    persistWorking({ blocks: next, overrides }, true);
  }

  function updateBlockProps(index: number, patch: Record<string, unknown>) {
    const next = blocks.map((block, position) =>
      position === index ? { ...block, props: { ...block.props, ...patch } } : block
    );
    persistWorking(
      { blocks: next, overrides },
      false,
      `block:${index}:${Object.keys(patch).sort().join(",")}`
    );
  }

  function updateOverride(ref: string, field: string, value: string) {
    persistWorking(
      {
        blocks,
        overrides: {
          ...overrides,
          [ref]: { ...(overrides[ref] ?? {}), [field]: value },
        },
      },
      false,
      `override:${ref}:${field}`
    );
  }

  function setBlockHidden(index: number, hidden: boolean) {
    const next = blocks.map((block, position) =>
      position === index ? { ...block, hidden } : block
    );
    persistWorking({ blocks: next, overrides });
  }

  const itemOptions = useMemo(() => {
    const out: Record<
      string,
      { id: string; label: string; detail?: string; stale?: boolean }[]
    > = {};
    for (const [key, rows] of Object.entries(snapshotRows)) {
      if (!Array.isArray(rows)) continue;
      const list = rows
        .map((row) => {
          const entry = row as {
            id?: string;
            item_id?: string;
            title?: string;
            program?: string;
            issuer?: string;
            label?: string;
            org?: string;
            org_name?: string;
            detail?: string;
            stale?: boolean;
          };
          return {
            id: String(entry.id ?? entry.item_id ?? ""),
            label: String(
              entry.title ?? entry.program ?? entry.issuer ?? entry.label ?? ""
            ),
            detail: String(entry.org ?? entry.org_name ?? entry.detail ?? ""),
            stale: entry.stale === true,
          };
        })
        .filter((entry) => entry.id && entry.label);
      if (list.length > 0) out[key] = list;
    }
    return out;
  }, [snapshotRows]);

  const allSkills = useMemo(() => {
    const source = sources.find((entry) => entry.key === "skills");
    return (source?.items ?? []).map((item) => ({
      id: item.item_id,
      label: item.label,
      detail: item.detail,
    }));
  }, [sources]);

  const includedSkillIds = useMemo(() => {
    const out = new Set<string>();
    for (const key of selected) {
      if (key.startsWith("skills:")) out.add(key.slice("skills:".length));
    }
    return out;
  }, [selected]);

  const summaryFallback = useMemo(() => {
    const value = snapshotRows.summary;
    if (value && typeof value === "object") {
      return String((value as { summary?: unknown }).summary ?? "");
    }
    return typeof value === "string" ? value : "";
  }, [snapshotRows]);

  const synthOptions = useMemo(
    () =>
      synthItems
        .filter((variant) => variant.status !== "archived")
        .map((variant) => {
          // Library rows from before typed payloads landed may omit
          // payload/voice — the unhandled error at this map broke the
          // whole vitest run in CI.
          const payload = variant.payload ?? { description: "", summary: "" };
          const voice = variant.voice ?? { language: "en" };
          return {
            id: variant.id,
            label:
              (payload.description || payload.summary || "").slice(0, 42) ||
              `${variant.variant_key} · ${voice.language}`,
            stale: variant.stale,
          };
        }),
    [synthItems]
  );

  const adoptDocument = useCallback((document: CvDocumentOut) => {
    cvRef.current = document;
    setCv(document);
    const nextBlocks = document.working_content?.blocks ?? blocksRef.current;
    const nextOverrides = document.working_content?.overrides ?? {};
    blocksRef.current = nextBlocks;
    overridesRef.current = nextOverrides;
    setBlocks(nextBlocks);
    setOverrides(nextOverrides);
  }, []);

  const summaryPinned = Boolean(synthPins["summary:summary"]);
  const detachSummaryPin = useCallback(async () => {
    try {
      const detached = await detachSynthPin(id, "summary", "summary");
      adoptDocument(detached);
      await refreshPreview();
    } catch (err) {
      setError(apiDetail(err));
    }
  }, [adoptDocument, id, refreshPreview]);

  const drawerItem = useMemo(() => {
    if (!itemDrawer.open) return null;
    const rows = snapshotRows[itemDrawer.sourceKey];
    const row = Array.isArray(rows)
      ? ((rows as Record<string, unknown>[]).find(
          (entry) =>
            String(entry.id ?? entry.item_id ?? "") === itemDrawer.itemId
        ) ?? null)
      : null;
    const ref = refKey(itemDrawer.sourceKey, itemDrawer.itemId);
    const pinnedId = synthPins[ref];
    const pinnedVariant =
      synthItems.find((variant) => variant.id === pinnedId) ?? null;
    const savedVariants = synthItems.filter((variant) =>
      (variant.source_refs ?? []).some(
        (sourceRef) =>
          sourceRef.source_key === itemDrawer.sourceKey &&
          sourceRef.item_id === itemDrawer.itemId
      )
    );
    const sourceItem = sources
      .find((source) => source.key === itemDrawer.sourceKey)
      ?.items.find((item) => item.item_id === itemDrawer.itemId);
    const label = String(
      row?.title ?? row?.program ?? row?.issuer ?? row?.label ??
        sourceItem?.label ?? itemDrawer.itemId
    );
    return {
      row,
      override: overrides[ref],
      pinnedVariant,
      savedVariants,
      label,
      maxBullets: itemDrawer.maxBullets,
    };
  }, [itemDrawer, snapshotRows, synthPins, synthItems, sources, overrides]);

  const itemsBlockBulletCap = useCallback((sourceKey: string) => {
    const block = blocksRef.current.find(
      (entry) =>
        entry.kind === "items" &&
        String(entry.props?.source_key ?? "experience") === sourceKey
    );
    const raw = Number(block?.props?.max_bullets ?? 8);
    return Number.isFinite(raw) ? Math.min(12, Math.max(1, raw)) : 8;
  }, []);

  const openItemDrawer = useCallback(
    (sourceKey: string, itemId: string, maxBullets?: number) => {
      if (!isDrawerSource(sourceKey)) return;
      setItemDrawer({
        open: true,
        sourceKey,
        itemId,
        maxBullets: maxBullets ?? itemsBlockBulletCap(sourceKey),
      });
    },
    [itemsBlockBulletCap]
  );

  const closeItemDrawer = useCallback(() => {
    setItemDrawer((current) => ({ ...current, open: false }));
  }, []);

  const saveItemOverride = useCallback(
    async (
      sourceKey: string,
      itemId: string,
      patch: CvOverridePatch,
      detach: boolean
    ) => {
      setSaveState("saving");
      setConflict(null);
      try {
        let base = cvRef.current;
        if (!base) return;
        if (detach) {
          const detached = await detachSynthPin(id, sourceKey, itemId);
          adoptDocument(detached);
          base = detached;
        }
        const ref = refKey(sourceKey, itemId);
        const stored = base.working_content?.overrides ?? {};
        const overrides = {
          ...stored,
          [ref]: { ...(stored[ref] ?? {}), ...patch },
        };
        const updated = await patchCv(id, {
          working_content: {
            blocks: base.working_content?.blocks ?? blocksRef.current,
            overrides,
          },
          expected_updated_at: base.updated_at,
        });
        adoptDocument(updated);
        await refreshPreview();
        setSaveState("saved");
        setPendingSave(null);
      } catch (err) {
        handleSaveFailure(err, {
          kind: "override",
          sourceKey,
          itemId,
          patch,
          detach,
        });
      }
    },
    [adoptDocument, handleSaveFailure, id, refreshPreview]
  );

  const saveBulletsOverride = useCallback(
    (key: string, entries: CvSynthBullet[]) => {
      const separator = key.indexOf(":");
      const sourceKey = key.slice(0, separator);
      const itemId = key.slice(separator + 1);
      void saveItemOverride(
        sourceKey,
        itemId,
        { achievements: entries },
        Boolean(synthPins[key])
      );
    },
    [saveItemOverride, synthPins]
  );

  const resetItemField = useCallback(
    async (sourceKey: string, itemId: string, field: string) => {
      setConflict(null);
      setSaveState("saving");
      try {
        const ref = refKey(sourceKey, itemId);
        let base = cvRef.current;
        if (!base) return;
        const pinned = Boolean(base.context?.synth_pins?.[ref]);
        if (pinned && (field === "description" || field === "achievements")) {
          const detached = await detachSynthPin(id, sourceKey, itemId);
          adoptDocument(detached);
          base = detached;
        }
        const overrides = {
          ...(base.working_content?.overrides ?? {}),
        };
        const existing = { ...(overrides[ref] ?? {}) };
        delete existing[field];
        if (Object.keys(existing).length > 0) overrides[ref] = existing;
        else delete overrides[ref];
        const updated = await patchCv(id, {
          working_content: {
            blocks: base.working_content?.blocks ?? blocksRef.current,
            overrides,
          },
          expected_updated_at: base.updated_at,
        });
        adoptDocument(updated);
        await refreshPreview();
        setSaveState("saved");
        setPendingSave(null);
      } catch (err) {
        handleSaveFailure(err, {
          kind: "reset",
          sourceKey,
          itemId,
          field,
        });
      }
    },
    [adoptDocument, handleSaveFailure, id, refreshPreview]
  );

  const retryPendingSave = useCallback(() => {
    if (!pendingSave) return;
    if (pendingSave.kind === "working") {
      // Recompute from the live local state — a stale captured snapshot
      // would drop edits made after the failed save.
      void commitWorking(snapshotOf());
    } else if (pendingSave.kind === "override") {
      void saveItemOverride(
        pendingSave.sourceKey,
        pendingSave.itemId,
        pendingSave.patch,
        pendingSave.detach
      );
    } else {
      void resetItemField(
        pendingSave.sourceKey,
        pendingSave.itemId,
        pendingSave.field
      );
    }
  }, [
    commitWorking,
    pendingSave,
    resetItemField,
    saveItemOverride,
    snapshotOf,
  ]);

  const keepEditingAfterConflict = useCallback(() => {
    const current = cvRef.current;
    if (!conflict) return;
    const merged = {
      ...(current ?? conflict),
      ...conflict,
      // Keep the local text/order; adopt only the server's metadata and
      // CAS token so the next save is accepted.
      working_content: {
        ...(conflict.working_content ?? {}),
        blocks: blocksRef.current,
        overrides: overridesRef.current,
      },
    } as CvDocumentOut;
    cvRef.current = merged;
    setCv(merged);
    setConflict(null);
    setSaveState("error");
  }, [conflict]);

  const reloadAfterConflict = useCallback(async () => {
    try {
      const document = await fetchCv(id);
      adoptDocument(document);
      setConflict(null);
      setPendingSave(null);
      setSaveState("idle");
      await refreshPreview();
    } catch (err) {
      setError(apiDetail(err));
    }
  }, [adoptDocument, id, refreshPreview]);

  const saveItemReusable = useCallback(
    async (
      sourceKey: string,
      itemId: string,
      payload: { description: string; achievements: CvSynthBullet[] }
    ) => {
      try {
        const created = await createSynthItem({
          refs: [{ source_key: sourceKey, item_id: itemId }],
          scope: "item",
          payload: {
            ...(payload.description.trim()
              ? { description: payload.description }
              : {}),
            ...(payload.achievements.length
              ? { achievements: payload.achievements }
              : { omit_bullets: true }),
          },
          voice: { language: cv?.language ?? "en" },
        });
        absorbSynthRow(created);
        setAllVariants(await fetchSynthItems());
        setNotice({ message: t("cvSynth.saved") });
      } catch (err) {
        setError(apiDetail(err));
      }
    },
    [absorbSynthRow, cv?.language, t]
  );

  const generateDrawerBullets = useCallback(
    async (sourceKey: string, itemId: string, description: string) => {
      const out = await aiAction(id, "bullet", {
        source_key: sourceKey,
        item_id: itemId,
        text: description,
      });
      const bullets = out.proposals[0]?.proposal.bullets ?? [];
      return bullets.map((text) => ({ text }));
    },
    [id]
  );

  const editInProfile = useCallback(
    (sourceKey: string, itemId: string) => {
      closeItemDrawer();
      navigate(contextSourceLink(sourceKey, itemId));
    },
    [closeItemDrawer, navigate]
  );

  const applyPhoto = useCallback(
    async (photoDocumentId: string) => {
      setError("");
      try {
        const seq = ++docSeq.current;
        const updated = await patchCv(id, {
          photo_document_id: photoDocumentId || null,
        });
        if (seq === docSeq.current) setCv(updated);
        await refreshPreview();
      } catch (err) {
        setError(apiDetail(err));
      }
    },
    [id, refreshPreview]
  );

  const handlePhotoUpload = useCallback(
    async (file: File) => {
      setError("");
      setPhotoUploading(true);
      try {
        const photo = await uploadGalleryPhoto(file);
        setPhotos(await fetchPhotoGallery());
        pushToast({
          title: t("cvBuilder.photoUploaded"),
          body: t("cvBuilder.photoUploadedBody", { filename: photo.filename }),
          severity: "success",
          link: "",
        });
        await applyPhoto(photo.document_id);
      } catch (err) {
        setError(apiDetail(err));
      } finally {
        setPhotoUploading(false);
      }
    },
    [applyPhoto, pushToast]
  );

  const applyTemplate = useCallback(
    async (templateId: string) => {
      setError("");
      try {
        const seq = ++docSeq.current;
        const updated = await patchCv(id, {
          template_id: templateId || null,
        });
        if (seq === docSeq.current) setCv(updated);
        await refreshPreview();
      } catch (err) {
        setError(apiDetail(err));
      }
    },
    [id, refreshPreview]
  );

  const renameCv = useCallback(
    async (title: string) => {
      setError("");
      try {
        const seq = ++docSeq.current;
        const updated = await patchCv(id, { title });
        if (seq === docSeq.current) setCv(updated);
      } catch (err) {
        setError(apiDetail(err));
      }
    },
    [id]
  );

  async function createMatchingLetter() {
    if (!cv?.target_posting_id) return;
    setBusy("letter");
    setError("");
    try {
      const letter = await createCoverLetter({
        posting_id: cv.target_posting_id,
        base_cv_id: cv.id,
        title: `Matching cover letter — ${cv.title}`.slice(0, 200),
      });
      navigate(`/cv/${letter.id}`);
    } catch (err) {
      setError(apiDetail(err));
    } finally {
      setBusy("");
    }
  }

  async function saveVersion() {
    setBusy("save");
    setError("");
    try {
      const result = await compileCv(id);
      await refreshMeta();
      setBusy("");
      setMetrics(result.metrics);
      pushToast({
        title: t("cvBuilder.versionSaved"),
        body: t("cvBuilder.versionSavedBody", { version: result.version.version }),
        severity: "success",
        link: "",
      });
    } catch (err) {
      setError(apiDetail(err));
      setBusy("");
    }
  }

  async function applyOverridePatch(target: Record<string, CvOverridePatch>) {
    persistWorking({ blocks, overrides: { ...overrides, ...target } }, true);
  }

  async function applyProposal(entry: CvProposal) {
    const field = entry.field ?? "description";
    const key = entry.ref ? refKey(entry.ref.source_key, entry.ref.item_id) : "summary:summary";
    if (entry.bullets?.length && entry.ref) {
      // Plan 106: bullet proposals never apply-all — they land in the
      // bullets editor as keep/discard chips against the current list.
      setNotice({ message: t("cvBuilder.proposalChipsHint") });
      setSuggestion(null);
      setBulletsEditor({
        open: true,
        sourceKey: entry.ref.source_key,
        itemId: entry.ref.item_id,
      });
      setBulletsProposal(entry.bullets);
      return;
    }
    setNotice({ message: t("cvBuilder.proposalApplied") });
    await applyOverridePatch({ [key]: { ...overrides[key], [field]: entry.text } });
    setSuggestion(null);
  }

  async function runAction(
    action: "summary" | "gaps" | "compaction" | "tailor" | "translate",
    ref?: { source_key?: string; item_id?: string; text?: string; posting_id?: string }
  ) {
    setBusy(`ai:${action}`);
    setError("");
    try {
      const body: Record<string, unknown> = { ...(ref ?? {}) };
      if (tone) body.tone = tone;
      if (length) body.length = length;
      const result = await aiAction(
        id,
        action,
        action === "gaps" ? (ref ?? {}) : body
      );
      setSuggestion(result);
    } catch (err) {
      setError(apiDetail(err));
    } finally {
      setBusy("");
    }
  }

  async function handleDuplicate() {
    setError("");
    try {
      const copy = await duplicateCv(id);
      window.location.assign(`/cv/${copy.id}`);
    } catch (err) {
      setError(apiDetail(err));
    }
  }

  async function handleExport(format: ExportFormat) {
    setBusy(`export:${format}`);
    setError("");
    try {
      const blob = await exportCv(id, format);
      const url = URL.createObjectURL(blob);
      if (format === "pdf") {
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = `${cv?.title ?? "cv"}.pdf`;
        anchor.click();
        URL.revokeObjectURL(url);
        await refreshMeta();
      } else {
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = `${cv?.title ?? "cv"}.${format === "ats_text" ? "txt" : format}`;
        anchor.click();
      }
      URL.revokeObjectURL(url);
      await refreshMeta();
    } catch (err) {
      const status = (err as { response?: { status?: number } }).response?.status;
      if (format === "pdf" && status === 503) {
        try {
          const result = await previewCv(id);
          const url = URL.createObjectURL(
            new Blob([result.html], { type: "text/html" })
          );
          window.open(url, "_blank");
          pushToast({
            title: t("cvBuilder.serverPdfUnavailable"),
            body: t("cvBuilder.printViewBody"),
            severity: "info",
            link: "",
          });
        } catch {
          setError(apiDetail(err));
        }
      } else {
        setError(apiDetail(err));
      }
    } finally {
      setBusy("");
    }
  }

  const overflow =
    lint?.metrics?.pages_actual_over_budget === true || metrics.overflow === true;
  const measuredPages = Number(lint?.metrics?.pages_actual) || 0;
  const pages = measuredPages || metrics.estimated_pages || 1;
  const pagesSource =
    lint?.metrics?.page_count_source === "pdf" ||
    lint?.metrics?.page_count_source === "last_export"
      ? lint.metrics.page_count_source
      : null;
  const maxPages = cv?.max_pages ?? 1;
  const currentLetter = isLetter ? letterPropsOf(blocks) : null;
  const activeDesign = templates.find(
    (row) => row.id === (cv?.template_id ?? "")
  )?.content?.design;
  const areas = areasForDesign(activeDesign as Partial<CvDesignTokens>);

  if (!loaded) {
    return (
      <div className="p-6 text-sm text-[var(--as-muted-fg)]">
        {t("templateEditor.loadingEditor")}
      </div>
    );
  }
  if (!cv) {
    return (
      <div className="p-6">
        <EmptyState icon={FileText} title={t("cvBuilder.notFound")} description={error || t("cvBuilder.maybeDeleted")} />
      </div>
    );
  }

  const commands: CommandItem[] = [
    { id: "save-version", label: t("templateEditor.saveVersion"), hint: t("cvBuilder.saveHint"), run: () => void saveVersion() },
    { id: "open-versions", label: t("cvBuilder.showVersions"), run: () => setVersionsOpen(true) },
    { id: "open-runs", label: t("cvBuilder.runs.title"), run: () => setRunsOpen(true) },
    { id: "browse-templates", label: t("cvBuilder.browseTemplates"), run: () => setGalleryOpen(true) },
    { id: "ask-ai", label: t("cvBuilder.askAssistant"), run: () => void openCvChat(id, "docked") },
    ...(isLetter
      ? [{ id: "ai-letter", label: t("cvBuilder.aiDraftLetter"), run: () => void runLetterDraft() }]
      : [
          { id: "ai-summary", label: t("cvBuilder.aiImproveSummary"), run: () => void runAction("summary") },
          { id: "ai-compaction", label: t("cvBuilder.aiTightenText"), run: () => void runAction("compaction") },
          { id: "ai-gaps", label: t("cvBuilder.aiFindGaps"), run: () => void runAction("gaps") },
          {
            id: "ai-translate",
            label: t("cvBuilder.aiTranslateTo", { lang: cv?.language?.toUpperCase() ?? "" }),
            run: () => void runAction("translate"),
          },
        ]),
    ...EXPORT_FORMATS.map((format) => ({
      id: `export-${format}`,
      label: t("cvBuilder.exportFormat", { format: format === "ats_text" ? "ATS text" : format.toUpperCase() }),
      run: () => void handleExport(format),
    })),
  ];

  return (
    <div className="ca-workspace flex min-h-0 flex-col gap-3 lg:h-full" data-testid="cv-builder">
      <BuilderToolbar
        title={cv.title}
        onRename={(title) => void renameCv(title)}
        versions={versions}
        lint={lint}
        pages={pages}
        maxPages={maxPages}
        overflow={overflow}
        pagesSource={pagesSource}
        saveState={saveState}
        saveBusy={busy === "save"}
        exportBusy={busy.startsWith("export:") ? busy.slice("export:".length) : ""}
        canUndo={history.past.length > 0}
        canRedo={history.future.length > 0}
        onSaveVersion={() => void saveVersion()}
        onExport={(format) => void handleExport(format)}
        onCreateLetter={
          !isLetter && cv.target_posting_id ? () => void createMatchingLetter() : null
        }
        letterBusy={busy === "letter"}
        aiCluster={
          <AiToolbarCluster
            mode={isLetter ? "cover_letter" : "resume"}
            busy={busy}
            translateLabel={`Translate → ${cv.language.toUpperCase()}`}
            hasTargetPosting={Boolean(cv.target_posting_id)}
            savedPostings={savedPostings}
            tailorPostingId={tailorPostingId}
            onTailorPostingChange={setTailorPostingId}
            onTailorRequest={handleTailorRequest}
            onRunAction={(action) => void runAction(action)}
            onDraftLetter={() => void runLetterDraft()}
            tone={tone}
            onToneChange={setTone}
            length={length}
            onLengthChange={setLength}
          />
        }
        onOpenVersions={() => setVersionsOpen(true)}
        onOpenParseView={() => setParseViewOpen(true)}
        onOpenRuns={() => setRunsOpen(true)}
        onOpenPolish={polishVersion ? () => setRunsOpen(true) : null}        onOpenPalette={() => setPaletteOpen(true)}
        onOpenAssistant={() => void openCvChat(id, "docked")}
        onUndo={undo}
        onRedo={redo}
      />

      {error && (
        <p role="alert" className="rounded border border-red-300 bg-red-50 p-3 text-sm text-red-700">
          {error}
        </p>
      )}

      {conflict && (
        <div
          role="alert"
          className="flex flex-wrap items-center gap-2 rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900"
          data-testid="cv-conflict-banner"
        >
          <span className="min-w-0 flex-1">
            <span className="block">{t("cvBuilder.conflict.title")}</span>
            <span className="mt-0.5 block text-xs text-amber-800" data-testid="cv-conflict-server">
              {t("cvBuilder.conflict.serverState", {
                title: conflict.title,
                date: formatAbsolute(conflict.updated_at),
              })}
            </span>
          </span>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void reloadAfterConflict()}
            data-testid="cv-conflict-reload"
          >
            {t("cvBuilder.conflict.reload")}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={keepEditingAfterConflict}
            data-testid="cv-conflict-keep"
          >
            {t("cvBuilder.conflict.keep")}
          </Button>
        </div>
      )}

      {saveState === "error" && !conflict && pendingSave && (
        <div
          role="alert"
          className="flex flex-wrap items-center gap-2 rounded border border-red-300 bg-red-50 p-3 text-sm text-red-700"
          data-testid="autosave-error"
        >
          <span className="min-w-0 flex-1">{t("cvBuilder.drawer.notSaved")}</span>
          <Button
            variant="outline"
            size="sm"
            onClick={retryPendingSave}
            data-testid="autosave-retry"
          >
            {t("cvBuilder.drawer.retry")}
          </Button>
        </div>
      )}

      {aiDraft && !isLetter && (
        <div
          className="flex flex-wrap items-center gap-2 rounded-lg border border-[var(--as-border)] bg-[color-mix(in_srgb,var(--as-accent)_8%,transparent)] p-3 text-sm"
          data-testid="ai-draft-banner"
        >
          <Sparkles className="h-4 w-4 text-[var(--as-accent)]" aria-hidden />
          <span className="min-w-0 flex-1 text-[var(--as-fg)]">{t("cvBuilder.aiDraftBanner")}</span>
          <Button variant="outline" size="sm" onClick={() => setGenerateOpen(true)} data-testid="regenerate-cv">
            {t("cvBuilder.regenerate")}
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setAiDraft(false)} data-testid="dismiss-ai-draft">
            {t("common.hide")}
          </Button>
        </div>
      )}

      <BuildProgressCard
        cvId={id}
        onOpenRuns={() => setRunsOpen(true)}
        onRunFinished={() => void refreshPreview().then(() => refreshMeta())}
      />

      <div className="ca-ws-switcher mb-2 flex shrink-0 gap-1" role="group" aria-label={t("experience.panesAria")} data-testid="pane-switcher">
        {(
          [
            ["canvas", t("cvBuilder.pane.preview")],
            ["inspector", t("cvBuilder.pane.inspector")],
          ] as const
        ).map(
          ([paneId, label]) => (
            <button
              key={paneId}
              type="button"
              aria-pressed={activePane === paneId}
              onClick={() => setActivePane(paneId)}
              data-testid={`pane-${paneId}`}
              className={`flex-1 rounded-lg border border-[var(--as-border)] px-2 py-1.5 text-xs font-medium transition-colors duration-150 ${
                activePane === paneId
                  ? "bg-[var(--as-surface-raised)] text-[var(--as-fg)]"
                  : "bg-[var(--as-surface)] text-[var(--as-muted-fg)]"
              }`}
            >
              {label}
            </button>
          )
        )}
      </div>

      <div className="ca-ws-grid ca-ws-grid-narrow grid min-h-0 flex-1 grid-cols-1 gap-3">
        <div
          className={`${
            activePane === "inspector" ? "flex" : "hidden"
          } ca-ws-pane cv-pane-enter min-h-0 flex-col rounded-xl border border-transparent bg-[var(--as-muted)] p-2.5`}
          data-testid="builder-inspector"
        >
          <InspectorPanel
            tab={inspectorTab}
            onTabChange={setInspectorTab}
            mode={isLetter ? "cover_letter" : "resume"}
            context={
              isLetter ? (
                <LetterBriefPanel brief={brief} loading={briefLoading} />
              ) : (
                <ContextPanel
                  sources={sources ?? []}
                  selected={selected}
                  onToggle={toggleItem}
                  onToggleGroup={(source, includeAll) => void toggleGroup(source, includeAll)}
                  synthPins={(cv?.context?.synth_pins as Record<string, string>) ?? {}}
                  appliedPins={synthApplied}
                  onPinVariant={(sourceKey, itemId, synthId, slot) =>
                    void commitSynthPin(sourceKey, itemId, synthId, slot)
                  }
                  variants={synthItems}
                  archivedVariants={archivedVariants}
                  onResetVariant={(variant) => void resetVariant(variant)}
                  onAddItem={(sourceKey) =>
                    setEntityEditor({ open: true, sourceKey, itemId: null })
                  }
                  onOpenItem={openItemDrawer}
                />
              )
            }
            letterProps={currentLetter?.props ?? null}
            onUpdateLetterProps={(patch) => {
              if (currentLetter) updateBlockProps(currentLetter.index, patch);
            }}
            letterSuggestion={letterSuggestion}
            onCloseLetterSuggestion={() => setLetterSuggestion(null)}
            onApplyLetterDraft={(paragraphs, draft) =>
              void applyLetterDraft(paragraphs, draft)
            }
            templateId={cv.template_id ?? ""}
            cvId={cv.id}
            cvUpdatedAt={cv.updated_at}
            onBrowseTemplates={() => setGalleryOpen(true)}
            design={designState}
            designTemplateMeta={designMeta}
            designDirty={designDirty}
            onDesignChange={changeDesign}
            onDesignApply={() => void applyDesign()}
            onDesignReset={resetDesign}
            pageSize={cv.page_size}
            onPageSize={(page_size) => void applyDocOptions({ page_size })}
            maxPages={cv.max_pages}
            onMaxPages={(max_pages) => void applyDocOptions({ max_pages })}
            language={cv.language}
            onLanguage={(language) => void applyDocOptions({ language })}
            photos={photos}
            photoId={cv.photo_document_id ?? ""}
            onPhoto={(photoId) => void applyPhoto(photoId)}
            photoUploading={photoUploading}
            onUploadPhoto={(file) => void handlePhotoUpload(file)}
            onError={setError}
            blocks={blocks}
            areas={areas}
            skills={allSkills}
            includedSkillIds={includedSkillIds}
            sources={sources}
            itemOptions={itemOptions}
            synthOptions={synthOptions}
            overrides={overrides}
            onUpdateOverride={updateOverride}
            summaryFallback={summaryFallback}
            summaryPinned={summaryPinned}
            onDetachSummary={() => void detachSummaryPin()}
            onAddBlock={addBlock}
            onMoveBlock={moveBlock}
            onAssignArea={assignArea}
            onDuplicateBlock={duplicateBlock}
            onRemoveBlock={removeBlock}
            onUpdateBlockProps={updateBlockProps}
            onSetBlockHidden={setBlockHidden}
            onRemoveItem={(sourceKey, itemId) =>
              setItemIncluded(sourceKey, itemId, false)
            }
            onEditItem={openItemDrawer}
            onToggleItem={(sourceKey, itemId, included) =>
              setItemIncluded(sourceKey, itemId, included)
            }
            dragIndexRef={dragIndex}
            onDragReorder={(target) => {
              if (dragIndex.current !== null) moveBlockTo(dragIndex.current, target);
              dragIndex.current = null;
            }}
            busy={busy}
            suggestion={suggestion}
            onCloseSuggestion={() => setSuggestion(null)}
            onApplyProposal={(entry) => void applyProposal(entry)}
          />
        </div>

        <div
          className={`${
            activePane === "canvas" ? "flex" : "hidden"
          } ca-ws-pane cv-pane-enter min-h-0 flex-col`}
          data-testid="builder-canvas"
        >
          {critique && !critiqueDismissed && (
            <div className="relative mb-2 shrink-0" data-testid="canvas-critique">
              <CritiqueCard
                critique={critique}
                onApplyFixes={(fixes) => void applyCritiqueFixes(fixes)}
                busy={busy.startsWith("ai:")}
              />
              <button
                type="button"
                aria-label={t("cvBuilder.dismissCritique")}
                title={t("cvBuilder.dismiss")}
                onClick={() => setCritiqueDismissed(true)}
                data-testid="dismiss-critique"
                className="absolute right-1.5 top-1.5 cursor-pointer rounded p-0.5 text-[var(--as-muted-fg)] transition-colors hover:bg-[var(--as-muted)] hover:text-[var(--as-fg)]"
              >
                <X className="h-3.5 w-3.5" aria-hidden />
              </button>
            </div>
          )}
          <PreviewCanvas
            html={html}
            loading={previewLoading}
            pageSize={cv?.page_size}
            pages={pages}
          />
        </div>
      </div>

      {notice && (
        <div
          className="fixed bottom-6 left-6 z-[var(--as-z-modal)]"
          data-testid="undo-notice-host"
        >
          <UndoNotice
            message={notice.message}
            actionLabel={notice.undo ? t("common.undo") : undefined}
            onUndo={() => {
              const action = notice.undo;
              setNotice(null);
              action?.();
            }}
            onDismiss={() => setNotice(null)}
            duration={6000}
          />
        </div>
      )}

      <RunsPanelModal
        open={runsOpen}
        onOpenChange={setRunsOpen}
        cv={cv}
        polishVersion={polishVersion}
      />
      <ParseViewDialog
        cvId={id}
        open={parseViewOpen}
        onOpenChange={setParseViewOpen}
      />
      <Modal open={versionsOpen} onOpenChange={(open) => !open && setVersionsOpen(false)}>
        <ModalContent size="md" aria-describedby={undefined}>
          <ModalHeader>
            <ModalTitle>{t("cvBuilder.versions")}</ModalTitle>
          </ModalHeader>
          <div className="max-h-[65vh] overflow-y-auto p-4 pt-0" data-testid="versions-panel">

            {versions.length === 0 ? (
              <p className="text-xs text-[var(--as-muted-fg)]">
                {t("cvBuilder.versionsEmpty")}
              </p>
            ) : (
              <ul className="space-y-1">
                {versions.map((version, position) => (
                  <li key={version.id} className="flex items-center gap-2 text-sm" data-testid="version-row">
                    <span className="flex-1">
                      v{version.version} · {version.created_by} ·{" "}
                      {formatAbsolute(version.created_at)}
                    </span>
                    {position + 1 < versions.length && (
                      <Button
                        variant="outline"
                        data-testid={`diff-version-${version.version}`}
                        onClick={async () => {
                          const previous = versions[position + 1];
                          setBusy(`diff:${version.version}`);
                          try {
                            const [newHtml, oldHtml] = await Promise.all([
                              fetchVersionPreview(id, version.version),
                              fetchVersionPreview(id, previous.version),
                            ]);
                            setVersionDiff({
                              version: version.version,
                              newHtml,
                              oldHtml,
                            });
                          } catch (err) {
                            setError(apiDetail(err));
                          } finally {
                            setBusy("");
                          }
                        }}
                      >
                        {t("cvBuilder.diffVersion", { version: version.version })}
                      </Button>
                    )}
                    <Button
                      variant="outline"
                      data-testid={`preview-version-${version.version}`}
                      onClick={async () => {
                        setBusy(`preview:${version.version}`);
                        try {
                          const html = await fetchVersionPreview(id, version.version);
                          setVersionPreview({ version: version.version, html });
                        } catch (err) {
                          setError(apiDetail(err));
                        } finally {
                          setBusy("");
                        }
                      }}
                    >
                      <Eye className="mr-1 h-3 w-3" /> {t("cvBuilder.preview")}
                    </Button>
                    <Button
                      variant="ghost"
                      onClick={async () => {
                        const document = await restoreVersion(id, version.version);
                        adoptDocument(document);
                        setVersionsOpen(false);
                        await refreshPreview();
                      }}
                    >
                      {t("cvBuilder.restore")}
                    </Button>
                  </li>
                ))}
              </ul>
            )}
                    </div>
          <div
            className="flex items-center justify-end gap-2 border-t border-[var(--as-border)] p-4 pt-3"
            data-testid="versions-footer"
          >
            <Button
              variant="outline"
              size="sm"
              onClick={() => void handleDuplicate()}
              data-testid="duplicate-cv"
            >
              <Copy className="mr-1 h-3.5 w-3.5" />
              {isLetter ? t("cvBuilder.duplicateLetter") : t("cvBuilder.duplicateCv")}
            </Button>
          </div>
        </ModalContent>
      </Modal>


      <Modal
        open={versionPreview !== null}
        onOpenChange={(open) => !open && setVersionPreview(null)}
      >
        <ModalContent
          size="xl"
          className="w-[92vw] max-w-[min(1100px,92vw)]"
          aria-describedby={undefined}
        >
          <ModalHeader>
            <div className="flex w-full items-center justify-between pr-6">
              <ModalTitle>
                {t("cvBuilder.previewVersion", { version: versionPreview?.version })}
              </ModalTitle>
              <Button
                variant="outline"
                data-testid="restore-from-preview"
                onClick={async () => {
                  if (!versionPreview) return;
                  const document = await restoreVersion(id, versionPreview.version);
                  adoptDocument(document);
                  setVersionPreview(null);
                  setVersionsOpen(false);
                  await refreshPreview();
                }}
              >
                {t("cvBuilder.restoreThisVersion")}
              </Button>
            </div>
          </ModalHeader>
          <div>
            <iframe
              title={t("cvBuilder.previewVersionTitle", { version: versionPreview?.version })}
              srcDoc={versionPreview?.html ?? ""}
              sandbox=""
              className="h-[70vh] w-full rounded border bg-white"
              data-testid="version-preview-frame"
            />
          </div>
        </ModalContent>
      </Modal>

            <Modal
        open={versionDiff !== null}
        onOpenChange={(open) => !open && setVersionDiff(null)}
      >
        <ModalContent
          size="xl"
          className="w-[92vw] max-w-[min(1100px,92vw)]"
          aria-describedby={undefined}
        >
          <ModalHeader>
            <ModalTitle>
              {t("cvBuilder.compareVersions", {
                newVersion: versionDiff?.version,
                oldVersion: (versionDiff?.version ?? 1) - 1,
              })}
            </ModalTitle>
          </ModalHeader>
          <div
            className="grid grid-cols-1 gap-4 sm:grid-cols-2"
            data-testid="version-diff-panel"
          >
            <figure className="space-y-1.5">
              <figcaption className="text-xs font-medium text-[var(--as-muted-fg)]">
                {t("cvBuilder.diffCurrent", { version: versionDiff?.version })}
              </figcaption>
              <div className="h-80 overflow-hidden rounded-lg border border-[var(--as-border)] bg-white">
                <iframe
                  title={t("cvBuilder.versionThumbnail", { version: versionDiff?.version })}
                  srcDoc={versionDiff?.newHtml ?? ""}
                  sandbox=""
                  className="h-[720px] w-[720px] origin-top-left scale-[0.45] border-0"
                  data-testid="version-diff-frame-new"
                />
              </div>
            </figure>
            <figure className="space-y-1.5">
              <figcaption className="text-xs font-medium text-[var(--as-muted-fg)]">
                {t("cvBuilder.diffPrevious", { version: (versionDiff?.version ?? 1) - 1 })}
              </figcaption>
              <div className="h-80 overflow-hidden rounded-lg border border-[var(--as-border)] bg-white">
                <iframe
                  title={t("cvBuilder.versionThumbnail", { version: (versionDiff?.version ?? 1) - 1 })}
                  srcDoc={versionDiff?.oldHtml ?? ""}
                  sandbox=""
                  className="h-[720px] w-[720px] origin-top-left scale-[0.45] border-0"
                  data-testid="version-diff-frame-old"
                />
              </div>
            </figure>
          </div>
          <div className="flex justify-end gap-2 px-4 pb-4">
            <Button
              variant="outline"
              data-testid="restore-from-diff"
              onClick={async () => {
                if (!versionDiff) return;
                const document = await restoreVersion(id, versionDiff.version);
                adoptDocument(document);
                setVersionDiff(null);
                setVersionsOpen(false);
                await refreshPreview();
              }}
            >
              {t("cvBuilder.restoreVersion", { version: versionDiff?.version })}
            </Button>
          </div>
        </ModalContent>
      </Modal>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        commands={commands}
      />

      <TemplateGallery
        open={galleryOpen}
        onClose={() => setGalleryOpen(false)}
        actionLabel={t("cvBuilder.applyToCv")}
        currentTemplateId={cv.template_id}
        cvId={cv.id}
        onUse={(template) => void applyTemplate(template.id)}
      />

      <GenerateCvModal open={generateOpen} onOpenChange={setGenerateOpen} />

      {variantEditor.open && (
        <VariantEditor
          open
          sources={sources ?? []}
          savedPostings={savedPostings}
          initial={variantEditor.initial}
          defaultLanguage={cv.language}
          defaultSourceKey={variantEditor.sourceKey}
          busy={busy !== ""}
          onActivate={async () => {
            if (variantEditor.initial)
              await activateVariant(variantEditor.initial);
            setVariantEditor({ open: false, initial: null, sourceKey: "" });
          }}
          onClose={() => setVariantEditor({ open: false, initial: null, sourceKey: "" })}
          onSubmit={saveVariant}
          onUseSaved={saveVariantAndUse}
          onGenerate={generateVariantDraft}
          onDelete={
            variantEditor.initial
              ? () => deleteVariant(variantEditor.initial as CvSynthItem)
              : undefined
          }
          variants={synthItems}
          synthPins={synthPins}
        />
      )}

      {entityEditor.open && (
        <EntityEditorModal
          sourceKey={entityEditor.sourceKey}
          itemId={entityEditor.itemId}
          onSaved={() => {
            setEntityEditor({ open: false, sourceKey: "", itemId: null });
            useCvBuilderLink.getState().notifyDataChanged("local");
          }}
          onClose={() => setEntityEditor({ open: false, sourceKey: "", itemId: null })}
        />
      )}

      {bulletsEditorView && (
        <ItemBulletsEditorModal
          sourceKey={bulletsEditor.sourceKey}
          itemId={bulletsEditor.itemId}
          head={bulletsEditorView.head}
          base={bulletsEditorView.base}
          override={bulletsEditorView.override}
          proposal={bulletsProposal ? { bullets: bulletsProposal } : null}
          onProposalConsumed={() => setBulletsProposal(null)}
          onGenerate={async () => {
            const out = await aiAction(id, "bullet", {
              source_key: bulletsEditor.sourceKey,
              item_id: bulletsEditor.itemId,
              text: bulletsEditorView.text,
            });
            const first = out.proposals[0];
            return first?.proposal.bullets ?? [];
          }}
          onCheck={async (bullets) =>
            (await aiAction(id, "bullet_review", { bullets })).bullet_checks
          }
          onSave={(entries) => {
            const key = `${bulletsEditor.sourceKey}:${bulletsEditor.itemId}`;
            closeBulletsEditor();
            saveBulletsOverride(key, entries);
          }}
          onReset={() => {
            const sourceKey = bulletsEditor.sourceKey;
            const itemId = bulletsEditor.itemId;
            closeBulletsEditor();
            void resetItemField(sourceKey, itemId, "achievements");
          }}
          onClose={closeBulletsEditor}
        />
      )}

      {itemDrawer.open && drawerItem && (
        <ItemDrawer
          open
          onOpenChange={(next) => {
            if (!next) closeItemDrawer();
          }}
          sourceKey={itemDrawer.sourceKey}
          itemId={itemDrawer.itemId}
          itemLabel={drawerItem.label}
          row={drawerItem.row}
          override={drawerItem.override}
          pinnedVariant={drawerItem.pinnedVariant}
          savedVariants={drawerItem.savedVariants}
          saveState={saveState}
          saveError={error}
          conflict={Boolean(conflict)}
          conflictServerTitle={conflict?.title}
          conflictServerDate={conflict ? formatAbsolute(conflict.updated_at) : undefined}
          maxBullets={drawerItem.maxBullets}
          onSave={(patch, options) =>
            void saveItemOverride(
              itemDrawer.sourceKey,
              itemDrawer.itemId,
              patch,
              options.detach
            )
          }
          onResetField={(field) =>
            void resetItemField(itemDrawer.sourceKey, itemDrawer.itemId, field)
          }
          onUseSavedVersion={(variantId) =>
            void commitSynthPin(itemDrawer.sourceKey, itemDrawer.itemId, variantId)
          }
          onEditSavedVersion={(variant) => {
            closeItemDrawer();
            setVariantEditor({ open: true, initial: variant, sourceKey: "" });
          }}
          onNewSavedVersion={() => {
            closeItemDrawer();
            setVariantEditor({
              open: true,
              initial: null,
              sourceKey: itemDrawer.sourceKey,
            });
          }}
          onSaveReusable={(payload) =>
            saveItemReusable(itemDrawer.sourceKey, itemDrawer.itemId, payload)
          }
          onEditInProfile={() =>
            editInProfile(itemDrawer.sourceKey, itemDrawer.itemId)
          }
          onGenerateBullets={(description) =>
            generateDrawerBullets(
              itemDrawer.sourceKey,
              itemDrawer.itemId,
              description
            )
          }
          onReload={() => void reloadAfterConflict()}
          onKeepEditing={keepEditingAfterConflict}
          onClose={closeItemDrawer}
        />
      )}
    </div>
  );
}
