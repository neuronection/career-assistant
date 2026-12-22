# Architecture

Career Assistant is a **dual-mode product**: a self-hosted web platform
(Postgres, Docker) and a local desktop app (pywebview + SQLite). Both modes
are first-class, CI-covered, and share one codebase — the schema is
dialect-aware (Postgres + SQLite verified) and neither mode may break the
other.

## Repo map

```text
├── backend/
│   ├── app/            # FastAPI: api/, services/, models, ai/, extensions/
│   ├── alembic/        # migrations (dialect-aware)
│   ├── careerassistant/  # desktop entrypoint (python -m careerassistant)
│   ├── tests/          # pytest (async; neuronection_career_test DB)
│   └── venv/           # dev virtualenv (PEP 668: never system Python)
├── frontend/           # React 18 + Vite + TS + Tailwind + Zustand SPA
├── docker/             # compose taxonomy + Dockerfile + nginx confs
├── packaging/          # PyInstaller spec, deb/AppImage/Windows build scripts
├── scripts/            # run-dev.sh, ops + test + seed scripts, dev lib
└── assets/             # canonical brand-kit matte PNG renders, no SVG logos (derived copies via scripts/sync-brand.sh)
```

## Runtime topology

```mermaid
flowchart LR
    subgraph Client["Browser or pywebview window"]
        FE[React SPA]
    end
    subgraph Server["One process: API + SPA (same origin)"]
        API["FastAPI REST · family auth sessions<br/>(cookie + CSRF; desktop one-time-code DIM or login)"]
        BG[Background tasks<br/>PDF parsing · AI generation]
        REG[Registries<br/>extensions · scheduler triggers<br/>chat tools · skill packs]
        MCP[MCP server<br/>/api/v1/mcp-server · /mcp alias<br/>read allowlist + proposal-only]
        EMB[Vector retrieval<br/>vector_* store · pgvector/sqlite-vec]
    end
    subgraph Data
        DB[(Postgres web / SQLite desktop<br/>typed columns + JSONB)]
        RQ[(Redis · reserved)]
    end
    LLM[Your LLM<br/>OpenAI-compatible]

    FE --> API
    API <--> DB
    API --> BG
    BG <--> DB
    REG --> API
    AG[Structured-output AI] --> LLM
    AG --> API
    MCP --> API
    EMB <--> DB
    EMB --> AG
```

The frontend talks to **domain endpoints** optimized for the UI (catalog
tree + graph, profile, matching, universities, chat, AI settings). All AI
work runs through one structured-output pipeline (`ainvoke_structured` in
the gateway, `app/ai/gateway.py`): resolved provider → LangChain chat
model (`app/ai/chat_models.py` is the only module that touches provider
SDKs) → pydantic-validated response → audited row in `ai_generations`.
There is no side door around it.

## Extension points are registries

- **Posting sources** only via the connector SDK (`app/extensions/`,
  entry-point group `career_assistant.connectors`, admin allowlist).
- **Periodic work** only via the scheduler (`app/services/scheduler/`;
  triggers via `career_assistant.scheduler_triggers`). The scheduler decides
  WHEN and only enqueues jobs.
- **Notifications** always flow through `NotificationService.emit` (single
  funnel; alert rules and their triggers live on `EngagementService`).
- **CV context sources** register in
  `app/services/cv/cv_context_service.py` (`register_context_source`): each
  source binds a profile entity to a typed resolver; selection resolves
  deterministically into the renderer snapshot with per-item traceability.
  Ineligible profile data is not registered — it cannot reach a CV.
  The experience table splits into three sources: `experience`
  resolves paid work only (jobs, internships, freelance), `projects`
  kind=project, `volunteer` kind=volunteer — keeping the generate
  machinery's `section kind == source_key` invariant, so generated CVs
  emit separate Work Experience / Projects / Volunteering sections.
- **Synthesized CV variants** live in the user-level
  `cv_synth_items` library (`app/services/cv/cv_synth_service.py`), not in
  the profile: each variant cites typed source refs + source content
  hashes (staleness/orphan detection). A pinned variant applies FIRST at
  resolution, the CV-local overrides merge next, and the pin overlay
  re-asserts the pinned row's own fields — precedence is
  **pin > override > source, per field**; every application is traced via
  `synth_applied` (the version's `context_resolution`, AND the live
  `GET /cv/{id}/context` / `POST /cv/{id}/preview` resolution payloads,
  so the UI's stars cross-check what actually rendered). The old
  `context.synth_mode` switch is gone. **One pin per item**:
  `swap_variant_payload` applies by FIELD PRESENCE
  (description present → text layer swapped; `achievements` present →
  the bullet list; both → full entry) regardless of the row's `scope`
  (now pure provenance shown as a badge — a bullets-only pin swaps just
  bullets; a merged row composes both). The library is multi-active; the
  per-CV pin is the single rendering truth. A pin is refused unless its
  `source_refs` cover the target item, and archiving (single PATCH or bulk)
  strips stars so a pinned star never dangles. A `synth_items` Highlights
  block lists only explicitly selected variants (`props.selected`) — the
  automatic all-candidates listing is a Wave-2 decision. The pin map carries one plain
  key per item (`{ref}`) — the `:bullets`-suffixed form is gone (nothing
  reads it any more) and all write paths, the bullets editor and `variant_pin` emit only the
  single key; the retired fold (formerly revision 0041) folded the
  legacy stars preserving per-field winners before the v0.17 baseline
  absorbed the result. Pins are written SURGICALLY —
  `PUT /cv/{id}/context/pin` (`{source_key, item_id, synth_id|null}`)
  read-modify-writes the one slot and promotes a pinned draft to active
  in the same commit, so a stale client map can never erase another
  slot's star (the builder adopts the returned document; a single-row
  `DELETE /cv/synth/{id}` likewise pops every star pointing at the row).
  A PINNED ref is EXCLUSIVE in the highlights snapshot: when the star
  cannot apply (draft/foreign language/other posting) the item renders
  profile text and NO other variant jumps in — the star never lies
  silently (the UI marks it amber "not rendering"). AI variant
  drafts go through the `cv_synth` gateway task; the CV copilot tools
  (`cv_synth_*`) are registry tools whose read members surface over MCP.
  One-shot generation is synth-aware: in `prefer` mode the
  draft graph's `collect` node applies the same overlay before drafting
  (matching via `match_for_user`, no `CvDocument` needed), and the plan
  node may propose ≤3 gap variants per run — grounded by the
  deterministic `synthesize` node as DRAFT rows whose text feeds the
  draft (never editor overrides); the run result records
  `synth_applied`/`synth_proposed` and `POST /cv/synth/preview` powers
  the modal's pre-run match hint. The main chat can manage variant
  defaults too: the chat-audience `variant_list`/`variant_pin`
  registry tools list the library and set/unset the per-item pin on an
  attached CV (a pinned draft promotes first — `pin inactive` stays
  unreachable).
