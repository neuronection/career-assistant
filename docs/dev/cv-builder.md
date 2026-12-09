# CV builder

The builder is the interactive half of CV Studio: the document model, the
editing endpoints, the projection the preview and exports share, and the
invariants that keep a CV truthful across both dialects. The rendering and
generation engine is in [cv-engine.md](cv-engine.md); the user-facing editing
workspace is [user/cv-builder-editing.md](../user/cv-builder-editing.md) and
the precedence contract is
[user/cv-context-and-precedence.md](../user/cv-context-and-precedence.md).

Frontend paths are `frontend/src/features/cv/components/cv/*` and
`frontend/src/features/cv/pages/CvBuilder.tsx`; backend paths are
`backend/app/services/cv/*` and `backend/app/api/v1/cv/cvs.py`.

## Five layers, and where they live

A rendered CV is the product of five layers. Knowing which layer owns a value
is the whole game:

| Layer | Stored where | Written by |
|---|---|---|
| **1. Profile** | typed tables (`experience_items`, `education_items`, `user_skills`, …) | the profile workspaces and intake |
| **2. Context selection** | `cv_documents.context` (`mode`, `include`, `exclude`, `synth_pins`) | `PUT /cv/{id}/context`, `/context/item`, `/context/pin` |
| **3. Saved version (pin)** | `cv_synth_items` + `context.synth_pins["{source}:{id}"]` | `/context/pin`, `/context/pin/detach` |
| **4. CV-local override** | `cv_documents.working_content.overrides["{source}:{id}"]` | `PATCH /cv/{id}` (drawer saves), `set_override`/`set_bullets` ops |
| **5. Template, blocks, design** | `cv_documents.working_content.blocks`, template row, tokens | builder ops (`add_block`, `update_block_props`, `set_template`, `update_design`, …) |

Resolution and rendering apply them in this order: resolve the profile into a
snapshot → merge the CV-local override → re-assert a pinned version's fields.
So precedence is **saved version > this CV's edit > profile source**, per
field (`cv_builder_service.render_state`). The projection (layer 5 settings)
then decides what each block prints.

## BuilderOp vocabulary

Both the UI (`POST /cv/{id}/ops`) and the copilot converge on
`app.ai.agents.cv_builder_chat.apply_operation` — one audited code path. A
batch is at most 12 operations, applied in order; a failed op does not abort
the rest, but if every op in a batch fails the endpoint answers 422.

| Op | Writes | Purpose |
|---|---|---|
| `set_template` | template ref | switch the template (bank auto-customizes on first edit) |
| `apply_theme` | design tokens | apply a theme |
| `update_design` | design tokens | token-level styling |
| `set_context` | context keys | inclusion selection (pins preserved) |
| `set_doc_options` | page size, max pages, language | document options |
| `add_block` | `working_content.blocks` | add a section |
| `remove_block` | `working_content.blocks` | remove a section |
| `move_block` | `working_content.blocks` | section order |
| `set_block_area` | `working_content.blocks[].area` | main vs sidebar |
| `update_block_props` | `working_content.blocks[].props` | per-section config |
| `upsert_variant` | `cv_synth_items` + pin | generate a full-entry version and pin it |
| `set_override` | `working_content.overrides` | rewrite one field for this CV |
| `set_bullets` | `working_content.overrides[].achievements` | replace one item's bullets for this CV |

`read_state` and `visual_review` are non-mutating trace entries. **Detach is
not an op** — it is the explicit `PUT /context/pin/detach` endpoint (the
drawer calls it on the first save of a pinned item).

`set_override` refuses a field a pinned version owns. The drawer writes
overrides directly with a PATCH (see below) rather than through an op, but the
refusal rule is identical (`app/services/cv/cv_override_rules.py`).

## Source → editable fields

Only fields the renderer can actually print are editable. `itemFields.ts` and
the resolver agree:

| Source | Printed fields | Per-CV editable | Notes |
|---|---|---|---|
| basics | name, headline, email, phone, location, links, photo | profile-owned; per-CV basics are deferred (no drawer) | scalar (`SCALAR_KEYS`) |
| summary | summary | summary | scalar; a pinned `summary:summary` saved version owns it until `PUT /context/pin/detach` |
| experience | title, org, period, description, bullets, item skills, item links | title, org, start, end, description, bullets; item skills/links are profile-owned (display toggles only) | paid work only |
| projects | same | same | `kind=project` |
| volunteer | same | same | `kind=volunteer` |
| education | program/title, institution, period, description | program/title, institution, start, end, description | `level`/`grade` are not printed; no display badge |
| certifications | title, issuer, period | title, issuer, start/end | head-only — description never renders |
| achievements | title, issuer, date | title, issuer, date | `kind` filters the block, not printed |
| skills | label, level, category | selection + order; level display; category grouping | no per-item text |
| languages | label, level/CEFR | selection + order; label/level display | `code` is an internal lookup key |
| interests | label | selection + order | no per-item text |

The drawer's field set (`DRAWER_FIELDS`) covers experience, projects,
volunteer, education, certifications and achievements. Skills, languages and
interests are selection/order sources managed through the list editor.

## Endpoints

All are under `/api/v1/cv` and ownership-checked (`get_owned`).

| Endpoint | Payload | Behaviour |
|---|---|---|
| `PUT /{cv_id}/context` | `CvContextUpdate` (`mode`, `include`, `exclude`) | replaces the selection keys; **stored `synth_pins` always survive**. A Context group toggle sends one of these, not N item writes |
| `PUT /{cv_id}/context/item` | `CvContextItemToggleIn` (`source_key`, `item_id`, `included`) | one surgical per-mode toggle; never a whole-selection write |
| `PUT /{cv_id}/context/pin` | `CvSynthPinIn` (`source_key`, `item_id`, `synth_id` or null) | one item's single pin slot; promotes a pinned draft to active |
| `PUT /{cv_id}/context/pin/detach` | `CvPinRefIn` (`source_key`, `item_id`) | materializes the pinned `description`+`achievements` into the override, then unpins |
| `PATCH /{cv_id}` | `CvDocumentUpdate` (incl. `expected_updated_at`) | autosave; optional compare-and-swap |
| `POST /{cv_id}/ops` | `CvOpsRequest` | the BuilderOp batch |
| `POST /{cv_id}/versions/{version}/restore` | — | copy-forward a version's full state |

**CAS and the 409 shape.** `PATCH /cv/{id}` with `expected_updated_at` is a
conditional `UPDATE … WHERE updated_at = :expected` with a rowcount check. A
stale token answers **409** with:

```json
{
  "detail": {
    "message": "The CV changed since you loaded it — reload before saving.",
    "current": { "…": "CvDocumentOut" }
  }
}
```

`CvService.update` sends the raw `updated_at` string from the document. The
client must echo that exact string, never a JavaScript `Date` round-trip
(microseconds truncate). The builder shows the conflict banner with the
server state; local edits stay until the user reloads or keeps editing.

`PATCH` also merges `context`: a supplied selection replaces `mode`/`include`/
`exclude` but keeps stored `synth_pins` (no endpoint whole-replaces pins).

## Projection and caps

`app/services/cv/cv_projection.py` derives the exact per-block content the
renderer, page estimator, Markdown, DOCX and ATS text all consume. It is
derived at read time and never stored. Caps:

- `max_bullets` — 1–12, default 8; the drawer lists and caps at the opening
  block's own cap, and each `items` block prints its own cap.
- **Group toggles are one write.** Include-all / exclude-all on a Context group
  computes the per-mode selection client-side and sends one `PUT /context`; only
  single-item toggles use `/context/item`. Replace-context preserves pins.
- `SkillsProps.selected` / `SkillsProps.order` — max 200 ids each.
- `ItemsBlockProps.order` — max 200 ids; "these first, then the remainder",
  tolerating ids of deleted items.
- `ItemsBlockProps.max_items` — 1–30 (default 10).
- `SkillsProps.max_items` — 1–40; **40 is the per-section ceiling** (split into
  two sections).
