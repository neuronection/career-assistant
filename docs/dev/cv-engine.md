# CV engine

CV Studio is the most mature surface in the app, and it has the most moving
parts. This page is the developer map: how a CV is composed, rendered,
resolved, generated and measured. The user-facing view is
[user/cv-studio.md](../user/cv-studio.md).

## Block kinds

`app/services/cv/cv_blocks.py` — `register_block_kind` binds a kind to a props
schema and renderer behaviour. Blocks carry an **area** mark (`main` /
`sidebar`; legacy `column` accepted) that sidebar layouts honor when grouping
columns. A `header` block may live in either column and the sidebar column
inherits its text color for contrast. Cover letters reuse the pipeline through
the `letter` kind.

Design tokens include per-area paddings (`main_padding_mm` /
`sidebar_padding_mm`), `header_style: "band"`, `grouped` skill categories,
`show_heading_icons` + per-block `icon`, `photo_shape: "arch"`,
`name_style: "accent_surname"`, `main_columns` / `sidebar_columns` newspaper
flow, and `font_stack: "embedded-sans" / "embedded-serif"` (vendored OFL WOFF2
subsets inlined by `app/services/cv/cv_fonts.py`; missing files fall back to the
system stack — capability-detected). The template bank rows arrive in the
reference-banks pack.

## Context and sources

`app/services/cv/cv_context_service.py` — `register_context_source` binds a
profile entity to a typed resolver. Selection resolves **deterministically**
into the renderer snapshot with per-item traceability; ineligible profile data
is never registered, so it cannot reach a CV. The experience table splits into
three sources: `experience` (paid work only), `projects`
(kind=project) and `volunteer` (kind=volunteer) — preserving the generate
machinery's `section kind == source_key` invariant.

## Variants

Synthesized variants live in the user-level `cv_synth_items` library
(`app/services/cv/cv_synth_service.py`), not in the profile. Each variant cites
typed source refs + source content hashes (staleness/orphan detection). A
pinned variant applies **first** at resolution; the CV-local override layer
merges next; the pin overlay then re-asserts the pinned row's own fields.
Precedence is always **pin > override > source, per field** (an unpinned
variant never renders), and every application is traced via `synth_applied`
in the version's `context_resolution` and the live resolution payloads. The
older `context.synth_mode` switch is gone.

- **One pin per item.** `swap_variant_payload` applies by **field presence**
  (description → text layer; `achievements` → bullets; both → full entry)
  regardless of the row's `scope` (now pure provenance). The library is
  multi-active; the per-CV pin is the single rendering truth. A pin is
  refused unless the variant's `source_refs` cover the target item, and
  archiving a row (single PATCH or bulk) strips its stars.
- Pins are written **surgically** via `PUT /cv/{id}/context/pin`
  (`{source_key, item_id, synth_id|null}`) — read-modify-write of the one slot,
  promoting a pinned draft to active in the same commit, so a stale client map
  cannot erase another slot's star.
- A pinned ref is **exclusive** in the highlights snapshot: when the star
  cannot apply, the item renders profile text and no other variant jumps in.
  A `synth_items` (Highlights) block lists **only explicitly selected**
  variants (`props.selected`); the automatic all-candidates listing is a
  Wave-2 decision, never an implicit default.

## One content projection

`app/services/cv/cv_projection.py` — `project(blocks, snapshot)` derives the
exact per-block content the renderer prints: hidden blocks, per-kind source
resolution, `kinds`, `exclude_proficiency`, `order`, `max_items`, every
`show_*` switch, date formats, summary `max_chars`, skills
`selected`/`order`/`display`/`show_levels`, language display, and the fixed
caps (`max_bullets` for item bullets, synth 8, achievements 10, item skills
8, item links 3). The renderer, page-estimator, Markdown, DOCX, ATS text and
lint all consume this one projection — item links print after skills,
`synth_items` source labels honour `show_source_chips`, grouped skills carry
their category headings, and a sidebar layout is read in the same
left/right column order — so the preview and every export print the same
content in the same order. The projection is derived at read time
and never stored. Renderer-only page-fit policy (`truncate`/`shrink`) is not
part of it: exports print the full projection and do not measure pages.

## Bullets and overrides

`working_content.overrides` carries typed per-item CV edits
(`CvOverridePatch`). Bullets are the canonical `[{"text"}]` `achievements`
list in that layer; `set_bullets` stores up to 12 and each `items` block
applies its own `max_bullets` (default 8, range 1–12). New writes are
strict (unrenderable fields and non-canonical bullets are refused); stored
rows are read tolerantly. A write to a field owned by a pinned version is
refused — edit the version or detach the pin first (`detach_pin`
materializes the pinned text into the override layer, then unpins).