- **Synth maturity in CV Studio**: the builder context panel
  renders the variant library as a synth tree under its sources
  (cross-listed per touched source, stale/orphan badges, status toggles
  with the per-item pin as the single rendering truth);
  manual variants are first-class — `POST /cv/synth` writes live
  variants through the shared `VariantEditor` (library page + builder
  context entry; language and posting scope recorded at creation, not
  editable after). The `synth` snapshot key is computed per CV in
  `CvBuilderService.resolution` (language + posting match via
  `match_for_user`, winner per ref, deduped to one entry per variant,
  excluded when already overlay-applied in `prefer` mode — never
  double-rendered) and consumed by the `synth_items` block kind
  ("Custom highlights": `title`, `selected` variant ids — empty =
  all applicable, `show_source_chips` prints the referenced items,
  `max_items`); markdown/ATS/DOCX exports branch on the kind via
  `_visible_blocks`. Item ordering is a JSONB block prop
  (`ItemsBlockProps.order`: ordered ids first, remainder in resolved
  order) applied by the renderer after its filters and before
  `max_items` truncation — the editor persists the full id array from
  the SectionsPanel reorder disclosure; `snapshot` rows carry their
  context item id (stamped in `resolution`) to make `order` robust
  against removed items.
- **CV block kinds** register in `app/services/cv/cv_blocks.py`
  (`register_block_kind`): a kind binds a props schema + renderer
  behavior; blocks carry an `area` mark (`main`/`sidebar`, legacy
  `column` accepted) that sidebar layouts honor when grouping columns
  (a `header` block may live in either column — the sidebar column
  inherits its text color for name/photo/contact, and skill bars/
  contact pieces switch to `currentColor` mixes for contrast). Cover
  letters reuse the pipeline through the `letter` kind. Design tokens
  include per-area paddings: `main_padding_mm` /
  `sidebar_padding_mm` (unset = legacy defaults); sidebar templates pair
  them with `margin_mm: 0` so each area owns its spacing instead of the
  page; `header_style: "band"` paints the name/contact header as a
  filled accent panel. The reference-banks pack ships
  photo + skill-bar magazine layouts (`coral-banner`, `charcoal-amber`)
  alongside the classic/sidebar rows. Later token additions (all
  additive, default = today's rendering): real `grouped` skills
  categories with `.skill-cat` subheadings, `show_heading_icons` +
  per-block `icon` (NULL = kind default, `""` = clear; glyphs from
  `cv_icons.SECTION_KIND_ICONS`), `photo_shape: "arch"`,
  `name_style: "accent_surname"` (a lighter tint wins inside band
  headers), `main_columns`/`sidebar_columns` newspaper flow (CSS
  multi-column; the overflow estimator halves the column share), and
  `font_stack: "embedded-sans" / "embedded-serif"` — vendored OFL WOFF2
  subsets inlined as data URIs by `cv_fonts.py` (files missing ⇒ the
  system stack trails, capability-detected).
- **CV polish loop** rides the same `cv_generate` background
  job after the `cv_draft` assemble node: the `cv_build_review` vision
  task (`app/ai/agents/cv_build_reviewer.py`) critiques the rendered
  pages + lint + a deterministic coverage matrix
  (`cv_context_service.build_coverage_matrix`), and a bounded
  fix/applicant node applies its `BuilderOp` suggestions through
  `cv_builder_chat.apply_operation` (same audited path as the
  copilot; op validation failures are logged and dropped). Design
  edits materialize as new template versions
  (`_styled_template` → `new_version`); variants ground through the
  `cv_synth` task and are kept (DRAFT row in `cv_synth_items`) or
  reverted by the next review. The polish trace lives on the final
  `ai_apply` version payload (`content["polish"]`) and in the job
  result — never in `working_content` (the builder replaces that
  dict).
- **UI-driven builder ops**: `POST /cv/{id}/ops` applies the
  same `BuilderOp` vocabulary through `cv_builder_chat.apply_operation`
  — buttons and the copilot converge on one audited code path (bank
  templates auto-customize to a private copy; every response carries
  the refreshed state incl. the effective `template_id`). The builder's
  Template tab (`GET /cv/{id}/design` for initial state) exposes the
  full `DesignTokens` editor plus printed-page visual review
  (`POST /cv/templates/{id}/visual-review`), and the copilot's
  structured critique renders in the AI tab with one-click
  `safe_token_fixes` apply.
- **Language-display registries** live in `app/services/cv/cv_languages.py`:
  ISO code → human name (30 languages, on-demand values render via
  title-cased fallback when the extraction/combobox vocabulary grows),
  profile level → representative CEFR band, and
  the proficiency-exam vocabulary that lets the `languages` block claim
  the latest matching certification inline (with
  `exclude_proficiency` dedupe on the certifications `items` block,
  plus an explicit `language_code` on certifications outranking the
  derived matcher). Templates select presentation props only; the merge
  logic is shared.
- **Metric dimensions** are a curated registry
  (`metric_dimensions` + `metric_category_anchors`, delivered by the
  reference-banks seed pack): `user_metric_profile` stores measured values
  with provenance; the fit engine, filters and weight sliders read the same
  dimension keys. `MetricRegistry` caches the published vocabulary in-process
  (invalidated on every pack apply) and the interest categories map to Holland
  letters through the anchor table — no code map. Before the bank is
  installed, profile saves and assessment completion skip metric writes and a
  direct recompute answers `METRIC_BANK_NOT_LOADED` (409).
- **The extraction feature map** lives in
  `app/services/feature_map.py`: rows bind every `PostingExtract` field
  to its real consumers, and the AI extraction prompt is generated from
  those rows — schema and prompt cannot drift.
- **CV pagination is estimated, then measured — the printed PDF is the
  truth**: `cv_renderer` computes `estimated_pages` from per-column wrap
  math (font size, page size, sidebar width all factor in) and honors
  them per column (two-column layouts fill max(main, sidebar) pages —
  the columns table-based so they fragment across print pages). Whenever
  the engine is reachable, `cv_pdf_service.measure_pages` prints the
  document once through the persistent headless-Chromium browser, counts
  the PDF's own page tree via pypdfium2 (never clamped) and rasterizes
  the exact printed pages for the vision critique; lint prefers that
  live print over the last export's stamp (`page_count_source` says
  which) and PDF exports stamp it onto the compiled version
  (`content.render.pages_actual`). Linux desktop packages bundle the
  Chromium headless shell, the Windows exe falls back to the system
  Edge/Chrome channels, and `careerassistant enginecheck` probes a
  frozen install; break-quality is CSS-only (`break-inside: avoid` on
  semantic units, `break-after: avoid` on headings).
