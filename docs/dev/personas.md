# Personas

Personas are scoped, versioned behavior presets layered over the existing chat
prompt. Career implements `user` and `system` scopes only: personal rows live
under `/settings/personas`, instance rows under `/settings/personas-admin`
(admin-only), and both are declared as the single `tools.personas` domain in
`contracts/settings-map.json`. The admin API is mapped to `tools.personas` in
`contracts/admin-routes.source.json` and the generated
`contracts/admin-routes.json`.

## Frontend contract

- Lists (`pages/settings/Personas.tsx`, `PersonasAdmin.tsx`) render the shared
  `PersonaCardGrid` (`@neuronection/assistant-ui/persona-list`) with search,
  scope/status/tag Combobox filters, pagination footer and per-card lifecycle
  actions; there is no persona `AdminResourceTable` list. Cards open the
  full-page `/settings/personas/:id` or `/settings/personas-admin/:id` routes;
  `#history` deep-links open and scroll to version history.
- The editor (`components/settings/personas/PersonaEditor.tsx`) composes
  `PersonaAvatarPicker`, `PersonaTagEditor`, `PersonaIconPicker`,
  `PersonaAccentPicker`, `PersonaLocalesEditor`, `PersonaResponseLanguageField`,
  `PersonaVersionHistory`/`TextDiffView`, `PersonaPublishDialog` and
  `AdminResourceEditor`, with skeleton loading, inline validation, error/retry,
  dirty guards, discard-draft and a read-only view for non-owned rows. The
  page is one focused identity block: avatar upload tile with initials/icon/
  accent fallback, large name, immutable read-only `Key · ID` subtitle, one-line
  description with a live character counter plus Source/Custom/Reset-to-source
  indicator, and the tag editor. A context row shows read-only model/runtime
  copy ("uses your configured chat model / task assignment") and links to AI
  settings; personas never choose an LLM. The instructions section has a
  **Compare revision** toggle (unsaved draft vs current published version via
  `TextDiffView`) and a clear Unsaved changes badge; advanced groups
  (`Tools`, `Tool rules`, `Skills`, `Generation`, `Languages & locales`) are
  compact expandable rows with current-value summaries, `+N` overflow,
  `aria-expanded` keyboard toggles, stable section DOM ids (`id="<section>"`
  plus `<section>-anchor`), scroll-to-target on mount/hashchange, and
  `#section` hash sync on toggle (preserving path/search). Skills defaults to
  expanded only when it has enabled entries or is hash-targeted. **Preview
  JSON** shows a collapsed Show/Hide + Copy schema version 1 `persona-pack`
  document (`{schema_version, kind: "persona-pack", persona, version}`) derived
  from the current draft/detail state: server-owned placeholders for unsaved
  drafts (deterministic draft key, null `scope_ref`/`forked_from`/`created_by`,
  current user ref for user scope), the server-assigned `restricted` template
  engine, the allowlist `variables_schema` projection, contract generation
  defaults for omitted bounds, sorted tool/skill/locale arrays and a canonical
  SHA-256 `content_hash`; locale `source_hash` values are canonical too. The
  copied/shown JSON is validated against the vendored
  `contracts/personas/persona.schema.json` in tests; copy success is
  announced. Save requests still use the separate `PersonaCreate`/`PersonaUpdate`
  request payload. The sticky footer uses `Save & Create` on create and `Save` on
  edit, keeps admin `Publish`, disables save while invalid/submitting/conflict
  with an explanation, and keeps reset/leave/discard/archive confirmations.
  Tool rules model the full `{tool_key, mode}` `inherit|allow|deny` enum
  (`PersonaToolMatrix`) and round-trip unchanged; publish/version diffs render
  every section (instructions, identity/media, locales, tools, skills) with
  empty states; admin publish refreshes the draft revision and hash on a stale
  retry, and the first admin save sends `expected_revision: 0`; locale review
  refreshes detail metadata without dropping unsaved edits; personal version
  compare uses the user diff route; restore/archive use destructive
  confirmations (archive with typed name); non-six BCP-47 locale tags are
  preserved and can be added as custom tags; manual skill activation is disabled
  with an explanation; draft-backed admin rows hide duplicate; compact buttons
  keep 44 px touch targets at `max-sm` and chevrons use reduced motion.