- Summary `max_chars` 200–1200; synth 8; achievements 10; item skills 8; item
  links 3.

`_ordered` applies a partial id order to both items and skills; the remainder
keeps snapshot order.

## Precedence and invariants

- **pin > override > profile source, per field.** The pin overlay runs after
  the override and re-asserts the pinned row's own fields.
- **A pinned version owns the fields it carries.** A write to an owned field is
  refused; edit the saved version or detach first. Detach is write-then-unpin:
  if the unpin fails the materialized override is stored (still hidden behind
  the pin), so a retry loses nothing and the saved version is unchanged.
- **Exclusions always win.** In `all` an item prints unless excluded; in
  `none` only included items print; in `custom` an item must be included and
  not excluded. Per-item writes never rewrite the whole selection, so pins and
  the other dimension survive.
- **One pin per item.** `synth_pins` is keyed `"{source}:{id}"`; pin writes are
  a read-modify-write of one slot.
- **Reads never write.** Variant `last_used_at` is stamped on compile/export,
  not on preview/status.
- **JSONB mutations call `flag_modified`** before commit.
- **Restore brings back the whole document**, not just the rendered blocks.

## Restore and migrations

A compiled `cv_versions.content` payload now carries the full `working_content`
and `context` it was compiled from, alongside `blocks`, `design`, `pages`,
`snapshot` and `snapshot_index`; restore writes those keys back so text, order,
context and pins round-trip. Two migrations make existing data match:

- **`0023_fold_cv_version_restore_payload`** folds pre-change version rows into
  the restorable shape (idempotent via `cv_restore_fold`).
- **`0024_sanitize_cv_documents`** is a one-way cleanup of legacy
  `cv_documents`/`cv_versions` state — it strips override keys the renderer
  never prints and context above the model caps (which would otherwise make
  autosave/response validation fail). The removed keys were never renderable
  and cannot be reconstructed, so there is no downgrade.

Restore skips items that no longer exist in the profile; it never resurrects a
deleted profile row.

## Auth and CSRF recovery

The CV surfaces are cookie-authenticated, so a non-GET request must echo
`career_csrf` in `X-CSRF-Token`. `frontend/src/api/client.ts` handles a stale
CSRF cookie once: on a `403` whose detail is exactly
`"CSRF token missing or invalid"`, it deduplicates concurrent failures,
exchanges the desktop shell secret (`POST /auth/desktop/exchange`) or rotates
the refresh cookie, then replays the original request once. If recovery fails,
`clearAppAuthStorage()` clears only this app's auth artifacts — readable
`career_*`/`nx_*` cookies, `nx_shell`, and the `career_auth`/`nx_auth` local
keys — **never** `localStorage.clear()`, preferences or the active
`ca-profile-id`. See [security.md](security.md).

## Test map

- Backend: `tests/test_cv_builder.py`, `test_cv_context.py`,
  `test_cv_projection.py`, `test_cv_override*.py`, `test_cv_synth.py`,
  `test_cv_versions*.py`, `test_cv_restore_fold.py`, `test_migrations.py`.
- Frontend: `itemListEditor.test.tsx`, `skillsManager.test.tsx`,
  `itemDrawer.test.tsx`, `cvBuilderEditing.test.tsx`,
  `contextPanelActions.test.tsx`, `cvBuilder.test.tsx` (undo/autosave/CAS),
  `i18n-audit.test.ts`, `reverse-lint.test.ts`.
- E2E: `e2e/test_cv_edit.py` (edit/reorder/uncheck/reload, preview + MD/DOCX/
  ATS parity, zero AI rows via `/admin/audit/ai/generations`, stale-token
  conflict, retry, no blocking dialog) plus `test_cv.py` and
  `test_cv_pdf_export.py`.

## Related

- [CV engine](cv-engine.md) — block kinds, rendering, generation, measurement
- [Data model](data-model.md) — `cv_documents`, `cv_versions`, `cv_synth_items`
- [UI conventions](ui-conventions.md) — the CV workspace surface
- [Security model](security.md) — auth and CSRF recovery
- [User: editing a CV](../user/cv-builder-editing.md)