- **Chat tools** register in `app/ai/tools/` (`AITool` data,
  single `run_tool` executor, entry-point group `career_assistant.tools`
  gated by `TOOL_PLUGINS_ALLOWLIST`). The autopilot's `run_autopilot` /
  `my_autopilot` are registry members with the `chat` audience; the CV
  builder copilot's `cv_*` operations are members with the
  `cv_builder` audience — read-scope state/visual-review plus write-scope
  builder mutations, all executing the same `cv_builder_chat` agent
  functions the turn loop uses.
- **Web tools**: `web_search` / `fetch_url` / `github_repo` are
  read-scope members with the `chat` + `mcp` audiences. `fetch_url`
  guards outbound requests (resolve-then-connect SSRF blocklist, manual
  redirect hops, size/time caps) and reduces HTML to text; JS-shell pages
  escalate to the persistent browser when present. `web_search`
  runs the ordered web-search provider list from settings
  (`web.search_providers` in `app_settings` — SearXNG plus keyed providers,
  catalog `contracts/search-providers.json`; the first enabled provider
  that answers wins, and the tool answers "none configured" gracefully). `github_repo` uses the GitHub REST API with an optional
  Fernet-encrypted token (`web.github_token`). Fetched content is
  untrusted: capped and wrapped as reference data in the prompt, never
  treated as instructions. The generate pipeline reuses them
  agentically (2026-09): an `enrich` node between `plan` and
  `synthesize` lets the model fetch up to 3 of the planned items' own
  linked pages (≤2 tool rounds via `gateway.ainvoke_agent` + `run_tool`)
  and the fetched text rides into that section's write brief as
  linked-source reference material — degrading silently when items
  carry no links or fetching is unavailable.
- **Skill packs** are versioned instruction data in
  `ai_skill_packs` (37-style immutable versions; the reference-banks pack
  carries them and an apply writes drafts). `app/ai/packs.py` resolves the latest
  published bank pack per task; the gateway appends it to the system
  prompt and pins `pack_key`/`pack_version` on every `ai_generations`
  row. Packs steer tone/structure only — validators are untouched.
- **Run linkage**: multi-step flows (CV generation, the polish loop) opt
  each gateway call into the audit ledger with a `RunRef` (run id =
  background-job id, stage label) — `ai_generations.run_id`/`run_stage`
  are plain nullable indexed columns (no FK), so the ledger outlives the
  run and single-call/sync paths stay indistinguishable from before
  (NULL columns, byte-identical behavior). The mid-run job mirror
  (`job.result.polish.llm_calls`) and the finalized polish trace carry
  the run's compact call ledger; an opt-in `with_audit_ref` on the
  gateway returns the audit row just written without a second SELECT.
  The read side over all the ledgers is the audit & monitoring surface
  (`/settings/audit` — `app/services/audit/`,
  `app/api/v1/audit.py`): the family reference implementation
  (`guidelines/observability.md` in the family dev repo).
  `GET /cv/{id}/runs` assembles per-CV runs (generation + every polish
  re-run) from the job rows and their run-linked audit rows — the
  builder's "Runs & metrics" popup (65.5) reads this, not a new ledger.
  The presentation layer is the family library `flow-trace` module
  (`FlowTraceCard` + `FlowTelemetryStrip`, schema-owned, zero app data
  joins); mock-provider rows badge as simulated, never fake spend.
- **MCP surfaces** live in the AI layer:
  `app/ai/mcp_server.py` exposes the explicit read allowlist plus
  proposal-only `profile_update` (Class-B card, never a direct write) over
  Streamable HTTP at canonical `/api/v1/mcp-server` and the local-only
  `/mcp` alias (FastMCP; product-owned `client_bindings`/grants in SQL,
  epoch/store fail-closed boot gate, redacted audit, per-host rate
  limiting via `CAREER_RATELIMIT_MCP`). Connected clients manage tokens in
  Settings → Tools → Connected clients (`/api/v1/me/mcp-clients`); admin
  policy/legacy migration lives at `/api/v1/admin/mcp-server`, while the
  old `/ai/mcp*` admin paths stay deprecated aliases. The client bridge
  (`app/extensions/mcp_bridge.py` + `ai_mcp_servers`) keeps
  registration/discovery/allowlist; protocol plumbing stays in
  `app/ai/mcp_client.py` (alignment R2). Bridge invocations are audited
  + budgeted as `mcp_tool_call`.