- Avatar/tag uploads use `uploadPersonaMedia` (`POST /personas/media?kind=…`
  multipart FormData with an `onUploadProgress` callback in
  `api/personas.ts`; 5 MiB pre-check). The picker maps the returned
  `{asset_id,url,thumb_url}` to draft asset references and pre-fills the
  thumbnail; the library handles crop/zoom, drag/drop, paste, progress and
  removal. Only unavailable-transport failures — network/offline status 0,
  endpoint 404, or the `media_upload_disabled` 503 rollback kill-switch — fall
  back to the client `data_url` encode path; validation (413/422/403),
  rate-limit (429) and server (5xx) errors are surfaced and do not silently
  produce a `data_url` bypass. Existing `data_url` rows and import/export keep
  working.
- `personaAdapter.ts` is the single API↔library boundary: it uses the shared
  library contract helpers to carry `avatar.data_url` and
  `avatar.{asset_id,url}` / `tags[].image_url` / `tags[].{asset_id,url}` through
  list/detail/create/update/admin draft/publish/duplicate/restore and preview
  JSON, mapping to library fields (`avatarUrl`, `avatarAssetId`,
  `avatarThumbUrl`, tag `imageUrl`/`assetId`/`url`/`thumbUrl`). Detail responses
  keep full media URLs while lists/bootstrap return `/thumb` paths; cards and
  picker rows render asset/thumb URLs lazily with deterministic icon/initial
  fallback. Remote/unsafe URLs are dropped instead of rendered or persisted;
  `avatar: null` / `tags: []` clear explicitly; the
  `personaAdapter.test.ts` fixture pins both the real data-URL payload and the
  asset-reference shapes.
- The chat picker uses the library `PersonaSwitcher`/`PersonaPickerScreen`
  with tag filters, avatar/tag chips and `onSetDefault`/`onManage`/`onRetry`
  (library 0.99.1 removes the New persona footer and per-row duplicate/copy
  icon; `onCreate`/`onDuplicate` stay compatibility no-ops, and create/duplicate
  live on the Manage personas cards/editor); pending state is the trigger
  identity + Pending badge (no pending message strip), while blocked/error
  notices use the shared `PersonaSwitchStrip` alert (`role=alert`) with dismiss.
- `Layout` + `SettingsShell` implement the focused single-menu settings chrome:
  `/settings/**` renders the library `SettingsShell` with one
  `<nav>`, no primary `SidebarNav`/mobile drawer, product/account header
  context and a history-aware Back to app (last non-settings route, fallback
  `/`); focus moves into settings on enter and returns to the app main region
  on Back; legacy redirects (`/settings/scheduler`) stay inside the shell.

## AI-assisted persona localization (ADR-0087 / plan 250)

`persona_localize` is a dedicated text/structured-output AI task (default
unassigned). Generation requires both the DB `AppSetting`
`ai.personas_localize_enabled` (default false) and an explicit task assignment
that resolves to an active model (capability-slot fallback does not count);
bootstrap exposes `localize_available` and `localize_disabled_reason`
(`disabled` | `unassigned` | null) for the editor. The task description is
`Draft localized persona metadata (name, description, language notes)`,
prompt version `v1`, and a deterministic mock fixture covers tests/evals.

- `POST /api/v1/personas/localize` (user scope) and
  `POST /api/v1/admin/personas/localize` (admin gate + `persona_admin`
  step-up, same `/api/v1/ai/...` aliases) accept strictly
  `{source_locale, source: {name, description, language_notes},
  target_locales: string[] (1–5, distinct, not source), phi_attestation?,
  persona_id?}` and return exactly the requested locales as
  `{locale, name, description, language_notes, source: "machine",
  warnings?: ["whitespace_normalized"]}`. `persona_id` is visibility-checked
  (404). No persona, locale or version rows are ever written.
- The source fields are serialized as JSON data inside a code-owned system
  prompt (never interpolated as instructions). The gateway call uses
  `redact_audit_text=True` so `ai_generations` stores metadata/tokens/cost but
  no prompt/output/error text; malformed/extra/unsafe output gets at most one
  repair retry and otherwise `422 localize_invalid_output`. Validation enforces
  exact locale membership, no extra fields, name 1–40, description ≤120,
  language_notes ≤500, no HTML/`<`/`>`/control characters, and collapses
  whitespace (with the safe warning code). `source` is always set server-side.