## The builder service and ops

`app/services/cv/cv_builder_service.py` owns the builder document, resolution and
the `BuilderOp` vocabulary. Both the UI (`POST /cv/{id}/ops`) and the copilot
converge on `cv_builder_chat.apply_operation` — one audited code path. Bank
templates auto-customize to a private copy on first edit.

## Generation and the polish loop

`app/services/cv/cv_generate_service.py` runs the `cv_generate` background job,
which drives the `cv_draft` LangGraph (`app/ai/graphs/cv_draft.py`):
plan → enrich (fetch a few of your own linked pages) → synthesize → assemble.
After the assemble node, the **polish loop** runs the
`cv_build_review` vision task (`app/ai/agents/cv_build_reviewer.py`), which
critiques the rendered pages + lint + a deterministic coverage matrix
(`build_coverage_matrix`), and a bounded fix/applicant node applies its
`BuilderOp` suggestions through the same audited path. Design edits
materialize as new template versions; variants ground through the `cv_synth`
task. The polish trace lives on the final `ai_apply` version payload and the
job result — never in `working_content`.

Run linkage: `GET /cv/{id}/runs` assembles per-CV runs from job rows and their
run-linked `ai_generations` rows; the UI renders them with the family
`flow-trace` module.

## Pagination: estimated, then measured

`app/services/cv/cv_renderer.py` computes `estimated_pages` from per-column wrap
math and honors them per column (two-column layouts fill
`max(main, sidebar)` pages). **The printed PDF is the truth:**
`cv_pdf_service.measure_pages` prints the document once through a persistent
headless-Chromium browser, counts the PDF's own page tree via pypdfium2 (never
clamped) and rasterizes the exact printed pages for the vision critique. Lint
prefers that live print over the last export's stamp (`page_count_source` says
which), and PDF exports stamp it onto the compiled version
(`content.render.pages_actual`). Break-quality is CSS-only (`break-inside:
avoid` on semantic units, `break-after: avoid` on headings).

## Language and icon registries

- `app/services/cv/cv_languages.py` — ISO code → human name (with title-cased
  fallback), profile level → CEFR band, and the proficiency-exam vocabulary
  that lets the `languages` block claim the latest matching certification.
- `app/services/cv/cv_icons.py` — `SECTION_KIND_ICONS` glyph vocabulary.

## Exports

`app/services/cv/cv_export_service.py` branches on block kind via `_visible_blocks`
for Markdown/ATS/DOCX exports, keeping every format consistent with the
preview. PDF goes through the print engine.

## The parser view

`app/services/cv/cv_parse_view_service.py` answers "what does
our extractor see": `CvBuilderService.render_state` renders the current state
(**no version**), `html_to_pdf` prints it through the same engine as the
export, and pypdfium2 — the same library that counts pages — extracts each
printed page's text. The response is `pages[]` (index, verbatim text, line
count), `findings[]` (`id`, `level` `info|warn|fail`, `message`), `page_count`,
`text_layer` and `engine: "pdf"` — `GET /cv/{id}/parse-view` in
`app/api/v1/cv/cvs.py` (503 with the capability message when no engine; no AI
anywhere).

Findings are deterministic and bounded: `text_layer` (fail — image-only
pages), `header_contact` (email/phone from the snapshot basics absent from
the extracted text), `welded_lines` (lines over 200 characters),
`reading_order` (rendered heading order vs first-occurrence order in the
extracted text — the column suspicion), `page_overflow` (measured pages vs
`cv.max_pages`) and `empty_page`. A clean CV emits none; there is no score
and, deliberately, no vendor name anywhere — the UI copy says "our own
extractor", never "like Workday". Tests build fixture PDFs with real text
operators (`tests/test_cv_parse_view.py`) so pdfium's extraction is
exercised, and mock `html_to_pdf` at the service seam the way the export
tests do.

## Related

- [AI layer](ai-layer.md) — the gateway the CV flows use
- [Data model](data-model.md) — `cv_documents`, `cv_versions`, `cv_templates`, `cv_synth_items`
- [UI conventions](ui-conventions.md) — the CV workspace patterns
- [User: CV Studio](../user/cv-studio.md)

## Bullet review

`POST /api/v1/cv/{id}/ai/bullet_review` with `{bullets: string[]}` runs
`bullet_reviews` (`app/services/cv/cv_suggestion_service.py`): a
deterministic check set — empty, over-long, very short, missing number,
duty-phrase opening, passive voice, duplicate opening word — returned as
`bullet_checks: [{index, checks: [{id, level, message}]}]`. No model call,
no version, no write; the bullets editor renders the findings under each
line. `Generate` remains the separate AI action.