- **Vector retrieval** is one logical store with two deployment
  backends: `vector_spaces` / `vector_documents` / `vector_records`
  (`app/models/vector_model.py`) plus a per-space physical index —
  pgvector + HNSW on PostgreSQL, `sqlite-vec` `vec0` on desktop, and a
  capped exact-linear fallback without either extension. Composers
  (`app/services/vector_composers.py`) turn a posting, catalog job, skill or
  profile into named views; the `VECTOR_INDEX`/`VECTOR_RECONCILE` jobs embed
  only changed content and write through `app/storage/vector_store.py`. Reads
  go through `app/services/vector_retrieval_service.py` (query embedding →
  per-view ANN → chunk aggregation → weighted RRF), and
  `app/services/hybrid_search.py` keeps the lexical RRF math. `match_documents`
  compares a stored job/posting document's views on pinned view pairs (the
  catalog matching read in `app/services/catalog/job_match_service.py`), and
  `app/services/postings/semantic_rescue.py` turns that match into the bounded
  semantic rescue under the shared-skill gate. Semantic is a ranking signal,
  never a filter gate; every failure degrades to lexical with a structured
  reason. The legacy `ai_embeddings` store is gone (absent from the v0.17
  baseline).
- **Follow-up automation** is a scheduler slot
  (`system_followups` → `followup_sweep` job,
  `app/services/postings/followups_service.py`): a stateless sweep over applied
  `applications` (+7d/+14d nudges, interview/offer check-ins)
  emitting through the notification funnel; sent-state lives in
  notification dedup keys, prefs in `preferences["followups"]`
  (`GET/PATCH /me/followups`).
- **Applications are an event-sourced pipeline**: the
  `applications` row holds the current stage and the typed refs, while
  `application_events` is the append-only timeline — every stage
  transition goes through `app/services/postings/applications_service.py` and
  writes exactly one `stage_change` event. Future writers (116's
  follow-up sweep, 119's MCP proposals, 122's inbound webhooks) append
  events instead of introducing status columns.
- **Posting hygiene and capture** — `services/postings/hygiene_service.py`
  re-runs a deterministic cross-source duplicate scan (canonical URL, or
  organisation + title + location + salary overlap), stores high-confidence
  merges in `duplicate_of_id`, proposals in `trust_flags.duplicate_candidate`
  and never labels a scam. `services/postings/capture_service.py` reuses the
  manual-URL JSON-LD parser and the SSRF-guarded fetch, keyed by canonical
  URL. Both writers are ordinary posting writes; the admin console is
  `/admin/posting-hygiene`.
- **Contacts and outreach** — `models/contact_model.py` +
  `services/profile/contact_service.py`: one flat user-owned contact per
  person, a typed interaction log, and copy-only drafts through the
  existing `ASSIST` task. Application links are `SET NULL`, interactions
  cascade, and there is no second follow-up cadence.
- **One outbound guard core** — `services/integrations/webfetch.py` uses
  `extensions/polite_http.is_blocked_ip` for the IP/range policy while keeping
  its own no-robots/caps/SearXNG-loopback policy; connector fetches keep
  `polite_get`'s robots/domain/retry policy. The split is intentional (the
  two hosts fetch different things), but the blocking rules are shared.
- **Interop imports** — `services/profile/json_resume_service.py`
  exports/imports the JSON Resume shape review-first, and
  `services/postings/ics_import_service.py` maps the family `ics_codec`
  into proposed `interview_scheduled` events; the codec owns
  UTC/Windows TZIDs, BOM, cancellation and caps. Neither introduces a
  second ingest path.
- **Notification channels are a registry**
  (`app/services/notification_channels.py`): the `NotificationChannel`
  vocabulary now spans `in_app`/`desktop`/`browser`/`email`/`webhook`
  and `user_channel_configs` stores typed per-channel config, so 117
  registers the email/webhook dispatchers without a schema change.
  SMS is a stated non-goal; nothing reserves a slot for it.

## Seed providers and the pack lane

- **A provider publishes data packs, never code.** `seed_sources` describes
  where a pack comes from (`file` upload, `registry` index, public `git`),
  and `seed_source_versions` holds each fetched pack as an immutable,
  content-addressed version. Sync stores and registers `pending`; an admin
  approves the exact digest; only then does the planner apply it. No pack
  content is imported or executed.
- **The parser is pure and authoritative.** `app/core/seed_pack/` validates
  the manifest, item envelopes, identity grammar (`<type>:<body>`),
  connector keys/configs, endpoint domains, caps and digests. The pack
  digest is `sha256(canonical manifest, then \0path\0bytes per item file)`;
  it reproduces the published `seed-repo.json` digests exactly. The repo's
  `scripts/validate.mjs` catches contract shape; the app parser remains the
  authority.
- **Archives are read into memory, never extracted.** The pack-only zip
  extractor allows exactly `manifest.json` + `items/**.json`, refuses
  traversal/symlinks/encryption/duplicates and caps entries, bytes and
  compression ratio. Uploaded packs never reach `extractall` or the
  extension importer.
- **Bytes live in the object store.** `SeedPackStore` writes
  `seed-packs/<source_id>/<pack-digest>.zip` through the family storage seam
  and re-extracts/re-hashes on every read/write (`DIGEST_DRIFT`).