- Typed failures: `409 localize_disabled`, `409 localize_unassigned`,
  `409 localize_in_progress` (in-flight dedupe per user + canonical request),
  `429 localize_rate_limited` (shared persona write bucket plus gateway AI
  bucket), `429 localize_budget_exceeded`, `502 localize_provider_error`
  (outage/timeout), `422 localize_invalid_output`, `422 invalid_locale` /
  `localize_invalid_request` / `localize_invalid_source`. Error bodies carry no
  source/generated text or provider payloads.
- Product audit action `persona.localize` (allowlisted) records task, scope,
  source/target locale codes, target count, optional persona id, model,
  aggregate tokens/cost across retries, outcome, error code and a generated
  request id linked through `ai_generations.run_id`; no raw text is logged,
  audited or metered. Metrics/administrative views continue to use the gateway
  audit ledger per task.
- Locale API inputs accept `source: "machine"` only (explicit `"authored"` is
  422); omitted source defaults to authored and unchanged rows preserve
  `source`/`source_hash`/review, while changed content or source clears
  `reviewed_by`/`reviewed_at` and recomputes `source_hash`. Existing authored
  rows stay authored. Owner/editor review on admin system personas uses the
  existing step-up review endpoints.

Frontend: the locale section's generate button opens an app-owned accessible
target-locale dialog (up to 5, source excluded, active locale preselected,
existing non-empty rows require explicit overwrite acknowledgement, provider
consent notice). Calls are one per selected target sequentially so progress
and typed per-locale errors/retry render inline/localized; generated rows are
draft-only `source: "machine"` values with an “AI-generated — review” badge,
never auto-saved or auto-published, and the source row is never overwritten.
The editor marks the draft dirty for the explicit Save; generated rows carry
`source: "machine"` in the save payload while authored rows omit source.
Both publish dialogs (editor and admin list) warn about unreviewed machine
locales and require an explicit acknowledgement checkbox before Publish is
enabled; publishing itself is not hard-blocked server-side.

## Surface split

| Surface | Route | Rows | Actions |
|---|---|---|---|
| Personal | `/settings/personas` | visible user, system and built-in rows | create, edit/delete own, duplicate copyable, make default, diff own/visible published versions |
| Admin | `/settings/personas-admin` | system rows only | create, edit draft, publish, discard draft, archive/delete, duplicate, default, lock, locale review, version diff/restore |

The personal list is read-only for system rows; duplicating one creates a user
copy (`POST /personas/{id}/duplicate`) and names any tools the caller no
longer has. The admin editor sends one `PATCH /admin/personas/{id}` with the
nested `tool_rules`, `skill_defaults` and `locales` plus `expected_revision`
(0 on the first draft save), so the server keeps the version/audit transaction
intact. `POST /admin/personas/{id}/duplicate` is the scoped one-transaction copy
(step-up, same-transaction audit, fork link) and copies identity/media, version
content, tool rules, skills, locales and generation config; while a draft exists
the admin list/editor hide duplicate and the endpoint refuses with 409
`draft_pending` (publish or discard first).

The canonical API paths are resource-first: user rows at
`/api/v1/personas` (+ `/bootstrap`, `/default`, `/{id}/versions/{version}/diff`),
admin rows at `/api/v1/admin/personas` (+ `/default`, `/default/lock`). The old
`/api/v1/ai/personas`, `/api/v1/ai/admin/personas` and the noun
`/api/v1/persona-defaults` paths stay mounted as deprecated aliases until the
registered `2027-06-30` window closes; they return the same handler and
dependencies plus `Deprecation`/`Sunset` headers. Non-admin users can diff
their own persona or visible published system versions through the user diff
route (`GET /personas/{id}/versions/{version}/diff`, used by the personal
version-history compare); admin routes stay admin-only. Every admin mutation
requires a fresh `persona_admin` step-up proof.

## Draft, published version and publish

Each system persona can have one `ai_persona_drafts` row (unique `persona_id`,
FK cascade; career has no tenant/RLS, the persona row's system scope and the
service ownership checks are the tenancy boundary). The draft stages identity
and media (`name`, `name_normalized`, `description`, `icon`, `accent`,
`avatar`, `tags`), a monotonic `revision` CAS counter, `updated_by`, and a
pointer to the staged immutable `ai_persona_versions` row with draft locale
children.