- **Fetch is out-of-band and never applies.** `ProviderSyncService`
  dispatches by source kind: public `git` (anonymous HTTPS, pinned ref,
  shallow checkout in a temp dir, discarded), `registry` (guarded
  `seed-repo.json` fetch with ETag/304 and per-file sha256) and `file`
  (admin upload through the pack-only extractor). Each source sync holds
  `provider_sync:<id>` on its
  `background_jobs` row, records a `seed_sync_runs` row, and registers a
  `pending` version idempotently on `(source_id, digest)`. The 60-minute
  scheduler tick sweeps only providers whose refresh is due. Audit rows ride
  `provider.*`; admins get `provider_update_available` /
  `provider_sync_failed` notifications through the one funnel.
- **Approval and apply are separate.** `SeedApplyService` moves a version
  `pending → approved/rejected` and `approved → revoked`; only an approved
  version applies. Approve/reject act on the exact digest; revoking the
  applied version restores the previous approved version (or drops the
  pointer) and replans the source set.
- **The planner diffs the whole source set.** Winners are recomputed from
  enabled approved versions by priority (higher wins); equal priority with
  different content is a typed conflict that refuses the whole apply and
  writes nothing. The diff is `create/update/noop/override/retire` per
  `seed_key`; `user_modified` rows surface as `override` until explicit
  adoption. Applies are serialized by the global `provider_apply` lock, run
  in one transaction, and keep `current_version_id` unchanged on failure.
- **Provenance is a projection.** `seed_item_provenance` records the winning
  version and content hash per entity; the preset/endpoint `state` remains
  the one liveness authority. Retirement flips `state` and a referencing
  `job_sources.support_status` — rows are never deleted.
- **Boot provisions no content.** The app ships no catalog, taxonomy or
  reference-bank rows; a fresh instance's surfaces are empty until an admin
  uploads a pack or applies one from a Git/index provider. An applied pack's
  presets start enabled (the approval is the gate; per-item switches remain
  the override). `GET /me/bootstrap` reports which reference banks are still
  empty (`catalog_empty` plus `reference_banks.{assessment,cv_templates,
  metrics,skill_packs}`) and the assessment, CV gallery, rankings and
  provider-hub surfaces render the matching empty notice with a Data
  providers action. The official
  repository is registered as one disabled tile per pack, read from the
  shipped snapshot
  `backend/app/data/seed_packs/official/index.json` (pinned ref and publisher
  in the same file): today `packs/neuronection/greece-ats`,
  `packs/neuronection/remote-boards`, `packs/neuronection/job-catalog` and
  `packs/neuronection/reference-banks`, all priority 100. Startup never
  fetches, so `backend/scripts/sync_official_index.py` regenerates that
  snapshot when the pin moves or a pack is added — a data change, not a code
  change. One provider owns exactly one pack (a version is one pack digest);
  `POST /admin/providers/import` adds every pack of any repository at
  runtime. Checking/enabling a tile stays an explicit admin act; the
  one-shot `migrate` registers the tiles (serve never fetches) and
  `POST /admin/providers/{id}/install` gives an official tile its one-click
  sync → approve → apply → enable path. Provisioning is idempotent in
  `app/seeds/run.py` (`ensure_seed_providers`).
- **Catalog packs reuse the same lane.** `0021` adds a stored `seed_key` to
  the catalog tables (nullable, unique where present); the adapters upsert by
  key, adopt pre-existing seeded rows on first apply, retire referenced rows
  (jobs/families/skills/interests/paths), delete only pack-owned relation
  edges, and restore rows that reappear. Catalog formats require the
  `official`/`operator` trust tier; links are reconciled per pair so admin/AI
  links survive, and the stage runs one vector-index enqueue per published
  job and one transferability recompute.

- **The legacy catalog imports fold into the lane.** `0019` synthesizes one
  approved `file` provider per stored catalog at priority 90, writes the
  preset/endpoint rows and provenance directly, and archives the exact v1
  blob plus the pack files (`migration_archive`). Invalid catalogs are
  quarantined as `rejected`; the upgrade never aborts. Downgrade restores
  the original setting.
- **Authoring is deterministic.** `backend/scripts/seed_pack.py
  check|pack|export` runs the same parser; export sorts item keys and
  refreshes manifest digests, and its round-trip is byte-identical.

## Deep extraction pipeline (extraction v6)

- **Two speeds, one queue.** The sync path's fast alias/keyword mapping
  stays as it was; the queued deep pass
  (`app/services/postings/extract_service.py`, `POSTING_EXTRACT`) is two
  bounded gateway calls. **Pass 1** is taxonomy-blind: the prompt carries
  no skill catalog and emits verbatim `raw_label`s with level, priority and
  evidence — honest
  new-skill discovery instead of model-echoed keys. **Pass 2**
  (`POSTING_SKILL_RESOLVE`, fast tier, `app/ai/agents/skill_resolver.py`)
  is one batched adjudication per posting — `match_key | new` for each
  label against that label's own candidate list; a returned key outside
  the offered set degrades to `new`.
- **Deterministic candidate matcher**
  (`app/services/postings/skill_candidates.py`). Top-k candidates (at most
  5) come from the exact `_taxonomy_index` claim first (terminal; the
  precedence law —
  deprecated rows are unmatched-exact fallbacks, never shadows), then
  in-repo trigram similarity over key/label/aliases, then skill-embedding
  cosine as a **ranking signal only** (missing/degraded vectors leave the
  lexical order intact). Proposed rows are full candidates, so a label can
  corroborate a still-proposed skill.
- **Apply, then promote.** Exact hits resolve without an AI call; matched
  keys tag `posting_skills` (level/priority from pass 1); unmatched labels
  go through the existing `propose()` seam and its corroboration. The
  corroborated auto-promote loop runs **after** the apply transaction
  commits (`TaxonomyService.promote` commits on its own terms), behind the
  near-duplicate dedup gate: an active skill at/above the trigram or
  cosine bar keeps the row proposed and stamps
  `provenance["auto_promote_blocked"]` — never auto-merged.
- **Stored shape and replay.** `posting.extract["skills"]` entries keep
  both `raw_label` and `skill_key` (null when new) plus bounded
  `resolution` provenance (`via` = exact|pass2|new, ≤5 candidates, verdict
  confidence); `EXTRACT_VERSION = 6`. Version 6 added the eligibility facts
  (`work_authorization`, structured `language_requirements`, the
  scale-scoped `grade_requirement`, `opportunity_type`, `application_deadline`)
  with the same evidence/confidence discipline; the bounded backfill
  re-queues older rows through `POSTING_EXTRACT`. A `POSTING_EXTRACT` payload with
  `mode: "resolve"` re-runs only the matcher + pass 2 over those stored
  labels, journaled as `extract_llm` with `operation.replay`, so taxonomy
  merges and promotions replay without pass-1 spend; pre-v5 rows carry no
  replayable `raw_label` and re-extract on demand.
- **Observability and tuning.** Job results carry `labels`, `exact_hits`,
  `pass2_matches`, `new_proposals`, `gate_blocks`, `degraded` and `replay`;
  `GET /admin/taxonomy/resolution/stats` aggregates the last run and
  rolling rates from `background_jobs.result` on both dialects. The admin
  `/settings/taxonomy` **Relations → Resolution** section edits the
  `posting_resolve.thresholds` `AppSetting` (candidate floors, top-k,
  dedup bars, corroboration minimum/cap) and enqueues bulk replays
  (`/admin/postings/replay`). Skill vectors live in the family vector store
  (`vector_documents.kind="skill"`, key+label+aliases; content-hash
  reconciled by the `VECTOR_RECONCILE` pass).

## Postings & Explore read path

- **Filtering and paging happen in SQL**
  (`app/services/postings/explore_service.py`). Every filter dimension —
  including `education_min` (normalized education tokens ranked by `EducationLevelOrder`) and `languages` (the
  posting's extracted language list) — compiles to a SQL predicate, so the
  database selects candidates instead of loading the whole table into
  Python. `total` is one exact count over the same predicate set.
- **Cursor pagination is keyset-based** on `(sort key, id)`. `fresh` and
  `salary` page entirely in SQL (id as the stable tiebreak, NULLs last),
  so a cursor page never drifts when rows are inserted above it.
- **Fit and relevance rank a bounded recency window.** A global fit order
  would require scoring every posting — the O(all-postings) cliff this
  plan removes. Both sorts fetch the newest `limit × 5` matching postings
  (floor 100, cap 500) and rank inside it; `total` stays the exact
  filtered count and cursors pin the window frontier (same cursor ⇒ same
  window across writes). Relevance keeps hybrid RRF as a ranking signal
  over that window — semantic never becomes a filter gate.
- **`posting_fits` is the fit cache** (`app/services/postings/posting_fit_service.py`):
  detail, Explore's fit window and the feed read it; misses/stale rows
  recompute and write through (the feed bounds its writes with
  `FEED_FIT_WRITE_BUDGET`). Staleness is still derived — `inputs_hash`
  mismatch or a bumped `FIT_VERSION` ⇒ recompute; there is no stored
  "stale" boolean. `SYSTEM_REFIT_SWEEP` (`fit_refit`, payload
  `{"scope": "stale"}`) backfills missing rows newest-first and refreshes
  rows older than seven days in batches under a row budget, off the
  request path.
- **Facets are self-excluding and grouped**: one GROUP BY per value
  dimension (a single pass cannot honor per-dimension self-exclusion)
  instead of one COUNT per value; counts stay live (no approximation).

## Locales and catalog labels

The UI locale is data, not a build setting: `users.locale` (NULL = the
instance default in `app_settings` `i18n.default_locale`, else `en`).
`app/services/locale_service.py` is the one resolver and preserves a
script subtag (`zh-Hans`); `/me/bootstrap` carries the result and the SPA
re-initialises i18next and `<html lang>` without a reload. The **API
accepts at most one subtag** (`language[-script|region]`, e.g. `zh-Hans`,
`pt-BR`); a three-part BCP-47 tag such as `zh-Hans-CN` is rejected, never
persisted. The SPA may collapse a longer browser tag to `zh-Hans` before
sending it, but that is a client convenience, not a server contract.
Without a stored client choice the SPA resolves the first supported
browser language (`navigator.languages`, then `navigator.language`)
through its BCP-47 chain (exact tag, then shorter subtags) and the H14
Simplified-Chinese mapping, then falls back to English; an explicit
choice stored under the app's locale key always wins. UI chrome lives in
`frontend/src/locales/`; catalog data is never JSON-translated. Server-composed email copy resolves the same
`users.locale` through `app/services/notification_email.py` (`en`, `es`,
`fr`, `zh-Hans`; unknown or untranslated tags fall back to English).

Catalog entity labels use **review-first overlays** (`label_overrides`):
`app/services/catalog/label_overlay_service.py` resolves an
approved row per `(entity_kind, entity_id, locale, field)`, then falls
back to the base label, then the stable key. Draft and rejected rows never
render. `app/services/catalog/localized_view.py` is the single read-model seam for
jobs (catalog, rankings, feed), family trees, skill lists and the CV
context — endpoints resolve the locale once and call it. AI drafts land as
`draft` through the audited `translate` gateway task
(`app/services/translation_service.py`, also the maintainer batch path for
locale files); only an admin approval reaches `approved`. University and
department names stay authoritative — an overlay translates the display
label only.

## AI flows are LangGraph graphs

Multi-step AI flows are checkpointed LangGraph
`StateGraph`s under `app/ai/graphs/`. Nodes make one gateway
call or do deterministic work; the checkpointer is app-lifespan-owned
(`app/ai/checkpointer.py`: AsyncPostgresSaver web / AsyncSqliteSaver
desktop) and `thread_id` is the run id, so an interrupted run resumes
from its last completed node via `ainvoke(None, config)`. Long runs
execute on the job queue (`autopilot_run` job type,
`user_autopilot` schedule slot); the scheduler only enqueues.

The **main chat turn is itself a checkpointed graph**
(`app/ai/graphs/chat_turn.py`): `retrieve` (code-owned detections +
registry tools, digest cache) → `agent_round ⇄ execute_tools` (the model
calls registry tools itself through the audited gateway funnel, bounded
rounds + per-turn tool budgets, digest results persist into the session
cache) → `synth` (the structured streaming reply) → `hitl` (proposal
cards + notification fanout, never auto-applied) → `finalize`
(persistence + terminal events). Events stream through a queue into the
SSE endpoint (contract unchanged); a provider that cannot call tools
degrades to prompt-stuffed digests (worst case = the pre-graph
behavior). Remaining chat-bound flows stay on bounded structured turns
when each turn is a single gateway call (rule: don't graph-ify
single-call tasks): the CV builder copilot and the interview practice
loop ride the standard chat turn with a `context.surface` branch;
their durable state lives in app tables (`cv_documents` working content /
`interview_sessions` plan + rubric), and resumability comes from the chat
transcript itself. Checkpoint retention: the desktop prunes its SQLite
`checkpoints.db` at boot (`CAREER_CHECKPOINT_TTL_DAYS`); the server prunes
Postgres on the daily `system_checkpoint_prune` schedule
(`checkpoint_prune` job).

Both paths surface a shared **turn trace** to the user: the stream emits
family `tool_call` events (snake_case `duration_ms` on the wire) while
the phase/node events run, and the same data persists into the assistant
message's `metadata_json` as `tools[]` (execution windows +
capped `args_summary`/`result_summary`) and `nodes[]` (per-phase
`start_ms`/`duration_ms`) — the schema is JSONB dialect-safe and needs
no migration. For the builder copilot the trace is honest-by-construction:
the one structured planning LLM call stays a node (no synthetic tools),
the real work (state read, operations, visual review) shows as tool
cards, and an error turn records the node windows it reached before
failing. The builder link closes the loop to the Studio: a chat-side
mutation (approved/reverted HITL card, finished write-scope tool) bumps a
`dataRevision` counter on the `cvBuilderLinkStore`, and the mounted CV
Builder debounces it into a preview/meta/synth refetch — the open page
tracks the resolved CV without a manual reload.