- Admin `PATCH /admin/personas/{id}` and the admin child PUT routes stage
  everything in the draft: the live `ai_personas` identity/media row and its
  published version/locale rows stay byte-identical until publish. Consecutive
  saves merge against the newest working version and keep one staged draft
  version (same version number, new immutable row/children); every save bumps
  `revision`.
- Admin detail/list/preview read the draft view (`has_draft`, `draft_revision`,
  draft identity/media/content/locales). User pickers, personal list, bootstrap
  and detail read only published identity/media/content and hide unpublished
  versions.
- `PATCH` supports optimistic concurrency through `expected_revision` (body) or
  `If-Match`; mismatch returns 409 `draft_conflict`. `publish` checks an
  optional `expected_revision` and the `confirm_diff_hash` from the diff
  endpoint, returning 409 `diff_changed` on any stale pending state.
- The diff and hash cover prompt/tool/skill content, locale variants (including
  source/source_hash/reviewed state) and identity/media (`identity_diff`,
  `locale_diff`). An identity-only edit therefore produces a real diff and a
  successful publish, never a `diff_changed` no-op. Publishing an
  already-current persona with the current diff hash returns 200.
- Publish is one compare-and-swap transaction: the persona row (and draft) are
  locked, target/diff are recomputed under the lock, draft identity/media are
  promoted onto `ai_personas`, the target version is marked published
  (`published_at`, draft locales become `published`), `current_version_id` and
  `status` move together, the draft is deleted, and the `persona.publish` audit
  row lands in the same transaction. Any failure rolls every piece back.
- `DELETE /admin/personas/{id}/draft` discards the draft, removes its staged
  unpublished version and returns the editor to the published version.
- Restore (`POST /admin/personas/{id}/versions/{version}/restore`) creates a new
  published version (new `current_version_id`) with the **version-only** rule:
  identity/media stay at their current published values; the restored content,
  tool/skill rows and locale provenance/review fields come from the source
  version. Restore also clears any pending draft and writes audit in the same
  transaction.