**Chat-proposed profile mutations are HITL proposals, never
auto-applied**: the chatbot emits typed ops that land in
`profile_proposals` (kind/action/payload reusing the REST schemas,
field-level `diff_json`, `base_updated_at` for conflict detection, full
entity snapshots for deletes) as pending cards resolved via idempotent
`approve`/`reject` endpoints — detached cards + events, deliberately not
`interrupt()` (interrupts pause a whole graph and cannot serve
multi-card turns). Applying dispatches to the same services the REST
forms use; cards are first-class rows (SET NULL chat lineage, 14-day
TTL swept daily by the `system_proposal_sweep` schedule slot,
`ProfileProposalService`). The chat surfaces render the cards
(library `chat-hitl` module) and the Profile sidebar entry badges the
pending count.

**Grounded profile editing** hardens that flow
structurally: a **server-side read-before-edit gate** (the model must
open an item's full content with the `read_profile_item` /
`read_profile_section` registry tools — digests truncate at 140 chars —
before proposing a change to it; ops on unread targets drop with a
visible `unread_target` reason; reads persist freshness-signed in the
session digest cache). Edit ops carry **anchored, granular
instructions** (`text_edits`: unique-anchor `replace`, additive
`append`/`prepend`, resolved sequentially against the RAW stored text;
`collection_edits` adding/removing children matched by stable id —
full-replacement of child collections inside an update payload is
retired, a second op on the same entity drops `duplicate_target`).
On edit-intent turns a **pre-stream self-healing pipeline**
(`retrieve → agent_round ⇄ tools → ops_draft [→ one repair] → synth →
hitl`) drafts, validates and repairs the ops against the grounding with
verbatim error feedback BEFORE the answer streams (validated ops ride
turn state, degrade providers fall back to the merged reply ops under a
relaxed gate); outcomes land in `profile_op_outcomes` telemetry. Cards
show **lossless diffs** (2000-char values, structured collection rows,
per-edit summary rows), an op-preview request (lazy snapshot endpoint
`{before, after, edits}` over the persisted KIND_SPECS-shaped
`base_snapshot`/`after_snapshot`) renders the real item card before and
after with the changed span highlighted, and an approved card can be
**reverted in one click** through the same services (terminal
`reverted` status; a moved-target guard 409s when the entity changed
after the apply). The edit-before-approve card UX followed.

**Every proposal kind renders like its edit surface**: the
cv_synth variant card resolves each context ref to a human label at
card creation (`resolved_refs` in `payload_json`; abbreviated
title `Add CV variants · <primary label> (+N) · <action>`, unreadable
refs degrade to "Unknown item", posting-aimed cards name the posting's
public ref — the narrator rides the same resolution, so no UUID ever
reaches chat prose). The preview endpoint admits `cv_synth`
before-only: stacked KIND_SPECS-shaped source snapshots fresh at
preview time (label-only rows once a source is gone; everything-deleted
answers 404 so the button hides) under the "What the variant drafts
from" modal header, with no revert row (variants retract via the Synth
Library). Education/certification/achievement previews render a
per-kind `ProfileSnapshotCard` (labelled rows, chips for scalar lists,
highlighted prose spans) instead of a generic dump; pre-101 rows keep
the legacy rendering.