- Locale edits create new version children; published locale rows are never
  mutated in place. Draft child rows are `draft` until publish, then
  `published`. `source` (authored/machine), server-computed `source_hash`, and
  `reviewed_by`/`reviewed_at` survive publish and restore. Clients may send
  `source: "machine"` (explicit `"authored"` is rejected; omitting it keeps an
  unchanged row's source and defaults new rows to authored) but cannot supply
  `reviewed_by`/`reviewed_at`; review changes only
  through the admin-only audited `POST/DELETE
  /admin/personas/{id}/locales/{locale}/review` endpoints (step-up, same
  transaction audit, draft staging). Unchanged locale rows preserve review;
  changed content or source clears it. Review staging bumps the draft revision;
  the editor refetches admin detail metadata after review while keeping the
  local draft fields, so the next save sends the fresh `expected_revision`.

## Defaults

Default resolution is shared by the turn service, bootstrap, get-default and
list mapping: a locked system `ai_persona_defaults` row wins, then the user's
default row, then the system default row, then the configured local/instance
key (`CAREER_DEFAULT_PERSONA_KEY`), then the `career-general` built-in seed,
then the oldest published system persona. Archived/deleted defaults are skipped
and the chain continues. Lists map the effective default to `is_default` and
`default_locked` (admin and user) instead of hardcoding False.

Archiving a locked system default is refused with 409 `default_locked`;
otherwise archiving or deleting a persona clears any defaults referencing it in
the same transaction. Setting an archived persona as default is refused.
User-scope names must be unique across the caller's own rows and published
system rows (the editor's visible set); system-scope names are unique among
system rows. Whitespace-only names return typed 422 `name_invalid`; keys are
deterministic contract slugs (≤64, min 2) with deterministic collision suffixes.

## Avatar and tag media validation

Personas may carry an optional `avatar` (`{data_url}` or `{asset_id, url?}`) and
up to eight authored `tags` (`{label, icon?, image_url?, asset_id?, url?}`),
stored on the identity row (migrations `0030`/`0032`; draft copies live on
`ai_persona_drafts`) and returned by list/bootstrap/detail. Media is
server-mediated and fails closed:

- Only `data:image/(png|jpeg|webp);base64,...` or a same-origin uploaded asset
  reference is accepted; remote URLs, arbitrary schemes/query/traversal, SVG
  and other types are 422 (`invalid_avatar` / `invalid_tags`). `url` requires
  `asset_id` and must match `/api/v1/personas/media/<sha256>` or its `/thumb`
  variant; the server canonicalizes the reference from `asset_id`.
- The base64 payload length is checked **before decoding** against the decoded
  cap; decoded caps are 96 KiB avatar, 32 KiB per tag logo, and 350 KiB
  aggregate avatar + tag media per persona request (referenced asset canonical
  sizes count toward the aggregate too).
- Pillow decodes the header and payload (dimension cap 4096×4096 and pixel cap
  16.7M, decompression-bomb warnings fail closed); magic bytes and Pillow
  format must match the declared MIME. Animated images (GIF rejected by type;
  animated WebP/APNG by frame count) and corrupt/truncated data fail with 422.
- EXIF orientation is applied, EXIF/GPS and metadata are stripped, the image is
  re-encoded canonically in its declared PNG/JPEG/WebP format (long edge
  downscaled to 512 avatar / 128 tag), and an output still over the decoded
  cap is rejected.
- Labels are trimmed to 1–32 chars and unique case-insensitively after NFKC
  normalization; optional icons are ≤16 chars and empty optional values are
  dropped. Error messages never echo tag/label content.

### Uploaded asset references

`POST /api/v1/personas/media?kind=avatar|tag` accepts multipart/form-data with
one `file` field (documented in OpenAPI), requires the current session, and is
rate-limited with the persona write bucket. The raw multipart body is capped at
5 MiB before decoding (413 `payload_too_large`, stream-counted for
chunked/headerless bodies); the same image validation/re-encode pipeline
applies (magic/MIME match, dimension/pixel caps, animation/SVG/GIF/decompression
bomb rejection, EXIF/GPS strip + orientation, canonical output avatar
≤512×512 and ≤96 KiB, tag ≤128×128 and ≤32 KiB). The server stores canonical
bytes plus a bounded thumbnail (avatar ≤128×128, tag ≤64×64) in the configured
family object store (`app.storage`: local filesystem on desktop/self-host, S3
or Azure Blob on cloud deployments) under opaque tenant/user-scoped
content-addressed keys (`tenants/<owner_user_id>/persona-media/<sha256>` and
`…/<sha256>-thumb`; no user filenames or public bucket URLs). Metadata rows in
`ai_persona_media_assets`, keyed per uploader by the lowercase SHA-256 content
address and kind, keep only the content type/dimensions/sizes and object keys
(no inline blobs). The response is `PersonaMediaAssetRead`
`{asset_id, kind, url, thumb_url, width, height, bytes, content_type, sha256}`.
Object I/O runs through `anyio.to_thread` with the `current_store()` seam; a
metadata row is inserted only after both puts succeed and partial put/flush
failures delete any already-written object. The same content id re-uploads
idempotently. Persona create/update/admin/draft writes accept
`{asset_id, url?}` references after verifying the asset exists for the caller
(owned, referenced by a visible published system persona, or — for admins — by
an admin-visible staged system/own draft), matches the media kind (avatar vs
tag), and the URL is canonical; unknown/mismatched references are typed 422s.
All admins share system-draft asset visibility (two-admin draft open/save),
while non-admin callers never see draft-only assets. Draft staging, publish
promotion, restore and duplicate all preserve references; duplicate copies
share the content-addressed asset row and objects.

`GET /api/v1/personas/media/{asset_id}` and `/thumb` (canonical and the
`/api/v1/ai/personas/media/...` alias) are profile-binding-exempt **GET/HEAD
only** because browser `<img>` tags cannot send `X-Profile-Id`: the route still
requires the current authenticated session, resolves owned assets or assets
referenced by a persona/draft visible to that user (cross-user/cross-tenant and
unknown/malformed ids or missing objects are 404), maps provider storage errors
to clean 503s without leaking provider detail, and returns the stored canonical
content type with `Cache-Control: private, max-age=31536000, immutable`, a
content-address `ETag` and `X-Content-Type-Options: nosniff`. All other API
paths (including persona writes and the media upload POST) keep the
`X-Profile-Id` binding.
Reference shapes carry `asset_id` + canonical `url` with no base64 payload:
detail/editor responses use the full media path, while list/bootstrap responses
use the `/thumb` path. Existing `data_url` rows remain validated and served
unchanged, and list/bootstrap apply the 512 KiB aggregate data-URL budget plus
`limit`/`offset` paging.

Replacing media, deleting a persona, archiving a system persona, discarding a
draft or publishing over an old identity reclaims metadata rows whose content
id no live persona or draft references; assets still shared by another persona
(for example a duplicate) are kept. Object bytes (canonical + thumb) are deleted
only **after the metadata transaction commits** through a session `after_commit`
hook (rollback/audit failure discards pending cleanup, so bytes and old
references stay intact); the orphan sweep shares the same post-commit rule.
Account deletion cascades metadata through the uploader foreign key and the
auth-store erasure hook removes owned objects; `purge_owner_assets` is a
test/admin helper (not wired to a public route) that deletes owned rows and
defers object erasure until commit. The user export archive reads media bytes
from object storage and includes `persona_media.json` + `persona_media/` files;
desktop
SQLite backup/restore carries the local object-store root under `uploads/`
(cloud deployments rely on the configured object provider for blob durability). The operator kill-switch is the instance setting
`ai.personas_media_upload_enabled` (default true; `CAREER_PERSONAS_MEDIA_UPLOAD_ENABLED`
is the default fallback while the setting row is absent). When disabled, uploads
return 503 `media_upload_disabled` and new client asset references are rejected
the same way, while existing asset references stay readable and `data_url`
writes continue to work.

PATCH semantics are explicit: omitted fields preserve, `avatar: null` clears
the avatar, and `tags: null` or `tags: []` clears tags. Persona mutation bodies
are capped at 2 MiB before JSON parsing (413 `payload_too_large`); the
middleware counts the actual request stream (including chunked/headerless
requests without `Content-Length`) and replays valid bodies, while both routers
keep the header fast-path check. The upload route's raw body cap is 5 MiB.
Persona writes have a per-user rate bucket
(`CAREER_RATELIMIT_PERSONA_WRITES`, default 60/min, 429 `rate_limited`).

## Contract limits and migration policy

API validators, OpenAPI and DB columns/CHECKs share the persona contract limits:
name ≤40, description ≤120, language notes ≤500, locale code ≤35 with
`^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$`, locale name/description/notes
≤40/120/500, prompt ≤8192 bytes (restricted renderer cap), generation
`max_tokens` ≤65536 and `stop` ≤4 items of 1–64 chars, icons and accents from
the closed contract vocabularies, tool rule modes `inherit|allow|deny`.

Migration `0032_persona_media_assets` adds the per-uploader content-addressed
persona media metadata table (content type/dimensions/size, opaque canonical +
thumbnail object keys, unique `(owner_user_id, asset_id, kind)` with uploader
cascade) used by uploaded avatar/tag references; the bytes themselves live in
the configured family object store (local/S3/Azure Blob). Migration `0031_persona_draft_limits` adds the draft
table, aligns the column/check limits and normalizes legacy data in a documented
one-way policy:
overlong names/descriptions/notes/prompt/locale fields are truncated to the
contract limit (name collisions get deterministic numeric suffixes and keys
are re-slugged when needed), legacy seed icons/accents are mapped
(`mic`→`message-circle`, `file-text`→`book-open`, `teal`→`ai`, `amber`→`warning`)
with unknown values falling back to `sparkles`/`neutral`, and personas with an
unpublished working version get a backfilled draft row. Downgrade drops the
draft table and restores the old widths after deterministically truncating
locale codes to the old 20-character constraint; the normalization itself is
not reconstructed (backup/restore is the rollback path).

## Skills, tool rules and authoring

Tool rule modes round-trip the contract enum `inherit|allow|deny` (no `ask`
mode) in both API and editor. Skill activation accepts `always`, `available`,
`manual` and `off`; `manual` is stored and resolves as off with
`reason=activation_unsupported` until a skill command exists, and the editor
disables the option with a localized explanation instead of offering it as
functional. Pinned `skill_version_id`/`skill_key` defaults
must reference a visible published pack — system scope only system packs, user
scope system + own published packs; cross-user/unpublished pins are 422
`skill_unavailable`. Duplicate copies all skill defaults including manual.

The editor remains the single editor for both scopes (`PersonaEditor.tsx`).
`TemplatePromptField` mirrors the restricted `{{variable}}` allowlist and 8 KB
cap; the server re-runs the authoring guard and rejects engine escalation
(`jinja_sandboxed` is 422 `engine_not_assignable`). Tool groups stay
library `fieldset`/`legend`s, errors use `role=alert`, and persona
names/descriptions are data, never `t()`. Legacy persona route aliases remain
mounted through 2027-06-30; tests use canonical paths with explicit alias
coverage.

## Security and data-minimization conclusion

Career has **no health PHI detector or attestation workflow** and makes no PHI
scan claim. Persona handling applies the career-wide data-minimization posture:
only bounded typed metadata and normalized media are stored; audit resource
references carry ids/keys/hashes/reasons only (never raw prompt, description,
tag, locale, provider payload or media); validation errors do not echo raw
payload content; media is re-encoded with metadata stripped; all admin
mutations are step-up gated and audited in the same transaction as the write.
Tests cover audit/error redaction and injected audit-failure rollback.

## Tests

- `backend/tests/test_persona_fixes.py` — draft/publish CAS (including first
  save revision 0 and review-bumped revisions), identity/media separation,
  consecutive drafts, identity-only diff/publish, publish-current, discard,
  restore, locale provenance/review, media hardening (including overlong
  dimensions, decompression bomb and EXIF strip/orientation), clear semantics,
  limits/name/key, cross-scope uniqueness, manual skills, user diff authz,
  default precedence/dangling defaults, admin list default state, admin
  duplicate transactionality and draft refusal, step-up, audit redaction, list
  media budget, body/rate limits (including chunked streams without
  `Content-Length`), dead-helper/seed contract checks.
- `backend/tests/test_persona_authz.py` — authz, IDOR, validation, alias parity,
  media round-trip.
- `backend/tests/test_persona_media_upload.py` — upload canonical caps,
  thumbnails, EXIF strip/orientation, oversize/malformed/bomb/animation/SVG/MIME
  rejections, kill-switch rollback, rate limit, metadata-only rows with
  tenant-scoped object keys + bytes in the configured store, asset-reference
  detail/list/bootstrap shapes and 422 validation, admin draft/publish
  preservation, duplicate sharing with replace/delete/archive/draft reclaim,
  cross-user/identical-content authz/unknown/malformed paths, cookie-only
  browser media GET profile-binding exemption (writes still bound), two-admin
  draft-only asset read/save with non-admin isolation, post-commit object
  cleanup with audit-failure rollback proof, missing-object 404 + clean
  storage-error 503s, purge/account-erasure cascade, fake non-local
  object-store/partial-put cleanup, export and desktop local object-root
  backup/restore media inclusion.
- `backend/tests/test_persona_migration.py` — 0027–0032 upgrade/downgrade on
  SQLite + Postgres, legacy normalization/backfill, seeds, inventories.
- `backend/tests/test_openapi_contract.py` / `test_api_surface.py` — OpenAPI
  schema limits/provenance and canonical/alias route manifests.
- `frontend/src/tests/personaEditor.test.tsx`, `personasPage.test.tsx`,
  `personaContract.test.tsx` (real transport create/update/publish payloads),
  `personaAdapter.test.ts`, `personasApi.test.ts`, `adminSurface.test.ts`,
  `settingsMap.test.ts` — editor/list/admin contract and interaction coverage
  (deny/inherit tool rules, review-then-save CAS, stale-hash retry,
  identity-only publish diffs, cross-scope Unicode names, non-six BCP-47
  locales, restore/archive confirmations, manual-skill explanation, section
  ids/scroll/hashchange/toggle hash sync, persona-pack Preview JSON validated
  against the vendored schema, and upload fallback-vs-error surfacing).
- `e2e/test_persona_media.py` — real-browser upload/crop/remove/fallback,
  browser `<img>` media GET without `X-Profile-Id`, Preview JSON persona-pack,
  section anchors and `#history` deep link (`./scripts/run-e2e.sh
  e2e/test_persona_media.py`).