**CV entry-improvement scope honesty** (CHAT v13): the chat
prompts carry a scope taxonomy for items-section entries because
description and bullet list render as INDEPENDENT layers (both print
when both exist — CV FACTS): a `cv_set_bullets` rewrite touches only
the override-layer bullets (the profile/snapshot description keeps
rendering), a synthesized variant tailors the FULL entry through the
per-CV pin (`synth_pins`, reversible via unpin), and a profile edit
affects every CV. The prompts instruct the model to inspect both
fields first, narrate the scope in one line before proposing, never
pitch a bullets-only rewrite as "making the entry concise" while a
description renders, and—before claiming any variant renders—to call
`variant_list` with the attached CV's id so rows carry their per-CV
applicability `verdict` (rows without `cv_id` are status-only; a
verdict-less list is an unfinished read). The prompt payload guard
trails live in `tests/test_prompt_scope_rules.py`.

**Profile-edit grounding persists in the session**: the
read-only digests (`my_experience` / `my_skills` /
`my_education` / `my_profile_digest`) are keyword-triggered only until
the first one runs — then they are cached on
`chat_sessions.context.profile_digests` (reserved key, server-written
only, stripped from `page_context` and the session API by
`context_without_cache`) and reused every turn whose data signature
(`(count, max(updated_at))` per source table, `chat_digest_cache`) still
matches. Any profile mutation anywhere bumps a table's count or
timestamp, so approving a proposal card auto-refreshes the affected
digest next turn — no TTLs, no write-path hooks. Cached digests ride
`tool_results` marked `_cached` (mock provider parity is free) and the
turn trace records a `profile_digests` tool row with status `cached`.

**One chat, CVs as references, builder on demand**: chat
sessions are never bound to a CV (the
`surface: "cv_builder"` context read path was removed — a session's
context is `interview` or nothing). CVs /
cover letters enter as per-message **attachments** (`MessageIn
.attachments`, ≤2, ownership-validated, snapshots on the user message
metadata) and resolve into a deterministic `cv_references` prompt block
(`to_ats_text` of the latest `cv_versions` payload, or a no-write
`render_state` for never-compiled CVs — reading never compiles).
Follow-ups without their own attachments inherit the conversation's most
recent ones (earlier reference). A build-intent message (deterministic
word gate) WITH an effective attachment delegates that single turn to
`builder_turn_events` — the builder copilot loop is reused verbatim, the
session context stays untouched; the copilot keeps auto-applying ops
(immutable `cv_versions` + `ai_apply` recovery are the undo), while
profile mutations stay HITL. Copilot turns must make the user
message durable BEFORE ops (op failures roll the transaction back) and
revive shared instances after rollbacks (rollbacks expire ORM identity —
the on-demand path made both edges visible).

PDF parsing and AI generation run as FastAPI background tasks; Redis ships
in the compose file for a later worker split (no Celery in v1).

## Error surfaces

Three layers, one rule: **only our own words reach the screen.**

- **Domain errors** (`app/core/errors.py`: `DomainError` and its typed
  subclasses) are the only exceptions whose message is user-facing. API
  handlers map them to a status (`400/403/404/409/503`) and pass the
  message through; anything else is a bug and surfaces as a generic error.
- **Untrusted text** (model output, connector/provider messages, fetched
  documents) crosses into a user-visible field only through
  `sanitize_error_detail` — credential-shaped material is scrubbed and the
  message is capped at 300 chars (500 for stored document errors). Raw
  `str(exc)` from an untrusted boundary never lands in an SSE event, a job
  row, a run ledger entry or an error card.
- **Fail-soft sites** keep the documented degradation (sidecar telemetry,
  optional PDF engine, plugin/tool isolation, shutdown/teardown) but record
  why: `logger.warning(..., exc_info=True)` for a real degradation,
  `debug` for an expected fallback. A bare `except Exception: pass` is
  reserved for process shutdown and best-effort teardown; everything else
  either logs or converts to a typed error.

Mechanical enforcement is partial by design — a `try/except` cannot be
linted for intent — so review treats a new silent broad catch as a defect,
and the sweep inventory lives in the wave record.

## AI configuration is data, not env

AI providers/models/task assignments live exclusively in the database
(Settings → My AI Configuration for personal/user scope; Settings → Instance
AI Configuration for the admin/system scope). There are deliberately no
`AI_*` env vars. Production starts unconfigured (AI endpoints answer `503`
until the caller's personal provider or an instance provider is configured). The built-in mock provider is strictly opt-in: with the
`CAREER_MOCK_AI=1` infra knob (dev/test only — `./scripts/run-dev.sh --mock-ai`,
`.env.test` sets it) a system mock provider is auto-provisioned so the app
works without keys; with the knob off, mock rows are invisible to task
resolution and dev AI stays unconfigured (503). The gateway refuses mock
results in production regardless.

## Modes & data

| Mode | DB | Shell | Packaging |
|---|---|---|---|
| Web / self-host | Postgres 16 (JSONB) | Browser | `docker/` compose stacks (single image serving API + SPA) |
| Desktop | SQLite (aiosqlite) | pywebview window + tray | PyInstaller → deb / AppImage / Windows exe |

Desktop data lives under the OS data dir; first launch creates a strong
per-instance key family (`auth_keys.json`, identity-auth §8), migrates and
(optionally) seeds. Closing the window keeps the
app in the tray — scheduled work continues in-process.

## Dev loop & deployment

- Dev: `docker compose -f docker/docker-compose.dev-db.yml up -d` then
  `./scripts/run-dev.sh` (honcho: backend :8100 + vite :3100).
- Deploy: `docker/docker-compose.standalone.yml` (app + Postgres + nginx,
  TLS-ready) or `prod.yml` behind your own LB — see [deployment.md](deployment.md).
- Verification gates: backend pytest + ruff; frontend build + vitest
  (`AGENTS.md` has the exact commands).
