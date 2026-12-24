# Changelog

All notable changes to **Career Assistant** are documented here.

## [Unreleased]

### Fixed

- **Capability guide links to the Personas user guide at its published docs slug (`personas-guide`).** The `ai-personas` showcase card now resolves on the docs hub instead of pointing at a non-existent `user/personas` route.

## [v0.22.0] - 2026-12-23

### Added

- **Account sessions can sign out other devices without ending the current session.** Settings → Account → Signed-in devices now offers a confirmed **Sign out other devices** action that calls `POST /api/v1/me/sessions/revoke-others`, keeps this device signed in, refetches the session list and marks other rows as signed out, announces success via a focused status region (errors via alert, with focus restored on cancel/error), and disables the action with an explanation when no other active sessions exist (expired-unrevoked, revoked and missing/invalid-expiry rows do not count; the explanation is linked via `aria-describedby`). A `revoked: 0` response announces that no other devices were signed out instead of claiming success; it stays separate from **Sign out everywhere** (`POST /auth/logout-all`). Copy ships in all six locales (en/de/el/es/fr/zh-Hans); settings docs and frontend tests are updated. Revoke-others failures show a safe generic localized error with no raw server detail, and 403 is not mapped to a wrong-password error. The backend now lazily clears and persists expired-unrevoked session device facts (`ip`, `user_agent`, `last_seen_at`) in `CareerSessionStore.list_for_user` (active rows unchanged; revoked rows retain the documented `last_seen_at`), with no schema migration. The auth-kit pin moves to merged PR #18 commit `b9c5c777` (after v0.9.0 main, including session-list `Cache-Control: private, no-store`/`Pragma: no-cache`, lazy expiry clearing and prior H0 commits); no remote, flag or admin change.

- **Career's thin account avatar route.** `GET /api/v1/me/profile/avatar` serves the session user's owned **Default**-profile photo document (no user/document/hash parameter; `?v=` is a decorative cache-buster and never a lookup key) and `GET /api/v1/me/profile` now returns `avatarUrl = "/api/v1/me/profile/avatar?v=<first 8 hex of photo_document_id>"` only when the Default profile references an owned `kind=photo` document (foreign/wrong-kind references and active/other profile photos never leak, and missing-Default fallback remains stable). Because `/api/v1/me/photo` stores the client-declared MIME and original bytes, the route returns `304` on `If-None-Match` before any read/decode; on a miss it reads with a bounded `min(2 MB, max_upload_mb)` cap and re-sniffs/decode-checks/re-encodes with Pillow in a worker thread, bounded before dispatch by a per-event-loop 4-token anyio capacity limiter so at most 4 worker threads are consumed (off the event loop): only single-frame PNG/JPEG/WebP within the pixel bounds is served as a fresh canonical encode of the sniffed `Content-Type` (EXIF orientation normalized, EXIF/GPS and trailing polyglot bytes stripped, palette/RGB transparency preserved), cached in a bounded process-wide id/`updated_at` cache (8 entries / 16 MB) so repeated GETs do not re-decode; cache entries are invalidated after the DB commit succeeds on photo unset/delete, gallery/document delete, profile delete and account erasure (no dedicated per-user decode limiter beyond the request middleware). Non-image, SVG, GIF, APNG/animated, corrupt, decompression-bomb, 4097-edge/oversized, missing-object and foreign cases are all the same hidden `404` with no exception detail. Responses use `Content-Disposition: inline`, `X-Content-Type-Options: nosniff`, `Cache-Control: private, max-age=300`, `Vary: Cookie`, an `ETag` from the document id/`updated_at`, and `If-None-Match` → empty `304`; there is no presigned URL or redirect, storage failures keep the existing clean `503` mapping, and `/me/photo` remains metadata/upload/delete only. No migration or schema change; tests cover formats, spoofed MIME, canonicalization/EXIF stripping, headers/304/off-loop/cache, `?v=` ignore, anonymous/expired 401, hidden 404 invalid stored bytes, dimension edge/APNG, Default vs active, foreign/wrong-kind isolation and envelope, deletions and the schema-valid envelope URL; OpenAPI (including 200 image/304/404/503 annotations), extracted routes, generated frontend types and docs are updated.

- **AI task-scope policy and system-only embeddings.** Every AI task registry row now explicitly declares a `scope_policy` (`system_only` or `user_overridable`; the `TaskDef` field has no default) and audit-only tool/MCP/sandbox rows are marked and excluded from assignment. System-only tasks (posting/catalog/taxonomy/translation/query-curation/job-generation/smart-search/embeddings) resolve from system assignments only — stray personal task rows, personal capability-slot defaults and personal tier models are ignored before slot fallback — and run with no account: every system-only caller passes `user_id=None`, and the gateway normalizes the effective account to `None` before rate limiting, budgets, pack lookup and audit, so no per-user AI rate bucket, user budget or `ai_generations.user_id` attribution applies (shared task/global budgets still do). This covers posting extraction/mapping/skill resolution, triage, catalog enrichment, relation and skill-relation suggestions, job generation, translation, query curation, smart search, embeddings/vector index and retrieval, and the direct MCP/sandbox/tool audit rows; smart search keeps its per-user miss limiter in the endpoint service outside the gateway (cache hits still bypass it), and the admin persona-localization path resolves without the admin's personal override. The personal `/api/v1/ai/tasks` listing and `/api/v1/ai/assignments` hide/reject system-only and embeddings rows, personal setup rejects `bind_embeddings` and filters embeddings models, personal providers reject/hide embeddings models, and admin system settings still configure every assignable task; shared vector spaces are unchanged. In the frontend, the personal surface requests user-scope tasks and omits system-only tasks and embeddings from task/default/model-capability selectors, personal setup and re-run never send `bind_embeddings`, and the instance surface lists and labels system-only tasks while keeping embeddings configurable. Tests cover the registry table (including the required explicit policy), stray-row/slot/tier gating, gateway account normalization before limiter/budget/audit for smart search, embeddings and representative system-only tasks, user-overridable attribution/rate/budget preservation, caller checks, personal listing/assignment filtering, setup filtering, admin configuration, frontend scope-aware tasks/models/setup/re-run flows and persona-localize admin resolution.

- **Connected clients page and deprecated legacy MCP admin panel.** Settings → Tools → Connected clients (`/settings/tools/connected-clients`, `tools.mcp-server`) is now the single user-facing MCP server page: it lists `/api/v1/me/mcp-clients` bindings with client kind, label, server-derived profile, closed `career.read`/`career.propose` scopes, access limits, last use, expiry and legacy/migration warnings; pairs a local harness with a one-time code (the browser never calls `/exchange`) or creates a one-time token shown once via `SecretOnceBlock`; rotates/revokes behind an explicit confirmation with one-time secret display; and shows redacted per-client audit rows (tool, outcome, time, label only — never arguments, request ids or hashes). Loading/empty/offline/unsupported/wrong-profile/admin-disabled/error states map typed `McpApiError` status/code/request-id from `frontend/src/api/mcp.ts`, with retry and copy/paste fallback; the remote MCP control is disabled default-off with no hosted OAuth claim. The old combined `McpServerSection` is split: its legacy-token panel is deprecated with a clear local-only migration notice (rotate/revoke migrated tokens; no new legacy mint action), while system admin policy/status/allowlist/all clients/redacted audit/pending MCP cards live in an admin section on the same Connected clients page. The live external MCP client bridge `/api/v1/ai/mcp/servers*` stays its own admin panel in Tools → MCP (`tools.connectors`), distinct from `tools.mcp-server`. Typed API wrappers cover `/api/v1/admin/mcp-server` legacy/clients/audit and the external bridge; the settings nav adds the Connected clients route aligned with the admin-surface `ui_routes.system` mapping; copy ships in all six locales (en/de/el/es/fr/zh-Hans) with RTL/`<bdi>`/44 px targets/focus/axe coverage; tests and the MCP e2e spec target the new page.
- **MCP server canonical mount and Connected clients.** The single FastMCP app/verifier/lifespan/rate-limiter is now mounted at the canonical `/api/v1/mcp-server` route-class `machine` mount plus the local-only `/mcp` alias (alias responses carry `Deprecation`/`Sunset`/`Link` headers and `alias_route_hit` telemetry; canonical is clean), with an exact `session` `/api/v1/mcp-server/descriptor`. Product-owned SQLAlchemy bindings/grants/epoch/replay/revocation/audit tables land in migration `0033` (SQLite/PostgreSQL) with closed-enum/nonnegative/status CHECK constraints: opaque SHA-256 client tokens, closed `career.read`/`career.propose` scopes, profile-ownership validation on binding creation, expiry/allowlist/epoch/revocation. Production mount boot calls the fail-closed `boot_epoch_gate()` (`initialize_if_missing=False`) with durable boot epoch/marker continuity and a local backup-restore marker (or deployment env marker), bumping the epoch and revoking old bindings/grants/replay claims before serving; conflicting deployment/on-disk restore markers or expected epochs fail boot closed. The machine verifier and FastMCP token verifier are path-aware and fail closed (only positive live bindings at the two local mount roots; unknown bearers rejected at the route-class boundary; descriptor/other paths never accepted; legacy local-only tokens rejected on remote/OAuth/audience paths and while `MCP_REMOTE_ENABLED=true`). Browser-only management API `/api/v1/me/mcp-clients` (list/create/pair/exchange/rotate/revoke, bounded one-time pairing codes propagating `expires_in_days` to token expiry, per-profile/IP rate limits, token/code responses and errors carrying `Cache-Control: no-store`/`Pragma: no-cache`, token plaintext shown once, no hashes, unknown scope values never echoed), system admin policy `/api/v1/admin/mcp-server` (status/settings/tools/audit + legacy-token migration notice), and `CAREER_PUBLIC_URL` passed to auth-kit as the configured public origin. The MCP tool surface is an explicit allowlist of safe read tools plus proposal-only `profile_update` (Class-B card, `hitl=True`; legacy `write` scope maps to `career.propose`); `run_autopilot`, `create_career_path`, `my_notifications`, `application_transition`, `cv_ops`, `set_application_stage`, `add_application_note`, CV generation/vision, web tools and internal `load_skill` stay internal chat-only. Audit args persist only strict UUIDs, strict 8-char Crockford posting refs and closed enum values — every other string (including `target`/identifier-shaped free text) is digested; error paths/logs/responses never carry raw arguments. The SQL auth-kit store adapters use atomic unique-constraint replay/revocation writes and epoch bumps that revoke old artifacts. Migration folds legacy `mcp_tokens` into legacy-local-only grants preserving hashes/lineage, and downgrade restores `mcp_tokens` with hashes/scopes/lineage intact. Route classes add exact `/api/v1/instance/config` `public`, exact `/api/v1/instance/update-check` `session`, public endpoint-token feeds `/api/v1/me/calendar.ics` + `/api/v1/me/feeds/rss`, management `/api/v1/me/feed-tokens*`/`/api/v1/ai/mcp*`/`/api/v1/admin/mcp-server*`, exact legacy `/api/v1/ai/mcp/{status,settings,tokens*,tools,audit}` deprecation with product-scoped replacements, non-deprecated `/api/v1/ai/mcp/servers*`, conditional `/` SPA public mount and schema-2 route extraction. The shell-attached desktop gate is tested through a real `ShellGateMiddleware` app, and docs/user/dev/OpenAPI/generated API types are updated; auth-kit pinned to merged `484f785`.
- **AI-assisted persona localization (ADR-0087 / plan 250).** The new default-off `persona_localize` AI task (text capability, routed to the fast tier by default, explicit assignment required — the text slot does not make it available) drafts localized persona `name`/`description`/`language_notes` through strict stateless endpoints `POST /api/v1/personas/localize` and `POST /api/v1/admin/personas/localize` (admin gate + `persona_admin` step-up; `/api/v1/ai/...` aliases follow the compatibility window). The instance setting `ai.personas_localize_enabled` (AppSetting, default false) plus task assignment gate availability, exposed in persona bootstrap as `localize_available`/`localize_disabled_reason` (`disabled`/`unassigned`). Requests are strict (`source_locale`, `source{name,description,language_notes}`, 1–5 distinct target locales excluding source, optional `phi_attestation`/`persona_id`), source metadata travels as JSON data inside a code-owned prompt, output is schema-validated (exact locale set, extra-field rejection, lengths 40/120/500, plain text with no HTML/`<`/`>`/control characters, whitespace normalization with safe warning codes) with at most one repair retry, rate/budget/in-flight/outage/invalid-output failures map to stable typed codes (`localize_disabled`/`localize_unassigned`, `localize_rate_limited`/`localize_budget_exceeded`/`localize_in_progress`, `localize_provider_error`, `localize_invalid_output`), and no persona/locale/version rows are written. Gateway `ai_generations` rows keep metadata/tokens/cost but redact prompt/output/error text, and the audited `persona.localize` action records task/scope/locales/target count/model/tokens/cost/outcome/error code/request id only. Locale inputs now accept only `source: "machine"` (explicit `"authored"` rejected; omitted source stays authored and unchanged rows preserve provenance/review; content/source changes clear review and recompute `source_hash`). The editor wires `PersonaLocalesEditor` generate props to an accessible target selector dialog (up to 5 targets, exclude source, preselect active locale, explicit overwrite acknowledgement for existing rows), shows provider consent, localized progress/errors/retry, populates machine drafts with an “AI-generated — review” badge, never auto-saves or auto-publishes, and both publish dialogs show a needs-review warning requiring an explicit acknowledgement checkbox before publishing unreviewed machine locales. Copy ships in all six locales (en/de/el/es/fr/zh-Hans); OpenAPI, generated types, admin route manifest, tests and docs are updated.
- **Persona media upload UX and editor polish (plan 253).** The frontend pin moves to `@neuronection/assistant-ui@^0.99.4` and the persona editor/list/picker adopt its async upload picker, square crop/zoom dialog, drag/drop/paste input, asset-reference contract helpers and lazy validated avatar/tag rendering with deterministic fallback. `PersonaAvatarPicker`/`PersonaTagEditor` upload through the new typed client `uploadPersonaMedia` (`POST /api/v1/personas/media?kind=avatar|tag`, multipart FormData, progress callback, 5 MiB pre-check, typed `ApiError`/detail codes) and save `{asset_id,url}` references through create/update/admin draft/publish/duplicate/restore/list/detail while existing `data_url`/`image_url` rows keep working; only unavailable/offline network status 0, a 404 endpoint or the `media_upload_disabled` 503 rollback flag falls back to the client `data_url` encode path, while validation/permission/rate-limit/server errors surface instead of bypassing server validation. Detail responses keep full asset URLs and lists/bootstrap use `/thumb` paths; remote/unsafe URLs are rejected/dropped. The editor is now one focused identity block (avatar tile, large name, read-only immutable Key · ID subtitle, description counter with Source/Custom reset, inline tag chips with icon/logo upload), a read-only model/runtime context row linking to AI settings (personas never choose an LLM), a prominent instructions section with **Compare revision** unsaved-draft diff and Unsaved changes state, compact expandable summary rows (`Tools`, `Tool rules`, `Skills`, `Generation`, `Languages & locales`) with current-value summaries, `+N` overflow, keyboard `aria-expanded` toggles, stable section ids/anchors, scroll-to-hash on mount/hashchange and hash sync on toggle (Skills expands by default only with enabled entries or a hash target), a collapsed **Preview JSON** row with Show/Hide + Copy and copy announcement showing the schema version 1 `persona-pack` contract preview derived from the draft/detail state (deterministic draft key and server-field placeholders, `restricted` engine, allowlist variables projection, generation defaults, canonical `content_hash`/locale hashes) validated against the vendored persona schema in tests, and a sticky footer (`Save & Create` on create, `Save` on edit, admin `Publish`) disabled with an explanation while invalid/submitting/conflict with reload feedback, Ctrl/Cmd+S, reset/leave/discard/archive confirmations, 44 px targets, reduced motion and six-locale copy. Tests cover adapter asset/data-url/remote mapping, multipart upload and errors, upload success/fallback/error-surfacing/asset payloads/removal, list/picker asset rendering and fallback, editor ID/counters/compare/summary keyboard/+N/section ids/scroll/hashchange/hash sync/persona-pack Preview JSON schema validation and copy/sticky footer states/leave confirmations/axe, the real-client contract transport, and a real-browser e2e spec for upload/crop/remove/fallback and editor polish; docs and CHANGELOG are updated.
- **Persona avatars and tag logos can be uploaded as authenticated, tenant-scoped assets.** `POST /api/v1/personas/media?kind=avatar|tag` accepts one multipart image (5 MiB raw body cap before re-encode), validates magic/MIME, dimensions/pixels, animation, SVG/GIF and decompression bombs, strips EXIF/GPS, downscales to canonical avatar ≤512×512/≤96 KiB and tag ≤128×128/≤32 KiB outputs, and stores content-addressed bytes plus bounded thumbnails (avatar ≤128×128, tag ≤64×64) in the configured family object-storage backend (local filesystem, S3 or Azure Blob) under tenant/user-scoped keys while `ai_persona_media_assets` (migration `0032`) keeps only metadata and object keys. The endpoint is write-rate-limited and returns `{asset_id, kind, url, thumb_url, width, height, bytes, content_type, sha256}`. Persona create/update/admin/draft payloads accept `{asset_id, url?}` avatar/tag references alongside existing `data_url`/`image_url`, reject remote/mismatched/unknown/wrong-kind references with typed 422s, preserve references through drafts/publish/restore/duplicate (shared content-addressed assets), and return asset references without base64 (full media path in detail/editor, `/thumb` in list/bootstrap). `GET /api/v1/personas/media/{asset_id}` and `/thumb` (and the `/api/v1/ai/personas/media/...` alias) require a current user and same-scope access (cross-user/unknown/malformed ids are 404), are exempt from `X-Profile-Id` for GET/HEAD only so browser `<img>` loads work while writes stay profile-bound, serve the stored content type with `Cache-Control: private, max-age=31536000, immutable`, `ETag` and `X-Content-Type-Options: nosniff`. Replacing/deleting/archiving/discarding/erasure reclaims unreferenced metadata while keeping shared ones, with object bytes (canonical + thumbnail) deleted only after the metadata transaction commits (rollback/audit failures keep bytes and old references intact) and a shared orphan sweep; admin callers also see assets referenced only by admin-visible staged drafts (so a second admin can open/save the same draft) while non-admin draft-only assets stay hidden. Storage provider failures surface as clean 503s without detail leaks, and assets are included in local backup/restore (object root) and user export (read from object storage). The instance setting `ai.personas_media_upload_enabled` (default true; `CAREER_PERSONAS_MEDIA_UPLOAD_ENABLED` fallback, documented with `CAREER_RATELIMIT_PERSONA_WRITES` in `.env.example`) is the rollback kill-switch: disabled uploads/new references return 503 `media_upload_disabled` while existing asset references stay readable and `data_url` writes still work; `purge_owner_assets` is documented as a test/admin erasure helper. The vendored persona schema is synced to the canonical media-reference contract, and OpenAPI/generated API types are regenerated.
- **Persona settings surfaces adopt the shared 0.99 components and focused navigation.** `@neuronection/assistant-ui` is pinned to `^0.99.2`. Personal and instance persona lists now use the shared card grid with avatars, tag chips, search, scope/status/tag filters, pagination, deep-linkable editor routes and per-card lifecycle actions (edit/view read-only, duplicate, default/lock, archive, delete for owned rows, publish for drafts, version history); the legacy `AdminResourceTable` persona lists are gone. The full-page editor uses `PersonaAvatarPicker`/`PersonaTagEditor` (with camelCase↔contract snake_case media mapping), the full contract icon/accent vocabulary, `PersonaLocalesEditor` dropdown tabs with the source-language select and admin locale review state, `PersonaResponseLanguageField` Combobox, `PersonaVersionHistory`/`TextDiffView` compare and restore, `PersonaPublishDialog` (required note, dirty guard, stale-hash recovery), draft discard, and a read-only view for non-owned rows. The chat picker uses the library `PersonaSwitcher` with tag filters and the Manage personas entry; the pending state is carried by the trigger identity + Pending badge (no redundant pending strip), while blocked/error notices use the shared `PersonaSwitchStrip` alert. `/settings/**` renders the focused single-menu settings shell (ADR-0086 / plan 251): no primary app sidebar or mobile drawer, one `<nav>`, history-aware Back to app with focus move/restore, and preserved deep links/legacy redirects. All new copy ships in the six locales (en/de/el/es/fr/zh-Hans); Python/pydantic payloads stay snake_case (`avatar.data_url`/`image_url`) with no camelCase leakage; tests cover the adapter fixture, avatar/tags, locale/source/review, card pagination/filters/actions, version/publish/discard, picker tag filters/actions, focused navigation and axe.
- **Persona drafts are staged per system persona and published atomically.** `ai_persona_drafts` (migration `0031`) holds one admin working copy with a revision CAS counter and staged immutable version pointer. Admin `PATCH` and child edits stage identity, avatar/tags, content and locales without changing the published persona or what user lists/pickers/bootstrap see; admin detail/list/preview read the draft. Publish (plus `expected_revision`/`If-Match` PATCH concurrency) recomputes and validates the full diff/hash (prompt, tools, skills, **identity/media and locales**), promotes everything in one row-locked transaction with same-transaction audit, and clears the draft; `DELETE /admin/personas/{id}/draft` discards it. `POST /admin/personas/{id}/duplicate` performs the scoped one-transaction copy with step-up, audit and fork link. Restore now creates a new published version (version-only identity/media rule documented) and locates user diffs at `/personas/{id}/versions/{version}/diff`.
- **Locale provenance and review are persisted and server-controlled.** Locale DTOs expose `source`, `source_hash`, `reviewed_by` and `reviewed_at`; clients may declare `source` but cannot forge review fields. New admin-only `POST/DELETE /admin/personas/{id}/locales/{locale}/review` actions (step-up + same-transaction audit) stage review on the draft; publish/restore preserve provenance, review and `source_hash`, and published locale rows stay byte-identical until publish.
- **Persona admin list maps real effective defaults.** `is_default`/`default_locked` now reflect the effective precedence (locked system default → user default → system default → `CAREER_DEFAULT_PERSONA_KEY` → built-in `career-general` → oldest published system row) on user and admin lists/bootstrap; archiving/deleting a default clears it, and archiving a locked default is refused with 409 `default_locked`.
- **Structured persona provenance edits persist source/reviewed fields.** `source` (authored/machine) is accepted on locale inputs; review fields are server-owned and only changed through the audited admin review endpoints.
- **Personas accept an optional avatar and authored tags.** `POST`/`PATCH /api/v1/personas` and `/api/v1/admin/personas` accept an optional `avatar` (`{data_url}`) and up to eight `tags` (`{label, icon?, image_url?}`); the fields are returned by list, bootstrap and detail responses, and duplication copies both. The server validates the base64 PNG/JPEG/WebP data URLs against magic bytes and decoded caps (96 KiB avatar, 32 KiB tag logo), trims/deduplicates labels case-insensitively and rejects invalid payloads with typed 422s. Migration `0030` adds the nullable `ai_personas.avatar` and non-null `ai_personas.tags` JSON columns; OpenAPI and generated API types are regenerated.

### Changed

- **Installer artifacts re-synced from the canonical contract.** The generated bootstrap, `installer.json` documentation link (`/en/docs/career/`), `/ready` readiness path, release workflow checkout pin (v7.0.1), checksum manifest and installer self-test expectations now match the family installer template.
- **Version-manager release check matches the dynamic README badge.** Removed the stale static-badge regex propagation from `version_manager.toml` and updated the development guide; `version_manager.py check` is clean again.
- **Desktop shell retired the URL/header secret for cookie bootstrap.** The legacy query/header shell secret and `sessionStorage` wiring are gone (the obsolete desktop token helper is deleted); the SPA now asks the pywebview `js_api` bridge (`DesktopApi.shell_code()`) for a fresh one-time high-entropy code and POSTs `{code}` as same-origin JSON to `/api/v1/auth/desktop/exchange`. The exchange accepts loopback peer + loopback `Host` + exact loopback same-origin `Origin` (or absent Origin for non-browser loopback tests) and JSON body only, consumes the code once (~30 s TTL), and never leaks it to URL/query/storage/logs/Referer. Server/web and authenticated desktop answer the exchange 404 before any cookie/credential/CSRF check; open desktop with a valid session/refresh cookie answers 403 while stale/invalid auth cookies are cleared/ignored; `POST /api/v1/shell/exchange` sets only boot-bound shell/marker cookies, requires session + `X-CSRF-Token` echo to re-arm an authenticated desktop, and never mints a session. The shell gate is the auth-kit `career_shell` cookie (HttpOnly `SameSite=Strict`); the desktop CSP `'unsafe-eval'` variant now follows the boot-bound HttpOnly `career_desktop_csp` marker cookie only (stale/missing marker stays strict, no query marker). Login/register/demo/refresh responses arm shell+marker in shell-attached desktop mode, logout/logout-all clear all five cookies, and restart/session invalidation clears stale markers; system-browser open navigation arms boot cookies only (no session) while browser `web` mode has no bridge code: fresh `careerassistant web` / `run-dev.sh` profiles default to `CAREER_AUTH_MODE=authenticated` (login/register; first user admin) and an existing `open` desktop profile is refused with desktop-window/reset guidance (never a URL secret). `POST /api/v1/auth/refresh` validates a present `Origin` against the configured `CAREER_PUBLIC_URL` public origin in server/web mode (never `Host`; cross-origin/`null` 403) or the loopback listener origin in desktop/local mode; `run-dev.sh` exports the browser Vite origin and the Vite proxy preserves `Host` so behind-proxy refresh/CSRF recovery works; it accepts an empty/non-JSON body and ignores access/session cookies as authority. CSRF recovery in the client rotates the refresh cookie once; open-desktop local-boot sessions (no refresh family) clear readable app auth and dispatch unauthenticated on loss. Machine routes (`/api/v1/mcp-server` + local `/mcp` alias) keep canonical/alias parity and bypass the shell gate only after the binding credential verifies; browser/session/mixed credentials stay 403. Backend/docs/security/frontend tests and the new `test_shell_bootstrap.py` matrix cover the positive/negative cases; no remote MCP/OAuth enablement is added.
- **T3.4c review follow-up.** Security headers now mount outside the auth-kit route-class/shell/CSRF/session middleware (version-preview CSP stays outermost) so direct 401/403 refusals carry `nosniff`/`X-Frame-Options`/`Referrer-Policy`/CSP; `CareerSessionStore` implements `AtomicRotateStore.rotate_if_current` with a conditional UPDATE compare-and-swap so concurrent refresh races have one winner and revoke the family with the reuse `token_version` bump; the real `careerassistant web` entrypoint now has an integration smoke test covering fresh-profile registration, login, `/auth/me` and origin-checked refresh without a pywebview bridge; `run-dev.sh`/`.env.example` document `CAREER_PUBLIC_URL`, Vite preserves Host for desktop-identity proxy refresh, and the system-browser test asserts navigation arms boot cookies only (no unattainable bridge exchange). The version-preview CSP middleware now normalizes request paths with the auth-kit route-class normalizer (rejecting invalid paths fail-closed), so a trailing-slash `/preview/` keeps `default-src 'none'` instead of falling back to the SPA CSP.
- **Approved Neuronection brand kit rollout (plan 257).** Public brand assets now expose only approved matte 3D PNG renders and raster derivatives — no SVG logo, favicon or wordmark files ship in `assets/` or `frontend/public/`. `assets/icon-512.png`, `assets/icon-192.png`, `assets/icon-32.png`, `assets/icon-16.png`, `assets/favicon.ico` and `assets/apple-touch-icon.png` vendor the approved career-assistant brand-kit files (with `icon-192.png` derived by deterministic LANCZOS resize from `career-512.png`), and `scripts/sync-brand.sh` copies those six canonical files byte-identically to `frontend/public/`, removes obsolete SVGs, and offers a `--check` drift mode that fails without writing (including on stray SVG logo assets). `frontend/index.html` serves PNG favicons `/icon-32.png` and `/icon-16.png` with `/favicon.ico` and `/apple-touch-icon.png` fallbacks, the UI logos use `/icon-192.png`, the service worker uses `/icon-192.png` as its notification icon and `/icon-32.png` as badge, the README logo uses `assets/icon-512.png` and the hub ecosystem tile uses `career.png?v=4`, packaging installs the PNG icon, and a Vitest brand-asset gate verifies canonical raster hashes, byte-identical derived copies, PNG modes/dimensions, SVG absence and local-only runtime references.
- **Persona picker and settings chrome follow owner UX feedback (2026-12-15).** The picker no longer renders a redundant "will reply from your next message" strip or its Undo/Stop controls: pending state is visible on the trigger identity and picker row with a Pending badge; only actionable blocking/error notices render (inline alert, dismissible). The chat picker no longer renders the New persona footer or per-row duplicate/copy icon (library 0.99.1 keeps `onCreate`/`onDuplicate` as compatibility no-ops): creating and duplicating personas live on the Manage personas cards/editor, while Manage personas stays reachable from the picker header; the focused settings chrome keeps one menu at a time. Persona list/editor/picker use only `--as-*` tokens, 44 px touch targets, focus-visible rings, reduced-motion transitions, `<bdi>` names/endonyms, and no native `<select>`.
- **Persona media validation is hardened and clears are explicit.** Avatar/tag images are checked pre-decode and decode-capped (96 KiB avatar, 32 KiB tag logo, 350 KiB aggregate per request), decoded with Pillow against dimension/pixel caps, MIME/magic matched, stripped of EXIF/GPS and re-encoded canonically; animation, SVG, remote URLs, corrupt/oversized inputs and duplicate labels after Unicode casefolding are typed 422s with no payload echo. Omitted PATCH fields preserve, `avatar: null` clears the avatar, and `tags: null`/`[]` clear tags. Persona request bodies are capped at 2 MiB (stream-counted for chunked/headerless requests too, 413 `payload_too_large`), persona writes are rate-limited (`CAREER_RATELIMIT_PERSONA_WRITES`), and list/bootstrap media is bounded (512 KiB aggregate budget + pagination).
- **Persona contract limits now match DB/API/schema and legacy rows normalize.** Name ≤40, description ≤120, notes ≤500, locale code ≤35 with the contract pattern, locale fields 40/120/500, prompt ≤8192 bytes, generation stop items 1–64 chars, icon/accent closed vocabularies; migration `0031` aligns columns/CHECKs, truncates/re-slugs overlong legacy data (documented one-way policy), maps legacy seed icons/accents (`mic`→`message-circle`, `file-text`→`book-open`, `teal`→`ai`, `amber`→`warning`) and backfills draft rows. Whitespace-only names are 422 `name_invalid`; keys are deterministic contract slugs; names are unique across the visible scope set (user own + published system rows). Manual skill activation is accepted and resolves off with `activation_unsupported` (the editor disables it with a localized explanation); skill pins validate against visible published packs.
- **Retired route aliases now record traffic for the 89-5 zero-traffic soak.** Every old-path request emits one `alias_route_hit product=career alias=… canonical=… method=…` record (path and method only — no query, headers, body or ids), so the compatibility aliases can be removed on evidence after the sunset rather than by guess.
- **Docs content cleanup for upstream publishing (plan 245).** User and developer docs replace internal ADR/plan/decision-id markers with plain prose; the operations page fixes the product documentation link, backup wording and readiness probe (`GET /health` liveness; `GET /ready` readiness after boot, at the release migration head and with required storage available, else 503); user guides replace root-absolute `/settings` and `/postings` app-route markdown links with UI-path code spans; and self-host runbook links render as absolute `neuronection/self-host` GitHub URLs.
- **Docs coverage and polish for upstream publishing (plan 245 P1/P2).** The bundled `career-csv` and `career-jsonld` connectors now ship `docs/` trees and manifest `docs` pointers (CSV from a URL, comma-delimited; schema.org `JobPosting` extraction), and the CSV prose in the job-source guides matches the implementation. User docs add Usage and cost, Glossary and FAQ pages; developer docs add Contributing; connector and extension guides link the Connector SDK overview and the extensions hub. The off-host backup timer and capture pages are expanded, the scheduler's adding-features anchor is corrected, and every unlabelled code fence across `docs/` is tagged. No runtime or API behavior changes.
- **Deployment guide optional `.env` step uses plain Markdown (plan 261).** The optional pre-start `.env` instructions in `docs/dev/deployment.md` are a bold lead paragraph with a normal code span instead of a raw HTML `<details>`/`<summary>` disclosure, preserving the commands and prose so the hub docs raw-HTML gate reports zero matches.
- **Configuration step-ups adopt the auth-kit 0.9 action vocabulary.** The auth-kit pin moves to v0.9.0 (`aa2922c`), which adds `ai_config`, `persona_admin` and `tool_connector` to the closed `StepUpAction` set alongside the existing `export`. AI system-scope provider/model/setup/default/task-assignment writes now require a fresh `ai_config` proof (a user's own personal AI configuration stays un-gated), every `/api/v1/admin/personas` mutation requires `persona_admin`, the MCP connector settings and token mint/rotate/revoke require `tool_connector`, and the audit CSV export requires `export`. Authorization and hidden-404/scope resolution run before the proof, so a non-admin sees the ordinary refusal; a proof for one action never authorizes another. `ai.tasks`, `tools.personas`, `tools.connectors` and `app.audit` now declare the mechanism in the admin-surface contract with the new proof tests, and the OpenAPI contract plus generated API types are regenerated. The frontend already handles any `403 step_up_required` through its global re-authentication modal.

### Fixed

- **Prerelease clients use the beta update channel.** The update check now classifies the running version through `channel_of` and passes `beta` for an RC client, so a `0.22.0-rc.N` install is offered the newer `latestBeta` release instead of being compared only against `latestStable`; unparseable versions fall back to `stable`. Release packaging docs no longer claim a frozen-bundle MCP stdio sync smoke that does not exist.
- **Desktop backups include the real per-instance key family and restore is failure-safe.** `backup`/`restore` now read and write `auth_keys.json` in the instance config directory (not the data directory, which differs on Linux), so restoring on a new machine keeps encrypted AI/provider/webhook secrets decryptable; `prune_backups` caps weekly archives. Restore stages and validates the full archive first, checks SQLite integrity, and restores the previously live database and keys if migration or marker writing fails.
- **Packaged desktop builds resolve contracts under the frozen bundle and ship their runtime assets.** Admin Web Search catalog and market-data schema readers now resolve `contracts/` through `sys._MEIPASS`; the PyInstaller spec includes the embedded CV WOFF2 fonts/OFL license and the `sqlite_vec` native extension.
- **CV previews and JSON exports strip uploaded photo metadata.** The CV photo data URI now re-encodes through the same canonical metadata-free image path as the avatar route (sniffed type, EXIF/GPS stripped) instead of embedding raw `/me/photo` bytes; photo and document uploads read at most the configured limit plus one byte before rejecting oversized bodies.
- **Migration `0031` downgrade no longer corrupts shared-locale response languages.** The downgrade update is scoped by row id so truncating one persona version cannot overwrite another version sharing the same default locale; SQLite and Postgres roundtrip tests cover shared locales.
- **Desktop refuses a datastore created by a newer release without quarantining it.** A stamp beyond this release's migration chain now fails with install-newer/restore guidance and leaves the live datastore untouched, instead of moving it to `previous-datastore-*` and booting empty.
- **Notifications inbox load failures and failed actions are recoverable.** The inbox shows a localized alert with Retry instead of an empty-list success state when loading fails, keeps existing rows, and restores dismissed rows/unread counts with an error when dismiss or mark-all fails; MCP settings tests no longer depend on the 2027 expiry date.
- **Notification SSE streams release their database connection.** `GET /api/v1/notifications/stream` now closes the request session after the initial unread-count read and before subscribing to the long-lived stream, so idle SSE clients do not hold pooled database connections open; the stream remains on the in-process notification hint bus.
- **Docs and gate truth corrections.** The `live-postings` capability now reports the shipped fifteen connectors and real Explore filters (work authorization and closing window), the capability manifest adds the shipped personas and connected-clients surfaces, the privacy/security docs name the real config-dir key location, and the dependency-audit allowlist requires a matching package name instead of waiving collisions by advisory id alone.
- **Release smoke accepts the authenticated 401 for unknown API routes.** The frozen-bundle web smoke in `.github/workflows/release.yml` now matches `packaging/smoke-bundle.sh` (401/403/404), unblocking Linux package publication.
- **Generated artifact manifest matches the updated operations guide.** `scripts/generated.sha256` is refreshed for `docs/user/operations.md` after the deployment-doc cleanup so the deploy bundle checksum gate passes.

- **Dependency audit: bumped `pypdf` to 7.4.2 for CVE-2026-150312 and refreshed `axios` to 1.23.0 for GHSA-6746-99mh-37fc.** The previous `pypdf` constraint `>=6.21.4,<7` resolved 6.21.4, affected by uncontrolled memory use via crafted CMap entries (fixed in 7.2.0); the bound is now `>=7.2.0,<8` with `uv.lock` refreshed. `frontend/package-lock.json` moves `axios` 1.20.0 → 1.23.0 (fixed in 1.21.0; drops the transitive `proxy-from-env`). PDF text extraction, CV PDF tests and the frontend suite pass unchanged; active dependency-audit allowlist entries are retained.

- **Chat header keeps the persona trigger readable in narrow panels.** The chat header's actions strip now scrolls within a bounded width on narrow bubble/sidebar panels, and the persona trigger truncates instead of overflowing into the action buttons; the persona picker and bubble picker scenes now capture cleanly at 320px/390px. The visual-tour capture also skips the live notification stream (avoiding `networkidle` hangs and a held SSE DB connection) and the demo workspace enables personas so the persona scenes are reproducible.

- **Catalog family tree pills count their whole subtree.** `/api/v1/jobs/tree` now reports each family's `job_count` over its own subtree (matching the filtered result total and the rail's family facet), so a parent with no direct jobs no longer shows `0` while its children have jobs. The dashboard catalog total counts the subtree once instead of double-counting parent and child rows.

- **Plan 86c visual-pass fixes: 360px overflow, profile keyboard access and sessions load-error state.** Profile goal scope tabs use the shared `SegmentedTabs` wrap mode so long (e.g. Greek) labels wrap instead of overlapping at 360px. On narrow viewports (≤639px) the header UserMenu trigger hides only its name/email text block so the avatar stays the trigger with the same accessible name, settings content gets `min-width: 0`, and the notifications KindMatrix scroll wrapper uses paint containment so the wide table scrolls inside its box without expanding document scroll width. Profile Photo upload is now a real focusable button (`focus-visible` ring, disabled while busy) that opens the hidden file input from keyboard or click. Account sessions load failures now render a localized generic alert with Retry (no raw server detail) instead of masquerading as "No sessions.", keep a stale list alongside the alert, and disable Sign out other devices while the list is unavailable; refetch clears the error. Regression tests cover scope-tab wrap, session load error/retry vs empty, header actions, and photo upload focus/click/change; new copy ships in all six locales.

- **Career profile envelope fallback timestamp and tightened-schema conformance.** The read-only `GET /api/v1/me/profile` envelope keeps the Default profile's `updated_at` when present; if the Default row is missing (data bug), it now falls back to the stable account `created_at` instead of `users.updated_at`, so failed-login bookkeeping no longer moves `updatedAt`. Projections still sanitize legacy basics to the tightened vendored `user-profile` schema (invalid/alias timezones become `null`, long fields and links are bounded, `fullName` stays 0–200). Career's thin avatar route landed separately (see Added).
- **Desktop hides web-only admin settings while keeping both AI surfaces.** Following ADR-0069 / plan 260, the class-D desktop implicit owner sees both **My AI Configuration** (`/settings/ai`) and **Instance AI Configuration** (`/settings/ai-admin`) in the settings rail and can open both routes. Web-only admin surfaces — **Users** (`/settings/users`), **Instance personas** (`/settings/personas-admin` and its nested editor routes) and **Storage** (`/settings/storage`) — are flagged `desktopHidden`: the desktop shell filters them from the nav and redirects direct/interior deep links to **Account** before mounting the page (the Storage page guard shares the same fallback). Local-owner admin surfaces (Tools, Taxonomy, Companies, Audit & monitoring) stay visible and reachable on desktop. Web admins keep all 15 entries and can open every route, non-admin nav gating is unchanged, and tests pin the desktop-hidden set, desktop AI reachability, blocked deep links, web parity and the nav config.
- **Generated API types match the smart-search contract description.** `frontend/src/types/api.gen.ts` is regenerated from `contracts/openapi.json` so `npm run check:api` is clean after the system-only smart-search route description update.
- **Connected clients review follow-up.** Pairing-code results now show loopback exchange guidance (`POST /api/v1/me/mcp-clients/exchange`, JSON body, browser never exchanges) instead of a bearer-token snippet, while token results keep the bearer setup snippet with the "replace the token placeholder" hint; invalid expiry inputs (non-numeric, 0, negative, >365) are rejected with a localized inline error and disabled submit instead of silently creating non-expiring clients, and only an explicitly blank field means no expiry. The shared `SecretOnceBlock` copy button gets a 44 px target in Career's app CSS. Legacy panel copy records that the UI no longer offers minting while the deprecated compatibility API remains present for its deprecation window; the MCP e2e spec requires an admin precondition (no silent skip), drives canonical admin/Connected clients endpoints and keeps the deprecated-alias check separate.
- **MCP canonical-surface CI follow-up.** Frozen PyInstaller bundles now collect auth-kit's vendored `nx_auth/contracts/api-route-classes.json` route-class contract, the admin MCP status endpoint and browser/snippet expectations use canonical `/api/v1/mcp-server`, and the admin route manifest maps `/api/v1/admin/mcp-server/*` to `tools.mcp-server` with `/settings/tools/connected-clients` (settings-map checks align `tools.connectors` with external MCP clients and `tools.mcp-server` with the product-as-server surface).
- **AI provider/model conflicts and embeddings assignment report typed errors.** Duplicate provider names (per scope) and duplicate model ids/labels now return `409` with a readable detail instead of a generic `500`. The embeddings slot requires `embeddings` (not `text`), multimodal embeddings models carry `text`/`vision` input modalities without leaking into chat slots, and `apiDetail` renders structured `{message}` error details.

- **Persona media QA follow-up fixes.** Browser `<img>` media GETs now work in authenticated web mode without `X-Profile-Id` (GET/HEAD-only exemption; uploads/writes stay bound). Reclaim/purge deletes object bytes only after the metadata transaction commits so audit/commit failures cannot orphan references. Section deep links expose stable DOM ids/anchors, scroll on mount/hashchange and sync the route hash on toggle; Preview JSON now renders and validates the actual schema version 1 `persona-pack` contract document; second-admin draft-only assets read/save correctly while non-admin isolation is preserved; upload fallback is limited to network/404/`media_upload_disabled` and 4xx/rate-limit/5xx errors surface; `.env.example` documents the persona media/rate-limit knobs; Skills is no longer always expanded; and `e2e/test_persona_media.py` covers browser upload/crop/remove/fallback and editor polish.
- **Persona editor/list follow-up fixes from the independent evaluation.** Tool rules now model the full `{tool_key, mode}` enum and round-trip `inherit`, `allow` and `deny` unchanged instead of dropping deny/inherit entries. Admin locale review refetches detail metadata after staging so the draft revision stays current and the next save sends the right CAS without overwriting unsaved edits; the first admin draft save always sends `expected_revision: 0` and reports a typed `draft_conflict`. Personal version compare uses the user diff endpoint (`GET /personas/{id}/versions/{version}/diff`), while admin stays on the admin route. Publish dialogs in both the editor and admin list render instructions, identity/media, locale, tool and skill diff sections with empty states, and admin list stale-hash retries refresh the draft revision and new diff hash. Restore now asks for a destructive confirmation explaining that it publishes immediately and discards any pending draft, with corrected published-truth notices in all six locales; archive requires the typed name in the editor too. Client name validation mirrors the backend's NFKC/casefold uniqueness across own and visible published system personas. Non-six BCP-47 locale tags are accepted, preserved and addable via a custom tag field. Manual skill activation is disabled with a localized explanation. Draft-backed admin rows hide Duplicate and the admin duplicate endpoint refuses with 409 `draft_pending`. Persona request timeouts/caps count chunked/headerless bodies on the stream (not just `Content-Length`), with replay for valid requests. Compact buttons keep `max-sm:min-h-11` touch targets, collapsible chevrons use `motion-reduce:transition-none`, and 11 px meta text is now legible. Legacy icon translation keys and dead UI paths are removed.

## [v0.22.0-rc.7] - 2026-12-13

### Added

- **User administration adopts the auth-kit password step-up (plan 89).** The kit is pinned to the v0.8.0 release (`794490f`) and career installs `step_up_mode="mechanism"` with a product-owned SQL proof store (`step_up_proofs`, migration `0029`). `POST /api/v1/auth/step-up` verifies the caller's current password and registers a 10-minute proof bound to the session family and one action; the kit's role/activation, admin-password-reset and force-logout routes now refuse a missing, expired, wrong-action or other-family proof with `403 step_up_required` (familyless local-boot sessions fail closed with `step_up_unavailable`). The frontend adds a global password re-auth modal and retries the gated request once; cancelling leaves the action untouched. `app.users` declares the mechanism in the admin-surface contract, other career resources keep their dated delta, and the gate now refuses an expired delta or a mechanism without a proof test.
- **Tool surfaces now use the family API paths (plan 89-3, ADR-0084).** The MCP connector admin API moves to `/api/v1/admin/tools/connectors` (status, settings, token mint/list/rotate/revoke, live tools and call audit), web-search to `/api/v1/admin/tools/web-search` (settings plus the ordered provider catalog/list/create/update/move/delete/test routes), the user tool catalog to `/api/v1/tools/catalog` (list plus grant/revoke) and skill packs to `/api/v1/tools/skills`. The old `/api/v1/ai/mcp`, `/api/v1/ai/web`, `/api/v1/ai/tools` and `/api/v1/ai/skill-packs` paths stay mounted as duplicate-router/route aliases for the registered compatibility window (until 2027-06-30); alias responses carry `Deprecation`/`Sunset` headers and OpenAPI `deprecated: true` with globally unique operation ids. `X-Profile-Id` exemption now also covers `/api/v1/ai/mcp` and `/api/v1/ai/web`, so canonical and alias admin calls behave identically. The job-source `/providers` and job-skill `/skills` catalogs are product-specific and do not move. `contracts/api-routes.extracted.json` labels the new common surfaces (the external MCP bridge stays product-specific), the admin route manifest maps the connector resource-backed rows and owns the settings-map-only web/catalog/skills debt, and the frontend calls only canonical paths.
- **Personas now use the family API paths (plan 89-1, ADR-0084).** The personal persona API is served at `/api/v1/personas` (+ `/bootstrap`, `/default`) and the instance admin surface at `/api/v1/admin/personas` (+ `/default`, `/default/lock`), with the noun defaults under the persona resource. The previous `/api/v1/ai/personas`, `/api/v1/ai/admin/personas`, `/api/v1/persona-defaults` and `/api/v1/admin/persona-defaults` paths stay mounted as duplicate-router/route aliases for the registered compatibility window (until 2027-06-30); alias responses carry `Deprecation`/`Sunset` headers and OpenAPI `deprecated: true` with globally unique operation ids. `contracts/api-routes.extracted.json` is now emitted from the live router for the family gate, the admin route manifest maps canonical user/admin rows plus their aliases, and the frontend calls only canonical paths. The old `X-Profile-Id` exemption now also covers `/api/v1/ai/admin`, so canonical and alias admin routes behave identically.
- **Persona follow-ups: skill-version pins and admin draft preview (plan 87a).** `GET /ai/skill-packs` now returns a typed `SkillPackOut` with the immutable version UUID, number, key/title, status, scope and whether it is the current published version for its key; bank/system rows and the caller's own published user packs are listed with ownership parity, while non-chat task resolution is unchanged. The persona editor groups versions per skill key, lets a default follow the latest published version or pin a specific UUID, shows the version number/current state, and blocks a stale pin with a typed `skillsStale` error (the server still answers `skill_unavailable`). `POST /ai/admin/personas/{id}/preview` renders a stored draft version or an unsaved prompt through the restricted renderer and code allowlist, returns the rendered layer/token estimate/unknown-variable/fallback shape, is admin-gated with hidden-404 for foreign/user rows, never persists, rejects unknown/malicious tokens with a typed 422, and writes no prompt text to audit or logs. The admin editor preview now calls that endpoint. OpenAPI, `frontend/src/types/api.gen.ts` and the admin route manifest are regenerated.
- **Persona settings, editor and the instance admin surface (plan 87a T5).** Settings gains `/settings/personas` (personal) and `/settings/personas-admin` (admin, hidden for non-admins) under the AI & tools rail group, with list pages built on the shared `AdminResourceTable` (search, scope/default/status badges, empty/loading/error/retry) and a full-page editor over the shared `AdminResourceEditor`. The editor covers name/description/icon/accent, the restricted `TemplatePromptField` with the career variable allowlist (unknown token/over-cap block save), reply and source language, read-only generation bounds, the `ToolAccessMatrix` adapter with always-on `load_skill`, skill-pack activations, localized name/description/notes with authored/machine and needs-review badges, a sample-value preview, version history/diff, and admin publish (diff hash + change note), archive, duplicate, delete, default and lock controls. Unsaved work is guarded by `beforeunload`, Cmd/Ctrl+S and a discard confirmation; a failed save keeps the draft. The admin routes are mapped into `contracts/admin-routes.source.json`/`admin-routes.json` under `tools.personas`; `adminSurface.test.ts` now pins the route/permission/audit/confirmation declaration and `settingsMap.test.ts` pins both persona tabs. The instance Surface blocks destructive actions with a typed-name confirmation, and every admin mutation is audited server-side. Public i18n keys land in all six locales (names/descriptions remain data, never `t()`).
- **Persona chat integration and API (plan 87a T3).** The chat turn now resolves one persona snapshot at `retrieve`, composes the persona-aware system prompt for the agent round and synthesis, binds only the resolved tool set, passes the frozen skills into `load_skill`, and records persona id/version/locale/prompt hash/skill versions/bound tools/tool-policy hash/model on every generation and assistant message. Session pin/switch (`POST /chat/sessions/{id}/persona`) applies from the next message, blocks on pending HITL (409 `pending_hitl`) and tombstones (409 `persona_unavailable`), and hides foreign sessions (404); regenerate reuses the original turn's version/locale/frozen snapshot even after a switch. The §9.1 user routes and §9.2 admin routes (bootstrap/list/create/get/patch/delete/duplicate/locales/tools/skills/preview/defaults; admin list/create/get/patch/publish/archive/versions/diff/restore/defaults/lock) land with hidden-404, typed 403/409/422 codes, and audit rows in the same transaction for admin mutations (injected audit failure rolls back). The engine is server-assigned (`restricted`); a client `jinja_sandboxed` is 422 `engine_not_assignable` and every write runs the T2 authoring guard. Always-on infrastructure (`load_skill`) is subtracted from the capability comparison, so a full product tool set plus an `available` skill keeps the byte-identical full-set prompt version. A denied turn emits one bounded summary audit row (count + capped keys), regenerate blocks a tombstoned turn persona with 409 `persona_unavailable` instead of silently switching, non-owner detail serializes only published versions, and malformed generation bounds are 422 `invalid_generation_config`. OpenAPI and `frontend/src/types/api.gen.ts` are regenerated.
- **Persona service: resolution, restricted renderer, composition, tool policy and audit.** T2 adds the `app/ai/personas` service: user → system → built-in default resolution (locked system defaults win, one default per scope), immutable version/locale selection with same-persona last-good fallback, a per-turn frozen snapshot and request-scoped cache, the vendored restricted `{{variable}}` renderer (no Jinja import, size/substitution caps, engine escalation rejected), ordered prompt composition (task pack ⊕ persona overlay ⊕ always/catalog skills ⊕ language ⊕ runtime) whose capability prose stays byte-identical when the bound set equals the full chat ceiling (only proper subsets generate the section and record the subset-only re-bless; the default and full-set `CHAT` prompt version stays v14), and the registry/entitlement intersection. `load_skill` is the only new internal tool; deterministic pre-LLM tools and the executor both re-check the frozen bound set, destructive tools stay HITL, and turn selection/denial/fallback audit rows land in the caller's transaction with ids/hashes only. The feature flag is off, so today's composition and golden evals are unchanged.
- **Persona schema and built-in personas.** Migrations 0027/0028 add the scoped persona tables (identities, immutable versions, locale variants, tool intent, skill defaults, per-scope defaults), the conversation pin and turn-attribution columns, and the skill-pack scope/activation extension, then seed three system personas (General guide, Interview coach, CV editor) with a system default. The feature flag is off, so prompt composition and `resolve_pack` are unchanged; the seed is idempotent by `seed_key` and never overwrites an admin-edited row.
- **Admin user mutations are transactional and audited.** The auth kit is pinned to the plan-88b admin-trust merge (transactional user-admin audit, active-admin guard, step-up seam, SQLite write lock) with career's session-device-facts main line. Role/activation changes, admin password resets and force-logout now write the user-store change, `token_version` bump and the required audit row in one transaction; an audit failure rolls the mutation back, and concurrent mutual demotions leave at least one active admin. Career initially installed `step_up_mode="delta"` (dated ADR-0082 delta); plan 89 replaces it with the password mechanism above.
- **Admin AI and tool changes now write an audit row.** Provider/model/task configuration, the tools catalog grants, web-search providers, MCP server/token changes, the GitHub web-tool token and AI budgets land in the append-only audit trail in the same transaction as the mutation; if the audit write fails the change is rolled back. Bulk job requeue writes a durable pre-write row plus a success row for reconciliation. Every audit read surface writes one debounced `audit.read` row, exports carry `X-Audit-Total`, CSV formulas are neutralized after leading whitespace/control characters, and exported error text is credential-redacted.
- **The admin surface is declared and route-checked against the family contract.** `contracts/admin-surface.json` vendors the ADR-0082/plan-88 canonical byte-identically, `contracts/admin-routes.source.json` is the product-owned extraction from the real FastAPI route table, and `contracts/admin-routes.json` is generated from it (deterministic, `--check`-guarded). The new `frontend/src/tests/adminSurface.test.ts` proves every declared route maps to a resource or an owned `manual_review`, every career admin UI route is covered, and no undeclared `/admin` route ships. Routes not yet expressible under a declared resource (MCP, web-search, budgets, pricing, retrieval, extensions, mappings, i18n and the wider taxonomy/company surfaces) are recorded as owned `manual_review` debt for phase 4, not omitted.

## [v0.22.0-rc.6] - 2026-12-09

### Fixed

- **Desktop popups no longer collapse on Linux.** The shared PanelModal body used a zero flex basis inside the content-sized dialog; WebKit (the pywebview shell) collapsed it to 0px, so every popup showed only its header and footer — the CV Studio item drawer included. assistant-ui 0.96.1 uses an auto basis, so tall dialogs cap at 90vh and scroll while short ones shrink-wrap; Chromium layout is unchanged.

## [v0.22.0-rc.5] - 2026-12-09

### Fixed

- **A prerelease upgrade now compares correctly.** The bootstrap's version check ordered two release candidates of the same line with a prefix test, so `--ref v0.22.0-rc.4` on a v0.22.0-rc.1 install read the target as *older* ("ahead of the latest stable") and upgraded nothing. Prerelease identifiers now compare field by field (`rc.4` > `rc.1`, `rc.10` > `rc.9`), and an explicit `--ref` or exact-tag run reports the *requested release* rather than "latest stable".

## [v0.22.0-rc.4] - 2026-12-09

### Added

- **Sessions now show device facts.** The family auth kit is pinned to the session-facts commit: the device list carries IP, user agent and last-seen, supports signing out every other device, and refuses to delete the last admin.
- **A read-only user-profile envelope is available at `GET /api/v1/me/profile`.** It projects the account identity and the user's Default profile (name, headline, timezone, links) onto the family user-profile contract; the rich profile editor and account settings remain the write surfaces.
- **The notifications inbox has its own page.** The bell now links to `/notifications`, which lists persisted notifications, marks all read, dismisses rows and follows app links; preferences stay at `/settings/notifications`. The account menu uses the inbox route.
- **Login and registration now use the shared AuthShell.** The sign-in surface carries the Career Assistant mark, interface-language selection, a link back to Neuronection, the app version and a small footer. The sign-in language selector previews the UI; after login the saved account preference, then the admin default, then English wins.
- **The account menu carries the standard entries.** Profile, Settings, Notifications and About join the language switch, release notes and sign-out.
- **Settings → General is the default settings landing.** Interface language
  moved from Account to General and now has a single owner (`localeStore`); the
  account menu is the only quick language switch, and the standalone header
  picker is gone. Account keeps identity, sessions, security, data and delete.

### Changed

- **CV Studio convergence pass.** The item drawer now caps bullets at the
  opening section's real print cap (default 8) and says "Up to N bullets print
  on this CV"; a conflict offers **Keep editing** in the page banner and the
  drawer, adopts the server's CAS token while keeping local edits, shows the
  server title/time, and Retry recomputes the pending patch. Skill names are
  clickable 44px labels, a pinned summary shows **A saved version controls this
  summary** with a **Detach** action, version-owned fields ask before
  detaching, a Context group toggle is one `PUT /context` write (pins survive),
  empty items sections explain how to include them, and mobile item actions
  wrap as one right-aligned cluster. Per-CV basics remain profile-owned. The
  Design tab's photo section heading resolves to its label instead of a
  catalogue-object error.

- **CV Studio docs are split into an overview, editing and precedence.** The
  user guide now has [Editing a CV](docs/user/cv-builder-editing.md) and
  [Context and precedence](docs/user/cv-context-and-precedence.md), the
  developer guide has [CV builder](docs/dev/cv-builder.md), and the variants
  and templates pages link into them. The docs state the real limits: the
  canvas is a sandboxed preview with no row highlight, a new blank CV has no
  default starter skeleton yet, and a saved version is content-read-only in
  Context while keeping its explicit Use/unpin star.
- **CV Studio recovery and discoverability.** A stale CSRF cookie now
  recovers once through the desktop exchange or refresh rotation, and an
  unrecoverable auth failure clears only app auth artifacts (never user data,
  preferences or the profile id). New CVs always open in scratch mode; the
  Sections tab suggests missing profile sections and uses compact 32px card
  actions with a 44px hit area; the Design tab is one visual template control;
  heading-icon, date-format, item-source and skills-display selects show
  glyphs/samples; the Add Experience skills list scrolls inside its popover.
- **CV Studio edits in one place.** Each section card now lists the items it
  prints with drag/keyboard ordering, "Remove from this CV", and one Edit
  action that opens a single item drawer (title, org, dates, description,
  bullets) with per-field Profile / This CV / Saved version badges, per-field
  "Use profile text", an explicit profile-edit warning, and "Save as reusable
  version". Editing a pinned item detaches a CV-local copy and leaves the saved
  version untouched. The Skills section is the single place to include and
  order skills, with undo and the 40-item split hint. Saves echo the raw
  `updated_at`, show "Not saved — Retry", and a stale-tab save shows the
  conflict banner instead of losing the local edits. The canvas states that the
  preview is print-exact and editing happens in the list.

- **An unset profile timezone now stays unset.** New profiles no longer default to `"UTC"`; the profile editor shows "Not set" and prompts for an IANA zone. Schedules and quiet hours compute in UTC until the user chooses, and a stored `"UTC"` is left untouched because an old default cannot be told apart from a deliberate choice.

- **The account-menu language rows show the English name and a complete accessible name.** The family language label contract now renders the faint secondary line and `English — native` name; the visible label stays flag + native.

- **CV Studio has one truthful content contract.** The preview and every
  export (PDF/DOCX/Markdown/ATS) now share one projection — section order
  (including sidebar reading order), `show_*` switches (item links, synth
  source labels), date formats, grouped skills display and bullet caps can no
  longer drift between what you see and what you download. Item bullets cap
  per section (`max_bullets`, default 8) and the editor reports the rest.
- **CV bullet edits are CV-local.** Saving bullets writes a typed
  per-CV `achievements` override instead of a pinned bullets variant; the
  profile item never changes and a pinned version still wins per field.
- **Highlights list only explicitly selected variants.** The automatic
  all-candidates listing is gone until the Wave-2 UX defines it; choose the
  variants in the section's `selected` list.
- **Restore reproduces the saved document.** Versions now carry the full
  working content and context (text, order, pins, template), not only the
  rendered blocks; a one-time migration folds existing versions, and a
  second one-way cleanup strips pre-gate override keys/caps from stored CV
  state.
- **Context edits never erase variant stars.** `PUT /cv/{id}/context` and
  `PATCH /cv/{id}` preserve pins, and a new per-item endpoint handles
  include/exclude transitions without rewriting the whole selection.
- **CV saves support compare-and-swap.** `PATCH /cv/{id}` accepts
  `expected_updated_at`; a stale token answers 409 with the current document.
  Preview/status reads no longer stamp variant `last_used_at` — compile and
  export do.

## [v0.22.0-rc.2] - 2026-12-06

### Changed

- **Release tags are created by CI after the release PR merges.** The new
  `Tag release` workflow tags the squash-merged `main` commit and starts the
  release pipeline, so a tag can no longer point at a pre-merge branch commit
  or stay unpushed.

### Fixed

- **Exact-tag installs install the tag they name.** The
  `career-bootstrap-v<tag>.sh` asset now carries its release in the script
  (`REF_DEFAULT`), so `curl … /install/career/v0.22.0-rc.2.sh | bash` installs
  v0.22.0-rc.2 instead of falling back to the latest stable — a piped script
  has no filename for the old heuristic to read. The stable alias still
  resolves the latest stable release.

## [v0.22.0-rc.1] - 2026-12-06

### Added

- **Seed-pack manifests may declare a role.** `catalog`, `supplement` or
  `overlay`; absent means `catalog`, matching the family manifest contract
  (plan 80 P1.6).

### Changed

- **Pack notices travel inside the imported archive.** The extension source
  archive now admits `NOTICE*`/`LICENSE*` and `notices/**` entries, so a
  pack's pinned third-party notices stay with the content. The extension
  contract's hostile fixtures now use synthetic sentinel paths instead of
  real system files.

## [v0.21.1] - 2026-12-03

### Fixed

- **Piped one-line upgrades no longer stop after the pre-upgrade backup.** The installer runs the backup with `/dev/null` stdin, so a Docker Compose exec cannot consume the rest of the `curl | bash` script; the upgrade now continues through extraction, update, migrations and health.

## [v0.21.0] - 2026-12-03

### Internal

- **The reference banks are published as the `neuronection-reference-banks`
  seed pack.** The official seeds repository carries the eight assessment
  questions, the two batteries, the ten CV layouts, the metric registry with
  its RIASEC category anchors, and the skill-pack instructions as one
  versioned pack (six formats, digest-pinned). The app's bundled bank JSON,
  the four code seeders and the fresh-install stamping pass are deleted in
  this release; every test, dev/demo/e2e seed and a fresh instance now get the
  banks from the released pack through the normal upload → approve → apply
  lane.

### Added

- **Restore places the archived env, and upgrades share one lock.** `restore.sh --with-env` writes `docker/.env.restored` (mode 600, key-level diff, never over the live file) and decrypts `.age` archives. One `<install>.installer.lock` now serialises install/update/backup/restore. Releases attach to a draft and publish only after the N-1 smoke; `latest` never moves backwards.

- **Upgrades swap a staged tree and keep a rollback.** The bundle extracts into
  `<install>.new`, carries over `.env`, the compose override, certificates and
  backups, swaps only after verification, and keeps the previous tree at
  `<install>.old` (`--rollback`). Install state and new snapshots use XDG paths
  (`~/.local/state/...` and `~/.local/share/...`).

- **Upgrades persist the image pin only after the new stack is healthy.** A failed pull,
  compose start or health check leaves `docker/.env` on the previous pin and prints the
  rollback. TLS/customisation now goes in `docker/docker-compose.override.yml` (copy the
  shipped `docker-compose.override.example.yml`), which upgrades never replace.

- **Updating a self-hosted instance is the same command.** Re-running the
  install one-liner now shows the installed and latest releases, offers the
  upgrade (default No), backs up first, and keeps the previous image pin for
  rollback; `--upgrade` performs it non-interactively. With no terminal it
  prints the command instead of prompting, and re-running an up-to-date
  install still just repairs it. The sidebar update badge now explains how to
  update and offers the command to copy.

- **The pre-upgrade snapshot includes the environment file.** `docker/.env`
  (mode 600) is archived with the database and uploads, so a rollback keeps the
  data keys and the DB password. It is local and unencrypted by default; set
  `BACKUP_AGE_RECIPIENT` to encrypt it, and note that an off-host destination
  requires encryption.

- **One language switcher in the header and settings, plus first-visit
  detection.** The header and Account → Appearance now use the shared family
  `Combobox` (flag + native name, English as the faint second line) with
  accessible names from the language catalog; the header control hides on the
  narrowest screens. An explicit choice still persists, while a first visit
  walks the browser's language (`navigator.languages`/`navigator.language`)
  through the BCP-47 chain (`zh-Hans-CN` → `zh-Hans`, `de-AT` → `de`), maps
  `zh-TW`/`zh-HK`/`zh-Hant` to Simplified Chinese (H14), and falls back to
  English.

- **Notification emails follow your language.** Follow-ups, alerts, digests,
  verification messages and the settings test email now resolve
  `users.locale`; Spanish, French and Simplified Chinese copy ships with a
  formal register (usted/vous/您), with English as the fallback for unknown
  or untranslated tags.

- **Spanish, French and Simplified Chinese join the interface languages.**
  The locale normalizer matches the longest shipped tag, so `zh-Hans` keeps
  its script (dates and numbers stay Chinese) while `de-AT` still falls back
  to `de`. Completeness is CLDR-aware (`es`/`fr` carry `_many`; `zh-Hans`
  carries `_other` only), and a mechanical zh-Hans gate rejects Traditional
  characters, mixed 您/你 register, placeholder drift and untranslated
  strings. All three catalogs ship complete (Spanish 6,730 keys; French
  6,730; Simplified Chinese 6,566). Server-composed email copy remains
  English-only and is documented as a known gap.

- **Skill packs now arrive as data and go live only when an admin publishes
  them.** A pack apply stores each instruction version as a draft, so an
  official-install or version apply never changes what a model reads; the
  provider hub shows the full instruction preview and content hash, and an
  explicit publish makes the draft visible and retires the same-key
  predecessor. Revoking a version restores the previous version's published
  pack, and the last published version of a key cannot be retired. A key
  dropped from a pack is reported as a plan warning instead of being retired
  automatically.

### Fixed

- **Date-only labels follow the selected language.** Applications, job radar
  and notification dates now go through the shared `formatDay` /
  `formatAbsolute` helpers instead of the browser default, so a `zh-Hans`
  date reads `2026年9月15日` rather than `Sep 15, 2026`; offer deadlines use
  the same localized short-month form.

- **The SQLite CI lane no longer hides a leaked subprocess transport.** The
  managed stdio MCP client kept its server process alive after each call
  (the SDK transport defaults to `keep_alive=True`, while the app builds one
  client per call), so the child and its asyncio transport were only reaped
  by the garbage collector — sometimes after the session event loop closed,
  printing `PytestUnraisableExceptionWarning` / `RuntimeError: Event loop is
  closed` over a green run. Per-call stdio transports now close with their
  session, and the bounded git spawners reap and close through
  `app/core/subprocess.communicate_and_reap`; the MCP bridge closes the
  external transport it used to discard; the cached Playwright driver is
  stopped on each test's loop; the sandbox closes its stdin after reaping.
  The **spawner tests** now run with
  `-W error::pytest.PytestUnraisableExceptionWarning`, so a regression in a
  known spawner fails the lane. The full lane keeps the warning visible but
  non-fatal while one order-dependent transport at `tests/test_cv_polish`
  remains unidentified (`docs/dev/testing.md`, residual 1) — reported, not
  hidden.

- **A family chip's count now matches the results it yields.** The catalogue
  family facet counted jobs by their exact `family_id` while the family filter
  includes the whole subtree, so a parent chip could read 0 while its children
  had jobs — and the old local chip disabled a 0 value, so the drill-down
  disappeared. The count now uses the same predicate as the filter (#54).
- **Filter rails stop inventing counts.** When a page of companies is too large
  for facet counts, the rail says so and keeps every selected filter removable;
  the explanation sits above its section, so it stays on screen with the
  section collapsed. After a failed refetch the counts are cleared and the
  sheet returns to `Done` instead of describing a query that did not run.
  `/postings` shows a localized error instead of the raw exception, and
  `/catalog` no longer keeps stale data silently (#53, #55).


### Changed

- **The filter badge counts facets, not searches or settings.** Every rail
  (`/postings`, `/catalog`, `/companies`, `/autopilot`, `/rankings`) and the
  preset bar now share one rule through `activeFilterCount`
  (`lib/filterFacets.ts`): one per included value, one per excluded value, one
  per bound or boolean filter. The text query, the `basis` population mode,
  `skill_mode`/skill expansion, the sort, the view and the page no longer
  move the badge — a typed query or "all postings" reads **0** where it read
  **1**, and one skill in `any` mode reads **1** where it read **2**.
  Include+exclude of the same value is two, one per value. Mode and search
  chips stay removable in the applied row, so the chip count can exceed the
  badge. Saving a preset is still offered for a query-only view (its gate is
  "no facet and no query"), and **a section header never shows an
  active-value count**: career has no axis totals, so the active dot carries
  the state and the rail header carries the number. Two layout notes are now
  recorded rather than implicit: a collapsed `FilterSection` stays mounted
  (hidden, not unmounted) and Rankings keeps its inline rail on purpose (its
  rail is the score-distribution panel, not a filter sheet).

- **The companies header says how many it shows, not how many exist.** The
  `/companies` payload (`CompaniesOut`) carries rows and facets but **no
  total**, so the header prints the localized **`N shown`** instead of
  presenting the page size as `N companies`. A surface whose payload carries a
  real total says `showing N of M`.
- **The remaining reference banks ship only as the `neuronection-reference-banks`
  pack.** The bundled assessment, CV-template, metric and skill-pack JSON, the
  code seeders and the boot stamping pass are gone; a fresh instance's
  assessment, CV gallery, metric/rankings surfaces and provider hub start
  empty and show a bank-specific notice with a Data providers action
  (`bootstrap.reference_banks`). The official one-click catalog load installs
  the reference-banks tile first, dev/demo/e2e seeders install both pinned
  fixture packs, and skill packs still apply as drafts until an admin
  publishes them.

- **The metric vocabulary is reference data, not code.** Dimensions and the
  interest-category → Holland-letter anchors arrive through the seed-pack lane;
  a single in-process registry serves both and refreshes after every pack
  apply. Before the reference banks are installed, profile saves and
  assessment completion still succeed but skip metric writes, and a manual
  metric recompute answers `METRIC_BANK_NOT_LOADED` (409) instead of inventing
  values. A catalog pack that carries interest tags is refused until the
  anchor bank is installed, and an anchor still used by an active interest tag
  cannot be retired. The one-click official catalog install installs the
  reference-banks tile first.

- **Every filter surface now uses the shared filter module.** The rail, its
  sections, the tri-state value chips and the applied-filter row render
  `FilterRail` / `FilterSection` / `FacetChip variant="inline"` /
  `FilterPills` from `@neuronection/assistant-ui@0.93.0`; the local
  `FilterRail`, `Section`, `TriStateChips`, `ActiveFilterChips` and
  `FilterChips` components are gone. The rail layout is explicit
  (`band==='wide'` → `rail`, otherwise `compact`, the compact form using the
  library `PanelModal`), active sections are allowed to stay collapsed,
  exclude is reachable from the keyboard and the per-row menu (right-click is
  no longer the only path), a zero-count value stays selectable, a selected
  value missing from the option list still renders as a removable chip with
  no count, and section headers no longer put an active-value count in a
  facet-count slot. The three URL encodings (csv, repeated keys via
  `getAll`, `skills=key:level`) and every `parseFilters` allowlist are
  unchanged; `lib/filterFacets.ts` is the only translation layer.

- **The compact filter sheet shows a real total again, and never a stale
  facet count.** `@neuronection/assistant-ui@0.93.0` lets a host `footer`
  receive the sheet's `close`, so `/postings` and `/catalog` render the
  localized `Show N jobs` from their real result total; it closes the sheet
  through the library callback and returns focus to the trigger, while
  `/companies` and `/autopilot` (no total) keep the library `Done`. Facets
  now carry `countsState`: while a facet fetch is in flight the chip
  withholds every number and sets `aria-busy`, and a failed refetch withholds
  them too. The include-only plain-click cycle (include → clear) is fixed at
  the source, so career's `triStateMode` intent rewrite is gone.

- **CV templates can now be installed from a seed pack.** The `cv_templates`
  bank format creates a published row per immutable `(key, version)`, adopts
  fresh-install rows without duplicating them, retires removed versions
  instead of deleting them, and refuses a changed body at an already-applied
  version as a conflict. Retired versions leave the template picker while
  existing CVs keep rendering the template they reference; the CV Studio and
  assessment empty states now point to the Data providers seed-pack lane.

- **Assessment questions can now be installed from a seed pack.** The
  `assessment_questions` bank format upserts by stored `seed_key` (options,
  audience stages and time split included), adopts fresh-install rows without
  duplicating them, and retires removed questions instead of deleting them so
  completed runs keep their clones and answers. Battery templates still
  upsert by `(key, version)`, and a published version is immutable: a content
  change under the same version is refused as a conflict instead of
  overwriting it. Starting an assessment run before the question bank is
  applied now answers 409 naming the `neuronection-reference-banks` pack, and
  a bank phase with no eligible question is skipped with a typed notice.

- **The remaining seed banks now carry a stored pack identity.** Assessment
  questions and templates, CV templates, metric dimensions and skill packs
  gain a nullable `seed_key` (unique where present), metric dimensions gain a
  published/retired status, and a new `metric_category_anchors` table turns
  the interest-category → RIASEC map into data. This is lane groundwork — the
  banks still ship as seed data until their pack formats land, so no
  user-facing surface changes yet.

- **The chip filter row uses the shared filter module.** The include/exclude
  chip row and the applied-filter pills now render through
  `@neuronection/assistant-ui` (`FacetChip`'s inline variant and
  `FilterPills`), so keyboard handling, screen-reader semantics and styling
  match the other Neuronection apps. The tri-state include/exclude logic stays
  app-side and no call site changed; `@neuronection/assistant-ui` moves to
  `^0.91.1` here and to `^0.93.0` with the rail adoption described above.
- **Filter counts are shown only when the payload has one.** Company facets
  now carry `truncated` (the industry/location lists were cut) and are
  omitted (`facets: null`) for a full page of companies, whose counts could
  only describe an unknown slice; the company, autopilot, Explore source and
  catalog family chips no longer substitute a page-scoped or unfiltered
  number, and a filter sheet without a total says `Done` instead of a page
  size.

### Changed

- **The app ships no catalog at all — not even as seed data.** The curated
  job catalog and taxonomy now live only in the reviewed seed pack: the
  bundled JSON and its boot/lazy seeders are gone, the desktop `seed` mode
  and the demo/e2e seeders install the pinned pack through the normal
  upload → approve → apply lane, and the one-shot `migrate` registers the
  official tiles (serve never fetches). A fresh catalog page shows an
  explicit empty state with a one-click **Load the official catalog**
  (sync → approve → apply → enable) for admins; other catalog-fed surfaces
  carry the same "not loaded yet" note, and students are told to ask their
  administrator.

### Added

- **The official repository now offers the job catalog as a pack.** The
  `neuronection-job-catalog` pack (job families, occupations, typed relations,
  starter paths, skills and interests, at `v2026.11.25.3`) appears as a
  disabled official tile next to the Greece and remote-board packs, so an
  empty instance can load the curated catalog in one reviewed apply instead
  of it being bundled with the app.

- **Provider detail shows what each pack owns — including the catalog.** The
  admin provider view now reports per-entity catalog counts (job families,
  jobs, relations, career paths, skills and interests) and flags retired rows
  and rows an admin edited directly, through a new **Catalog** tab. Plan
  previews also label the `delete` action used for pack-owned relation edges.

- **Data providers — versioned seed packs, with review before apply.** Tools →
  Sources → Data providers now manages where job-source presets and endpoint
  hints come from: the official Neuronection repository (Greece ATS and
  worldwide remote boards, each as its own provider), any public Git
  repository or index — one provider per pack, with a one-step repository
  import that discovers every pack — or an uploaded pack. **No catalog ships
  with the app**: a fresh instance starts empty and every listing comes from a
  pack you add. Each fetched pack is an immutable, content-addressed
  version; you preview its plan, approve the exact digest, then apply it.
  Equal-priority providers that disagree are refused as a whole, retirement
  keeps sources you already created, and per-item switches decide what the
  preset gallery offers. On `/radar`, follow or unfollow providers, narrow
  to selected providers and hide individual sources — a hidden source stays
  out of Explore, radar, digests, saved-search runs, RSS and chat. A migrated legacy catalog lands as an approved
  provider at priority 90, and the old `/admin/postings/sources/catalogs`
  import surface is retired.

### Fixed

- **Filter matches are exact, exclusions keep "not recorded" rows, and
  company facets describe the companies they counted.** The catalog's
  schedule/environment axes match whole JSON-array elements (PostgreSQL
  `@>`, SQLite `json_each`) instead of a `LIKE '%"value"%'` pattern, so
  `on_call` no longer selects `on-call`, `on call` or `onxcall` and `%`
  no longer selects every row with any array; the facet counts use the same
  match. `source_exclude` now uses the NULL-safe rule every other scalar
  exclude uses. The company industry facet now looks profiles up by
  organization id (it was keyed by id but queried by key, so it was always
  empty).
- **A lost pack archive no longer breaks a provider preview.** If a stored
  pack archive is missing (a restored database, a moved profile or a
  restored backup), syncing the provider again re-stores the archive for the
  same digest instead of reporting a no-op, and the plan preview returns the
  typed reason instead of a server error. In desktop dev the seed bootstrap
  and the API server now share the profile's object store, so archives are
  no longer written into two different roots.
- **The Add source dialog keeps its size** while you switch the
  All / ATS / remote filters: the pack grid now scrolls inside a stable
  area instead of resizing the popup on every tab change.
- **The app no longer ships a preset catalog.** The bundled pack, its boot
  provider and the frontend's hardcoded 20-preset floor are gone; migration
  `0020` removes the boot-created provider and its rows from existing
  databases. Presets now come only from applied packs (uploaded zip, Git,
  index or the official repository), and an applied pack's presets start
  enabled with per-item overrides.

### Internal

- **Data-provider foundation.** The schema, parser, content-addressed pack
  store, pack-only archive extractor and authoring CLI for admin-managed
  seed providers landed, plus the sync lane (public HTTPS git and static
  `seed-repo.json` index transports, per-source locks, immutable pending
  versions with a run ledger and admin notifications) and the
  approval/apply lane (approve/reject/revoke, a priority-aware planner with
  typed conflicts, one-transaction applies, retirement and provenance).
  The admin provider API (CRUD, discovery, sync/upload, versions,
  plan/apply, items) and the signed-in read view are available; the
  legacy admin imports fold into approved providers at priority 90, and boot
  registers the disabled official tiles only (no catalog content). No
  user-facing screen uses them yet.

### Internal

- **Job-catalog pack formats.** The seed lane parses and applies the
  job-catalog/taxonomy pack formats (families, job types v2, relations,
  career paths, skills, interest tags). `0021` adds stored `seed_key`
  identity with first-apply adoption, catalog packs require the
  official/operator trust tier, removed rows retire (or delete pack-owned
  edges), re-added rows restore, and manifest `replaces` takes the family
  contract's bare key bodies. The plan now surfaces `replaces` renames,
  unresolved/ambiguous replacements and occupied admin links as warnings, and
  a direct admin edit of a pack-owned row is protected from the next apply
  (`user_modified`).

## [v0.20.0] - 2026-11-24

### Added

- **A production instance can enable a feeder for extension bundles.** With
  `CAREER_EXTENSION_ALLOW_FEEDER_IMPORTS=1` on the `app` service (compose
  `environment:`; the defaults are off and `CAREER_EXTENSION_MOUNTED_ROOTS`
  takes a JSON list), an admin can import a bundle zip — or a folder mounted
  into the container (**Install from Git → Mounted folder**) — instead of
  hosting a git repo. Installs stay
  consent-gated, digest-pinned and disabled until enabled, and nothing
  auto-applies. A zip may no longer ship its own `.venv`: staging strips it and
  the managed spawn runs the host interpreter. The compose stacks also forward
  `CAREER_CONNECTOR_PLUGINS_ALLOWLIST` (default empty), so an MCP bundle can be
  enabled on a self-hosted instance; without it the install succeeded but the
  enable step answered "the mcp connector is not allowlisted".
- **A verified ATS catalog imports in one click.** Tools → Sources →
  Preset catalogs offers **Neuronection verified — Greece** — 17 Greek
  employer tenants on direct Recruitee, Teamtailor and Workable feeds —
  as a preselected operator catalog tile. The click prefills the
  canonical URL and `operator` tier, fetches the document in your
  browser and stores the validated result; the tile and the catalog row
  then show the stored revision and content hash, and **Refresh**
  re-checks the same document without creating sources.

### Changed

- **Chat got the Airy refresh.** Assistant replies now read as prose beside a
  small identity orb while your messages keep a soft tinted bubble; the
  composer floats as an elevated card with a gradient send control, the empty
  state is a glowing welcome hero with suggestion cards, and the page carries
  one whisper of the AI accent. Action rows stay on-screen at every width
  (including touch, where they are always visible). The unconfigured dictation
  state is now a quiet muted mic whose popover explains how to assign a
  speech-to-text model — no persistent notice competes with the draft.
- **The extension import surface only offers what the deployment allows.**
  A production boot no longer shows **Import bundle (.zip)**, and the
  add-source dialog skips the local-folder option: both are dev/test-only,
  so the surface asks the new `GET /api/v1/admin/extensions/capabilities`
  instead of letting the controls answer `path-denied`.

### Fixed

- **Extension installs and the auth-kit keys now survive a container
  recreate.** The app's data dir (`career_data`: content-addressed installs,
  retrieval data, the datastore marker) and config dir (`career_config`: the
  key file) are named volumes at their existing paths — no `content_path`
  moves — and the image pins uid `1000` so the volumes initialize as the app
  user. The object-storage overlay keeps both (`!override` drops only uploads),
  where `!reset []` would have stripped them silently.
- **Extension sources work in the Docker image.** The serving image now
  ships the `git` CLI the import layer shells out to (the build layered a
  transient copy only for dependency sync and purged it), so an https git
  source can be added, synced and installed in a compose deployment instead
  of failing at fetch. A host still without git answers a typed `not-ready`
  naming the remedy instead of a 500 — for git sources and zip staging
  alike (a zip is staged as a synthetic git checkout, so the capabilities
  probe stops offering it there too).

## [v0.19.0] - 2026-11-22

### Changed

- **AI setup now ends on task assignments.** The setup wizard asks for the
  provider, then the defaults, then — only if no default could be set — for
  models, and its primary action opens the same scope's Tasks tab. The
  wizard binds capability defaults only (including the single decision
  default); per-task overrides (specialist tasks and decision kinds) are a
  collapsed **Advanced** disclosure on the Tasks tab for both personal and
  instance scope.
- **The assistant opens as the floating launcher by default.** The side
  panel is now an explicit choice from the view switcher and is remembered
  once you pick it; no page opens with a docked chat panel taking width. A
  previously chosen docked mode is respected.
- **AI Configuration is split by scope.** `/settings/ai` is **My AI
  Configuration** (personal providers, models and assignments) and
  `/settings/ai-admin` is **Instance AI Configuration** (admin-only, shared
  by every user). Setup opened from a page is pinned to that page's scope,
  and the personal Tasks tab shows an inherited instance assignment instead
  of "unassigned".

### Fixed

- **The "Dictation unavailable" notice no longer squeezes the composer.**
  It renders as a full-width, dismissible strip above the input row instead
  of a prose row inside the toolbar; the input keeps a minimum width at
  narrow panel sizes. The notice stays dismissed per user until speech-to-text
  is configured again.

## [0.18.3] - 2026-11-20

### Changed

- **Per-app cookie names (auth-kit 0.7):** session cookies are now
  `career_access` / `career_refresh` / `career_csrf` (previously the
  shared family `nx_*` names). Cookies are scoped by hostname — ports
  are ignored — so co-located Neuronection apps on one host no longer
  shadow each other's sessions or CSRF jars. **You are logged out once
  on upgrade**; stale `nx_*` cookies are cleared automatically on your
  first request.

### Changed (installer)

- **Default port is now 8092** (was 80) — the per-product family default
  (health 8090 / study 8091 / career 8092), so several Neuronection apps
  coexist on one host with no flags. Existing installs keep their
  persisted port; an install whose `docker/.env` predates persisted
  ports stays on 80 with a loud note instead of silently moving.
- **`--public-url URL`** persists `CAREER_PUBLIC_URL` (drives Secure
  cookies, CORS and OAuth redirects; `http://` keeps LAN logins
  working). The summary now prints the configured public URL as the
  app URL when one is set.
- **`--bind ADDR`** (default `0.0.0.0`) publishes on a chosen interface
  — `127.0.0.1` when you front the app with your own reverse proxy.
- **`scripts/uninstall.sh`**: clean removal that keeps data by default
  (`--purge` deletes only this project's volumes; `--remove-dir`
  explicit; label-based teardown works without a readable `.env`).
- `backup.sh` and `restore.sh` gained `-h|--help` like the other
  scripts.

## [0.18.2] - 2026-11-20

### Fixed (installer)
- **Fresh installs generate a usable Fernet data key.** `CAREER_DATA_KEY` was
  generated with `secrets.token_urlsafe(32)` — 43 characters with the base64
  padding stripped — and the backend refused to boot with
  `CAREER_DATA_KEY must be usable Fernet material`. The installer now uses a
  dedicated stdlib Fernet generator (32 random bytes, urlsafe base64 with
  padding). An existing install with the invalid key should replace just that
  line in `docker/.env` before first boot; do not delete the env file, because
  the database roles are already initialized with its passwords.

## [0.18.1] - 2026-11-20

### Fixed (installer)
- **One-line installs survive GitHub's release asset redirect.** GitHub now
  serves `/releases/download/...` assets from
  `release-assets.githubusercontent.com`; the bootstrap host allowlist only
  accepted `github.com` and `objects.githubusercontent.com`, so a fresh
  install aborted before extracting anything. The allowlist now includes the
  new host, and the release bootstrap is rebuilt from this commit.

## [0.18.0] - 2026-11-20

### Added
- **Self-host installer and source-free release bundle (plan 69).** A fresh
  Docker host can install Career Assistant from the published release with
  `scripts/install.sh` or the generated one-line `scripts/bootstrap.sh`.
  `installer.json` is the product contract; the bundle carries
  `manifest.json` and `SHA256SUMS`, and `scripts/update.sh` provides the
  idempotent upgrade path. Install flags include `--no-pull`, `--no-wait`,
  `--auto-ports`, `--no-ports`, `--http-port`, `--env-only`, `--reset`,
  `--yes` and `--image-tag`. Release CI now publishes
  `career-compose-v0.18.0.tar.gz`, `career-bootstrap.sh` and
  `career-bootstrap-v0.18.0.sh`; `install-scripts.yml` and
  `release-smoke.yml` exercise the installer and the published assets.

## [0.17.3] - 2026-11-19

### Fixed
- **`scripts/backup.sh` exited 1 after a successful backup.** The final
  `[[ -z "$REMOTE" ]] && echo ...` evaluated false when an off-host
  destination was set, and `set -e` turned that into a failed execution even
  though the dump and upload succeeded. Use an `if/else` so the script
  returns 0.

## [0.17.2] - 2026-11-19

### Fixed
- **`scripts/backup.sh` could not run.** `COMPOSE` was a string and was
  invoked quoted, so the shell looked for a file literally named
  `docker compose -f ...` and the backup failed before the database dump.
  It is now an array (`"${COMPOSE[@]}"`), and `CAREER_COMPOSE_FILE`
  selects the compose file (default `docker/docker-compose.prod.yml`).
  Found by the AWS household row's live backup round-trip.


### Fixed (release CI)
- **Deterministic quiet-hours tests.** `NotificationService` gains an
  injectable `clock` (defaults to wall-clock UTC) and dispatch's
  quiet-hours guard reads it; the four quiet-hours tests (center, email
  digest flush, routing, desktop toast) pin "now" deep inside the window
  instead of racing the wall clock. The `00:00–23:59` window leaves
  23:59:00-24:00 awake, so a run inside that minute dispatched instead of
  suppressing (the SQLite lane's 23:59:35 UTC failure). No product
  behavior change.
- **Release-blocking CI repairs for the squashed snapshot.** The frontend
  wire types are regenerated for the `/ready` endpoint (contracts had
  drifted from `src/types/api.gen.ts`); the Docker CI smoke runs the
  one-shot `migrate` before `serve` (the image never migrates on boot,
  plan 64 §1.1); server provisioning enters Alembic through
  `app/local.py` (`run_provisioning_migrations`) to honor the family
  migrations-home wall (C3); the pinned connector-template fixture drops
  the `(ADR-0040 clause 21)` suffix to match the scrubbed SDK docs; the
  migration-truth test seeds a v2 proposal (`proposal_version: 2`) so the
  backfill survives migration 0014's v1-proposal retirement; and the
  SQLite skip allowlist documents the three postgres-lane-only migration
  tests.

### Added (deployment conformance)
- **One-shot `migrate` + `serve` entrypoint modes (plan 64 / ADR-0062 §3).**
  The compose stacks gain a one-shot `migrate` service that provisions as
  the owner role and exits; the app (`serve`) starts only after it
  completed successfully and never runs migrations or any DDL. Unknown
  entrypoint modes fail closed. Desktop (`python -m careerassistant`) keeps
  its local boot migrations, schedulers and SQLite checkpointer unchanged,
  and gains a server-only `python -m careerassistant migrate` mode (refuses
  SQLite).
- **Split owner/app DB credentials (ADR-0064).** Distinct
  `CAREER_DB_OWNER_PASSWORD` / `CAREER_DB_PASSWORD`; the owner DSN
  (`CAREER_MIGRATIONS_DATABASE_URL`) exists only in the migrate service,
  the app role is DML-only and the tri-state (legacy warns / split
  supported / broken refuses to boot) is enforced at boot. `migrate`
  provisions the app role + grants + default privileges, the `vector`
  extension, the LangGraph checkpoint schema and every known vector space,
  then re-grants and verifies the app role holds no schema `CREATE`. The
  prod/standalone `db` image is now `pgvector/pgvector:pg16` so semantic
  search provisions on self-host too.
- **`GET /ready` readiness probe** with hard checks only: boot complete,
  database reachable at this release's Alembic head, required object
  storage available — anything else is 503; soft signals never flip it.
  `/health` stays the liveness probe; both are exposed through the bundled
  nginx and the compose app healthcheck.
- **Backup ledger + off-host upload (ADR-0063).** New `backup_runs` table
  (migration 0016) written by `scripts/backup.sh` and the compose backup
  sidecar — one row per run (started/finished/status/bytes/checksum/
  destination/error-class). `scripts/backup.sh` now uploads off-host
  (`BACKUP_REMOTE`: `s3://`, azcopy blob URLs, any rclone target) with an
  optional `age` encryption hook (`BACKUP_AGE_RECIPIENT`). The restore
  procedure is documented as a drill with pass criteria
  (`docs/dev/restore-drill.md`): throwaway target first, re-grant, verify
  named counts and a known record.

### Changed (deployment conformance)
- **Cookie `Secure` derives from the public scheme** (plan 64 §1.6 /
  ADR-0062 §9): set `CAREER_PUBLIC_URL` (https → Secure, http → off so
  LAN/VPN login keeps working) or `CAREER_TLS=1`; an explicit
  `CAREER_COOKIE_SECURE` still overrides. The compose stacks pass the
  derivation inputs instead of a hard-coded value. The prod compose gains
  `x-logging` and an app healthcheck; `CAREER_TRUSTED_PROXY_COUNT` stays
  set in both stacks.

### Added (storage status)
- **Admins get a read-only Storage status card under Settings → Storage.**
  `GET /api/v1/admin/storage/status` reports the resolved backend,
  bucket/container, prefix, region/endpoint host, SSE, cap, presign TTL and
  the cached live health row; **Test connection** forces a fresh probe.
  Non-admins receive 403 and the nav entry is admin-only. There is no
  credential form, provider tile or backend switch — changing backends stays
  a verified migration. The response redacts credentials, connection strings,
  presigned URLs and the full endpoint URL. The family `app.storage`
  settings-map domain is declared and vendored.

### Changed (object storage health)
- **`/health` reports the storage row and boots log a redacted storage
  line.** Backend, `ok`/`degraded`/`unavailable` and `required`; the probe is
  cached for 30 s and bounded to 5 s (a slow provider cannot outlive the
  healthcheck), a transient provider failure or probe timeout degrades open
  (200), and the endpoint returns 503 only when storage is required or the
  failure is sustained. A missing bucket/container remains a boot
  configuration error. A manual `Cloud storage smoke` workflow runs the AWS
  and Azure provider tests on demand; normal PRs stay local-only.

### Fixed (extension installs)
- **A freshly imported connector bundle is enable-ready.** The install now
  seeds the source's tool options from the manifest's declared `defaults`
  (validated against the bundle's own schema, like the T2 install rule), so
  hitting the enable toggle no longer answers `tool options rejected`. This
  is what a bundle's `defaults` map is for; per-field schema defaults remain
  display hints the host never applies.
- **Installs whose required configuration is still missing say so.** The
  extensions list badges such an install with `needs config` and offers a
  **Configure** action that opens the minted source's settings page, instead
  of dead-ending on an enable error.

### Added (object storage)
- **Document bytes use the family object-storage contract.** Uploads, CV
  page images and data-export archives are stored through one backend seam:
  the local uploads directory on desktop/self-host, or `s3` / `azure_blob`
  under a cloud profile (`CAREER_CLOUD_PROFILE`, `CAREER_S3_*`,
  `CAREER_AZURE_STORAGE_*`). Keys are server-generated
  (`tenants/<user>/documents/<id><ext>`, `…/cv_pages/…`, `…/exports/…`),
  downloads stream through the store, and no filesystem path appears in an
  API response. Deletion enumerates the document's page objects instead of
  trusting row counters, legacy reads materialize a private temp copy, and
  provider failures map to 404/409/413/503 at the HTTP edge. The per-upload
  object cap binds to the existing 25 MB ceiling; data exports use their own
  `CAREER_EXPORT_MAX_MB` (default 1024) and remain exportable past it.
  Migration `0015` adds `documents.object_key`, backfills it for existing
  rows and rewrites `extraction.pages[].image_path` to keys or null; files
  recorded before the contract keep working through a local dual-read.
  Desktop stays local-only and its backup/restore refuses an object backend.
  See [docs/dev/storage.md](docs/dev/storage.md).

### Changed
- **Retired no-user compatibility surfaces.** The job-proposal v1→v2
  backfill/regenerate endpoint, its `legacy_count` banner, the mapping
  outcome backfill endpoint/count and their background-job types are
  removed (migration `0014` clears stored v1 proposals and retired job
  rows). The `price_source='legacy'` value is removed (migration `0013`).
  New installs carry no legacy proposal or backfill state.

### Changed (demo seed)
- **The synthetic demo covers whole job cards and a populated Skills tab.**
  The fictional posting pool grew from four to fourteen vacancies — accountant,
  teacher, nurse, graphic designer, financial analyst, data scientist,
  software developer, marketing specialist, electrician, chef and the original
  four — each mapped to the catalog and carrying two to five reference skills.
  Market → Skills now has top, rising and falling examples instead of an empty
  state, and re-running the seeder backfills skills on postings that already
  exist without duplicating a row.

### Changed (catalog graph constellation)
- **The job graph is a family constellation again, not a table.** Jobs are
  packed into family blobs by a deterministic relaxation (no random source),
  thirty of the forty-five jobs show by default (`Show all 45` expands), and
  every family gets a distinct, high-contrast colour — including hyphenated
  roots such as `public-safety`, which previously fell back to grey.
- **Edges leave the side that faces the other job** (nearest-border routing)
  and connected jobs keep enough distance that every relation reads as a line
  rather than a hairline; the graph gained single-select relation filters,
  title search, node focus with a neighbour ring, an explicit `Open job`
  action in the summary bar, and `Reset` — clicking a node no longer
  navigates away.
- **One new seed relation** ties `sales-representative` to
  `marketing-specialist`, so no catalog job is stranded without a relation.
- **A browser gate (`npm run gate:graph`) now proves the graph's visuals**:
  no node overlap, label size, dim opacity, neighbour ring contrast, edge
  length and that `Open job` never covers a node.

### Fixed (close-out polish)
- **Destructive confirmations are in-app dialogs**: deleting a contact or a
  STAR story uses the shared confirmation modal (title, description, busy
  state) instead of the browser's native confirm.
- **Bullet-coach and generate failures render inline** in the editor instead
  of a blocking `alert`.
- **Job cards keep one destination**: the title is a button that follows the
  card's open action again (the title-only link sent it somewhere else on the
  dashboard).
- **ICS import apply is serialized per user on Postgres** (advisory lock), so
  two concurrent applies cannot insert the same calendar event twice.
- **JSON Resume apply commits its collections once and dedupes within the
  payload**, so a repeated entry in one file is written once.

### Fixed (validation and bounded reads)
- **A PATCH cannot null a required field.** Contacts and saved answers reject
  an explicit `null` with 422 instead of failing the insert with a 500.
- **Creating a contact with an existing email returns 409** (and the same
  email on another contact is a conflict) — it no longer silently overwrites
  the existing contact.
- **Offer amounts must be finite.** A non-finite amount is a 422, and
  validation errors no longer echo the offending input (which also made the
  response itself unserializable).
- **Gap evidence is capped per skill**, so an early-mapped skill cannot starve
  the others; the mapping console's "not weak" filter now includes postings
  that were never mapped; contacts, answers and stories list reads are capped.

### Fixed (surfaces tell the truth)
- **Offer comparison reports a failed load** with a retry action instead of
  showing "no offers to compare"; contacts gained a loading state, one error
  state (never error plus "no contacts"), a debounced search and a detail
  panel that refreshes after an edit. The interaction log can record every
  kind (intro, follow-up, thank-you, referral, informational).
- **Capture has an entry point**: an "Add by URL" action on `/postings` opens
  the same dialog the bookmarklet uses, and `/postings/capture-help` is a
  registered surface.
- **Salary benchmarks format money in the app locale** and show an em dash
  for an empty percentile (no more "undefined EUR"); posting dates follow the
  app locale too.
- **The gap report uses the shared design tokens** and the type floor instead
  of raw palette classes and 9.5px text.

### Fixed (outbound fetch hardening)
- **Web fetches are pinned to the address the guard checked.** The hostname is
  resolved once, the request connects to that address with the original `Host`
  and TLS SNI, and every redirect hop is re-guarded and re-pinned — a DNS
  rebind can no longer swap in an internal address between check and connect.
  Credentials are dropped when a redirect leaves the original host.
- **The rendered-page tier guards every request it makes**, including redirects
  and subresources, and aborts anything private or reserved; bodies are capped
  while streaming, so a decompression bomb is not buffered whole.
- **The AI price-override listing is admin-only** (matching the write routes).
- **JSON Resume import is bounded**: collections are capped (100 work, 100
  education, 30 highlights, 200 skills) and a resume over 1 MB is rejected with
  422, with the caps reported in the review warnings.

### Changed (shared UI adoption, plan 60 Phase 4)
- **The signed-in devices list and the MCP secret-once panel use the shared
  family components** (`@neuronection/assistant-ui` 0.86.0:
  `AccountSessionList`, `SecretOnceBlock`). Session rows keep the device
  glyph, current/revoked badges, preformatted created/expiry line and the
  existing revoke/revoke-all confirmation dialogs; the minted MCP token keeps
  its warning copy and gains a copy button with transient copied feedback.
  Revoked session rows are marked with the shared list's `revoked` flag
  (`@neuronection/assistant-ui` 0.88.0): the row carries the library-owned
  "Signed out" badge and no revoke control, and the "sign out everywhere"
  button sits in the list header.

### Changed (family source grammar vendored, plan 60 Phase 3)
- **The canonical extension source grammar is vendored** as
  `backend/app/extensions/extension_sources.py` (byte-identical to the family
  contract, synced by `scripts/sync-extension-contract.sh`). Nothing consumes
  it yet — the module is the one parser for extension-source URL / ref /
  subpath / commit-sha / archive-entry grammar that an import surface will
  adopt, so no behaviour changes.

### Changed (family auth-kit adoption, plan 60 Phase 2B)
- **Feed tokens are minted and verified by the shared opaque credential
  core (`nx_auth.opaque`, auth-kit 0.6.0).** The plaintext stays a bare
  `token_urlsafe(32)` secret and the stored/lookup form stays its sha256
  hex digest — no prefix column, no schema change, no dual lookup, and
  tokens minted before the change keep resolving. Digest comparison now
  goes through the kit's constant-time `verify`; blank input is refused
  before any query.

### Fixed (Wave C merge integration)
- **Wave C merges cleanly with the plan 58/59 line.** The Wave A/C schema
  migrations now follow `0004_ai_cost_provenance` as `0005`–`0012` with one
  head, the audit data-cost card has complete en/de/el copy, and the
  cost-aware embedding fixture supplies the resolved provider fields.

### Added (offer comparison, plan 212 S3.6)
- **Compare up to four offers side by side.** Record currency, amount and
  period, benefits, location, monthly cost of living and deadline in the
  application drawer; `/applications/offers` annualizes pay and shows the
  net after cost of living. Missing values stay empty, mixed currencies are
  flagged and never converted, date-only deadlines stay on their UTC day, and
  there is no negotiation advice. Deadline rendering is zone-pinned and
  newest-offer ordering is asserted by application id.

### Added (evidence-derived NACE competencies, plan 212 S3.5)
- **Growth shows the competencies your evidence supports.** Experiences,
  achievements, linked skills and certifications map to the eight NACE
  competencies; each row cites its evidence or says there is none, with no
  self-rating and no score. Evidence is deterministic and de-duplicated,
  certifications match their name (not the issuer), and exact terms avoid
  substring false positives. The CV bullet editor tags the
  competencies a bullet touches.

### Added (UK/DACH market guide, plan 212 S3.4)
- **A sourced market guide for UK and DACH applications.** Compare UK
  classifications with the German decimal and Austrian whole-number grade
  scales, and read locale-aware conventions for CVs, application bundles and
  hiring cycles. Each card links its own source; the page shows the review
  date and is general guidance — not legal or immigration advice. The German
  decimal and Austrian whole-number scales are kept separate, and each card
  claim (CV, dossier, application and cycle wording) is narrowed to what its
  linked source states.

### Added (roles for your degree, plan 212 S3.3)
- **Explore can suggest job families from your degree.** The optional banner
  maps programme/focus subjects deterministically, expands one bounded family
  level (matched family, parent and siblings), shows a localized reason, and
  adds the families to the ordinary filter without replacing manual choices.
  It never excludes a posting.

### Added (posting safety signals, plan 212 S3.2)
- **Check before applying.** Posting detail shows six deterministic, factual
  signals when the text contains a requested fee, a personal email domain, a
  messaging-app contact, a vague organisation, pay far above the catalog band,
  or a shortened/personal link. Every row includes the quote or factual value and
  the copy says this is not a verdict; no signal is never a safety guarantee.

### Added (salary benchmarks, plan 212 S3.1)
- **Posted-pay benchmarks with a disclosed sample.** The market Pay tab adds
  per job/family x country x seniority cells with `n`, p25/p50/p75, a floor of
  10, per-currency only (no FX or cross-country blending), and explicit
  posted-range and cost-of-living caveats. A thin job cell falls back to a
  single family cell when that cell is thick enough. Cells follow the page's
  filter bar and disclose the annualized period. The OEWS/Eurostat reference line
  stays absent until a sourced adapter exists.

### Changed (security and scale hardening, plan 213 W3/W6)
- The outbound fetch guard now shares the family IP/range policy
  (`polite_http.is_blocked_ip`) while keeping the web-tools policy
  (no robots, own caps, localhost search exception). The posting-hygiene
  scan bounds each duplicate group (500) and reports skipped groups.

### Added (contacts and outreach, plan 213 W1)
- **Keep the people around your applications.** A flat `/contacts` list
  with an interaction log, a contact link on each application, and
  copy-only intro/follow-up/thank-you/referral/informational drafts
  grounded in the contact, application and posting. Contacts are exported
  with the account and deleted with it; deleting a contact clears the
  application link. No sending, scraping, enrichment or second follow-up
  cadence. Migration `0012`.

### Changed (shared ICS codec, plan 213 W2)
- The calendar import now uses the family `ics_codec` contract instead of a
  career-local RFC 5545 parser. Windows/Outlook TZIDs, BOM, folding,
  cancellation policy and caps are pinned by the family fixture wall; an
  unknown TZID warns and skips rather than silently using UTC.

### Added (application response coaching, plan 212 S2.7)
- **Tailored vs untailored response rates, honestly bounded.** The
  applications page shows a descriptive card over your own applications:
  a response is screening-or-later (including rejection), each group
  discloses `n`, both rates hide below 10 applications per group, and the
  card offers one next action. No cross-user comparison, no causal claim,
  no score.

### Added (ICS calendar import, plan 212 S2.5)
- **Interview invitations come in from a calendar export.** The
  applications page imports Google/Outlook `.ics` files review-first:
  VEVENTs are proposed against existing applications (organisation/role
  text), timezones normalize to UTC, all-day events stay all-day, and
  duplicates (same UID or application + start + summary) are flagged.
  Nothing is written until **Apply import**; the outbound feed is
  unchanged.

### Added (JSON Resume import/export, plan 212 S2.4)
- **Your profile moves in and out as JSON Resume.** The profile import
  page gains an export button and a file import that is review-first: a
  report lists mapped basics/work/education, every dropped top-level key
  and warnings (skills are reported, not silently created). Nothing is
  written until **Apply import**; unknown fields are never stored and no
  runtime schema package is required.

### Added (bookmarklet capture, plan 212 S2.3)
- **Capture a posting from anywhere.** `/postings?capture=<url>` opens a
  confirmation dialog and `POST /postings/capture` reuses the manual-URL
  connector's JSON-LD parser and the SSRF-guarded fetch. The canonical URL
  (tracking parameters stripped) is the idempotency key, so a second
  capture returns the same posting; there is no new ingest path. The help
  page `/postings/capture-help` carries a draggable bookmarklet.

### Added (posting trust signals + duplicate scan, plan 212 S2.2)
- **Cross-source duplicates collapse into trust signals.** Postings gain
  `duplicate_of_id`, `repost_count`, `last_verified_at` and typed
  `trust_flags` (migration `0011`). A deterministic scan merges only
  high-confidence pairs (same canonical URL, or same organisation with a
  near-identical title, compatible location and overlapping salary band);
  weaker pairs stay proposals in `trust_flags.duplicate_candidate`.
  Cards show **Reposted ×N** when the source re-listed after expiry and
  **Verified** for the last detail fetch; the Explore rail gains **Hide
  likely duplicates**, and Settings → Tools → **Posting hygiene** lists
  canonical rows with repost/verified dates, merges proposals and clears
  a merge (the undo, which the scan respects). Never a scam verdict; no
  model call.

### Added (closing-soon filters + deadline alert, plan 212 S2.1)
- **Explore filters by opportunity type, work authorization and closing
  window.** The filter rail gains tri-state facets for opportunity type
  (internship, placement year, apprenticeship, graduate scheme, insight
  programme, part-time, full-time, contract), work authorization (cannot
  sponsor / sponsors / case-by-case / citizens only) and a **Closing**
  window (7/30/90 days) with live facet counts; postings without a
  deadline stay out of the window rather than being invented into it.
  The weekly digest gains a **closing-soon** section for saved postings
  and emits its own `posting_closing_soon` notification (seeded beside
  `followup_due`, in-app/desktop/browser by default) through the single
  notification funnel.

### Changed (posting extraction v6, plan 212 S1.4a)
- **Deep posting extraction now reads eligibility facts too.** The v6
  schema adds work authorization (none / sponsors / case-by-case /
  citizens-only), language requirements with level, academic-grade
  cutoffs (scale-scoped), student opportunity type (internship,
  placement year, apprenticeship, graduate scheme, insight programme,
  part-time, full-time, contract) and an explicit application deadline.
  Every new field carries a verbatim evidence quote and confidence, and
  is suppressed rather than guessed below the threshold. Spoken
  languages move from a bare code list to structured requirements; the
  Explore language facet reads a new typed `job_postings.language_codes`
  projection (migration `0005`). Existing postings are re-extracted by
  the bounded backfill (`EXTRACT_VERSION` 5 → 6).

### Changed (eligibility gates, plan 212 S1.4b)
- **Visa and language gates, with a per-posting "apply anyway".** A
  posting that states it cannot sponsor (or citizens-only) is gated for
  a user who needs sponsorship; a language requirement at intermediate
  or above is gated when the profile has no matching level. Unknown
  never excludes — a missing posting signal, a missing profile signal
  or a `case_by_case` answer stays neutral. The user's explicit override
  (`gate_overrides` on `posting_interactions`) removes the gate without
  invalidating the cached fit; the API is
  `POST /api/v1/postings/{ref}/gate-override`. New typed posting
  columns: `work_authorization`, `opportunity_type`,
  `application_deadline` (migration `0006`); the profile basics gain
  `work_authorization`.

### Changed (grade model, plan 212 S1.4c)
- **Academic grades are now scale-scoped and numeric.** Education rows
  carry `grade_scale` (UK honours / GPA 4 / GPA 10 / German Note /
  percentage / other), the raw `grade_value` and a derived 0-100
  `grade_ordinal`; the old qualitative `grade_band` is gone (migration
  `0007`; existing qualitative values become empty — never a fabricated
  class). Postings with a stated grade cutoff gate only when the
  profile has the same scale and a lower ordinal. The profile editor
  asks for the scale and its own value (2.1, 3.7, 1.7, 75) and shows
  "grade not stated" when absent.
- **Language is a gate, not a score.** The old language prerequisite
  score and the autopilot "Languages" on/off toggle are removed (the
  planner still receives languages as context); a missing required
  language is handled by the eligibility gate with an explicit
  "apply anyway" override. `FIT_VERSION` moves to 8, so cached posting
  fits recompute once.

### Added (STAR stories, plan 212 S1.7)
- **A STAR story library feeds behavioral practice.** Add/edit/delete
  stories with competency tags and situation/task/action/result blocks;
  suggestions come from experience items not yet linked. When creating
  an interview, pick up to three stories and they are prepended to the
  plan as behavioral questions citing your own STAR text — no generation,
  no auto-fill. New table `interview_stories` (migration `0010`).

### Added (bullet coach, plan 212 S1.6)
- **The bullets editor checks your writing deterministically.** A
  **Check bullets** action flags a missing metric, duty-phrase openings
  ("responsible for…"), passive voice, over-long/very short lines and
  duplicate opening words, rendered under each bullet. No AI call, no
  write; **Generate** remains the separate review-only AI draft. Backend
  action: `POST /cv/{id}/ai/bullet_review`.

### Added (answer library, plan 212 S1.5)
- **Screening answers are reusable and user-written.** The kit's
  **Answers** tab now saves one answer per prompt key (availability,
  work authorization, salary expectations, languages and a
  posting-derived language prompt) and reuses it on every posting. Save
  is explicit, Clear deletes it, and nothing is generated or auto-filled
  into an application form. New table `saved_answers` (migration `0009`)
  with flat user-owned CRUD under `/api/v1/me/answers`.
### Added (eligibility UI, plan 212 S1.4d)
- **The posting page now shows eligibility and logistics.** A card below
  the gap report surfaces work authorization, language requirements,
  grade cutoff, opportunity type and application deadline with the
  posting's verbatim quote, plus a gate row with **Apply anyway** (and
  **Undo**). Overrides are per posting and never change the cached
  score. The profile's Basics section asks for work authorization, used
  only to flag postings that cannot sponsor.

### Breaking changes (v0.17 datastore break — family `datastore-breaks` policy)
- **A pre-v0.17 desktop datastore is quarantined, never migrated.** The
  first boot of this line moves the old SQLite database (plus its WAL
  sidecars, `checkpoints.db`, `uploads/` and `backups/`) into
  `<data_dir>/previous-datastore-<timestamp>/` with a `manifest.json`,
  starts a fresh database and writes
  `<data_dir>/datastore-quarantine.json`. Nothing is deleted, and a
  read-only update is shown once as the first startup screen (before the
  first-run AI wizard). Keys, `env`, logs and window state stay in place.
  To roll back, reinstall the previous release and restore that folder.
  If the old datastore cannot be moved (another instance holds it, or a
  permission problem), the app refuses to start rather than create a
  fresh database beside it.
- **An unreadable datastore is preserved, not repaired.** The old
  corrupt-database auto-restore boot hook is gone: a file that is not a
  readable database now goes into the same quarantine folder with reason
  `unreadable` (bytes untouched) instead of being swapped for a backup.
- **Backups from a previous release are refused.** The archive manifest
  now records the schema revision it was written with; a restore whose
  archive (declared or probed) predates this release is rejected before
  anything is swapped, so the live database is left untouched.
- **PostgreSQL web/self-host deployments are preflighted.** The container
  reads `alembic_version` before `alembic upgrade head`; a volume from
  the old schema line exits non-zero with explicit guidance instead of an
  opaque Alembic traceback. No volume is ever dropped automatically.
  New `python -m careerassistant preflight` (also used by
  `./scripts/run-dev.sh --web`) answers the same check outside the
  container.

### Added
- **Missing speech-to-text is a first-class state in the chat composer.** The
  mic now gates on the effective `transcribe` assignment: when that assignment
  is explicitly unconfigured, the composer renders the library
  `DictationUnavailable` row with a direct link to Settings → AI → Tasks
  instead of offering a mic that can only fail. A loading, missing or failed
  config summary keeps the mic (unknown, never a false lock-out), and transport
  failures keep the existing error strip and mic-hide behavior. Bumps
  `@neuronection/assistant-ui` to 0.85.0.
- **Posting gap report v2 — "What's missing" (plan 212 S1.1).** The
  posting detail page gains an evidence-first gap report below the
  match card: every asked skill grouped must-have / nice-to-have /
  bonus with the required level, your level and a met / partial /
  missing status, the posting's verbatim evidence quote (capped,
  expandable, copyable) and your own evidence per row. Labels that
  never resolved onto the skill taxonomy keep their row marked "not in
  your taxonomy" — never dropped silently. Deterministic end to end
  (one shared computation with the tailor coverage, fresh on every
  read) and deliberately **not a score**: no percentage, no 0–10
  number — the match card stays the only place scores live. New
  `GET /api/v1/postings/{ref}/gap` for tests and clients; the report
  also rides the posting detail response as `gap`.
- **Parser view — "What a parser sees" (plan 212 S1.2).** CV Studio
  gains a toolbar entry beside the ATS chip: the current CV is printed
  through the same engine as the PDF export (no version created, no
  AI) and read back with pypdfium2, showing each printed page's
  verbatim text plus deterministic findings — missing text layer,
  contact details that did not survive extraction, welded lines, a
  reading order that deviates from the document, page overflow vs the
  budget and empty pages. Read-only, no score, and explicitly **our
  extractor, not a vendor simulation**. Answers 503 with the existing
  capability message when the print engine is absent. New
  `GET /api/v1/cv/{id}/parse-view`.
- **Application kit — the pre-application review surface (plan 212
  S1.3).** Every saved posting becomes a reviewable application. The
  posting page gains a **Tailor & apply** action opening the kit at
  `/postings/{ref}/kit`: the evidence-first requirement report, the
  CV state (your posting-tailored variant, other CVs, or an honest
  "no CV yet" with a CV Studio link), the posting's cover letter with
  an explicit create action, deterministic screening prompts (the S1.5
  answer library now stores them) and a read-only sourced
  checklist (posting open/closed from the source expiry, the
  **measured** page count and header-contact findings from the
  existing lint, static file hints — general guidance, never a vendor
  simulation). **Prepare** reruns the deterministic comparison —
  missing-section review cards (open in CV Studio or dismiss) plus the
  covered/missing split — idempotently and without any AI call; it
  creates no CV, no letter and no application row. **Mark as applied**
  is the one explicit write: it records the tracker row with the
  documents you choose; nothing is submitted externally and **Open
  original** stays one click away. Applications get a full kit page at
  `/applications/{id}` (new route; five tabs — CV variant, cover
  letter, answers, checklist, timeline — with the event timeline and
  linked documents), reachable from a **Kit** button on every tracker
  card, list row and the drawer. Document links ride the tracker's
  existing audited endpoints; no auto-apply exists anywhere.
- **`GET /api/v1/instance/config` carries `datastore_quarantine`** on the
  desktop identity only (path, reason, revision, timestamp) so the SPA can
  show the one-time notice; server instances never expose a local path.

### Fixed
- **`docs/capabilities.json` validates again.** The Phase 0 docs-truth
  pass pushed the live-postings summary past the capability contract's
  220-character cap, failing `test_product_capabilities`; the summary
  is back under the cap (and now mentions the gap report).

### Changed (registry & docs hygiene, plan 212 Wave 0)
- **Every top-level route is now a registered surface.** The feature
  registry covers the full workspace — dashboard, chat, catalog,
  universities, jobs, rankings, compare, CV Studio, profile, skill
  pages, job radar, sources, extensions, settings and the onboarding
  flow — with a new docs-claims gate that fails when `App.tsx` grows a
  reachable page the registry does not know. All new entries ship `on`
  (no behaviour change); the README feature-status table and a new
  "The workspace" guide document them, and stale docs claims (the
  README roadmap, the connector-manifest count, radar digest delivery,
  AI-generated jobs landing as publishable drafts) are corrected.

### Fixed (mapping fast-follows, plan 210 audit)
- **Crash recovery keeps the funnel and trace in agreement.** An orphaned
  terminal `posting_extract` job now writes `extract_status="failed"` on its
  posting (resolve/replay and retryable jobs stay untouched), and detail-now
  queues its re-extract in the same transaction as the description reset so a
  crash cannot leave a reset row without a job.

### Changed (mapping correlation, plan 210 — complete wave)
- **The job-post ↔ job-type correlation is hardened end to end.** The join
  now uses two-way skill coverage with a title-ordering term (title orders
  gated candidates, never maps alone), weak mappings are reviewable with a
  typed margin, the funnel reads the latest recorded extract status
  (`succeeded`/`failed`, with `detail_failed` split out), catalog types are
  guarded by a derived `title_key` and exact-only merge with near-duplicate
  hygiene, and the triage adds detail-now/re-propose/bulk-map actions plus a
  server-side type picker. Posting cards, Explore and the type page surface
  the mapped types (titles, successors, open-role counts). The semantic
  rerank default **stays OFF**; the ON matrix is a measured synthetic
  counterfactual, not the runtime point.

### Added (mapping consumers, plan 210 S7)
- **The catalog link is visible where you decide.** Posting cards show a
  compact mapped-type chip linking the type page (the successor when the type
  is retired). Explore's **Job** facet is labelled with type titles, supports
  multi-select include-only and excludes retired types; the API carries the
  labels as a sibling `job_titles` map, leaving the numeric `facets` intact.
  `GET /jobs/{ref}` and a posting detail's `catalog_job` now fill
  `open_roles` from one grouped count; the type page shows it with a
  **Browse postings** link, plus the retired banner, `--as-*` tokens and
  i18n education/link-kind labels. Catalog job cards use real title links
  (card click, keyboard and middle-click stay intact), and the Dashboard's
  suggested list is selectable. No score, rerank or AI change; rerank default
  stays off.

### Added (mapping operations, plan 210 S6)
- **The mapping triage now has direct per-row and cohort actions.** **Fetch
  detail now** performs one connector call for that posting, journals
  `detail_fetch` as manual, creates no enrichment run and does not consume
  the attempt budget; a changed description resets the stale extract and
  queues the normal re-extract. **Retry extract** and **Re-propose** retry
  one row (the latter through the existing refresh-redecision path).
  **Map selected to…** maps up to 200 active rows onto one published,
  non-retired type in one transaction with per-row journal entries and one
  audit event, reporting mapped/already/blocked counts. The triage picker now
  searches the server-side published catalog with a debounce and a 50-row
  page (pinned candidates keep their titles) instead of loading the
  moderation endpoint's first 200; the source “top reason” picks the largest
  bucket. Bulk result notes report `queued` for extract/re-decide and
  `affected` for map.

### Added (mapping truth, plan 210 S5)
- **Job types now carry a derived normalized title key and a write-path
  duplicate guard.** `jobs.title_key` (migration `0003`, indexed but not
  unique) is derived on every ORM insert/update, including the seed, and
  backfilled for existing rows. Manual create/update, publish, AI generation,
  bulk publish and proposal apply refuse an exact normalized-title duplicate
  among non-retired types (a structured 409); generation and bulk publish
  skip and report the duplicate instead of failing the batch. Catalog
  hygiene now lists non-retired exact **and** near groups (trigram ≥ 0.72 /
  containment), capped; near groups are informational ("merge exact only")
  and the merge endpoint still merges exact titles only. The retired type
  page shows a retired banner with its successor link instead of a 404. No
  unique index yet — the race window is documented until the owner merges
  the live duplicate pairs.

### Changed (mapping truth, plan 210 S4)
- **The proposal queue loads the catalog title list once per page.** Candidate
  and duplicate assembly share the preloaded published/non-retired titles
  instead of loading full `Job` rows per queue row; the proposal writer uses
  the same loader per call. Mapping-feature candidate rows now carry the
  catalog `job_title`, so the triage picker labels pinned candidates instead
  of showing a blank title. The skill-overlap candidate stage still runs per
  queue row (bounded by the shared-skill index) — not claimed as closed. No
  score, rerank or AI change; the rerank default stays off.

### Added (mapping truth, plan 210 S3)
- **The funnel reports the recorded latest extract attempt.** Successful
  extractions set `extract_status="succeeded"`; a terminal failure records
  `failed`; retryable failures keep the previous status. The triage gains the
  `detail_failed` state (never fetched and attempts exhausted), the trace
  shows the latest non-resolve extract job (with a queued/running chip), and
  proposal aging reads the typed `proposal_proposed_at` with a `created_at`
  fallback. Proposal state derives from the v2 action/`needs_edit` or the
  failure marker instead of a non-existent status.

### Added (mapping truth, plan 210 S2)
- **Weak mappings are reviewable and map/unmap clears uniformly.** The
  mapping console marks and filters weak mappings (deterministic margin below
  δ, or semantic confidence below 0.65), reserves half the quality sample for
  them, reports the weak bucket and adds the owner-run **Re-decide stale
  mappings** action (plus a separately confirmed **Force all**), selecting
  active non-manual rows below the current mapping version or every active
  non-manual row respectively. `job_postings` gains `mapping_margin`, `extract_status`
  and `proposal_proposed_at` (migration `0002`, with backfills from the
  latest non-resolve extract job and the v2 proposal JSON); every map/unmap
  path clears the ignore overlay, margin, proposal and typed proposal time.

### Changed (mapping correlation, plan 210)
- **Posting↔job-type matching now uses two-way skill coverage and a
  deterministic title signal.** The join measures how much of the posting's
  weighted skills the type covers and how much of the type's own requirements
  the posting fills (harmonic mean); title evidence only orders candidates
  that already pass the skill gate. `skill_overlap` mappings record the
  coverage score as their confidence, a posting with no shared skill reports
  `no_candidate`, and mapping features move to schema 2 / mapping version 3
  (v1 rows still parse). The semantic rerank default **stays OFF**: the
  synthetic calibration corpus measures OFF 0.6429 → ON 1.0 precision@1 /
  intent (abstention 0.2857 → 0.1837), but the owner has not ratified the
  flip — the corpus is synthetic, the human golden set is empty, and flipping
  is a one-setting change. The report labels the ON matrix as a measured
  counterfactual, not the runtime point. The corpus re-places 39 filler-only
  job weights under the new metric (case labels/expected jobs unchanged; the
  delta is committed).

## [v0.17.0-rc.2] - 2026-11-07

### Fixed
- **Windows desktop boot.** The family auth-kit key writer calls
  `os.fchmod`, which does not exist on Windows; career's key wrapper installs
  a Windows-only no-op shim before the key ring loads, so first-run
  `auth_keys.json` generation completes. The canonical auth-kit guard is a
  follow-up.

## [v0.17.0-rc.1] - 2026-11-07

### Security (dependency audit, 2026-11-07)
- **The dependency gates are clean again.** `follow-redirects` 1.16.2,
  `pypdf` 6.21.4 (pinned `<7`), `pyasn1` 0.6.5, `setuptools` 84.2.1,
  `authlib` 1.9.5, `fastmcp`/`mcp` 4.1.x/2.3, `langgraph` 4.3.1 and
  `dnspython` 2.9 close the audited advisories; the unused `zod`
  dependency is dropped rather than waived.

### Changed (schema baseline, 2026-11-06)
- **One no-BC migration baseline.** The plan-113 `0001` plus the
  `0002`–`0100` chain (55 revisions since v0.16.0) are replaced by one
  model-generated `0001_baseline_schema.py`. v0.16.0 → v0.17 is a declared
  breaking release with no production users: `downgrade()` restores an
  empty schema and a pre-v0.17 database is **not** upgradeable — start from
  a fresh database (dev/test databases are recreated). The baseline carries
  the final CHECKs, indexes and server defaults exactly as the models
  declare them, plus the only non-default DATA the old chain seeded — the
  company quality denylist (18 editable rows).

### Fixed (release hardening, 2026-11-06)
- **Packaged desktop builds boot again.** The PyInstaller bundle now ships
  every builtin extension bundle — its `manifest.json` and per-bundle docs
  tree — so registration no longer fails closed on a frozen build (the
  manifests became files in plan 32/35 and were never added to the spec).
- **The self-host Docker image boots again.** The runtime stage copies the
  vendored `contracts/` set (manifest schema, docs-tree schema, charter,
  fixtures) and the builtin docs trees; the container reaches `/health` and
  serves the SPA instead of refusing registration.
- **Live notifications work in web mode.** The notification SSE stream now
  rides the same identity headers as every other API call (`X-Profile-Id`
  and, on desktop, `X-Shell-Token`), so the unread badge and toast previews
  update instead of the stream answering 400 on every page.
- **Release tags require green CI.** The release workflow now waits for a
  successful `CI` run on the tagged SHA and refuses to publish otherwise.
- **The backend type wall is clear.** `uv run mypy` reports zero errors in
  the pinned `files` set (was 19–21), and the market dashboard's `basis` /
  `bucket` parameters are typed literals in the OpenAPI contract.

### Added (mapping coverage console, 2026-11-06)
- **Tools → Mappings** ships its first slice: a new admin settings section
  (family `tools.mappings` domain) with an Overview view backed by
  `GET /admin/mappings/overview` — the honest funnel over active postings
  (described → extracted → mapped → **accounted for**, with the
  accounted-for floor and the mapped / machine-terminal / human-terminal
  split shown separately), the unmapped reason counts, the mapping method
  mix, pending job-proposal count, the last remap state and the retrieval
  health link. `POST /admin/mappings/backfill` enqueues the bounded,
  idempotent derivation of the new typed outcome columns for legacy rows.
- **Typed mapping outcomes** (`0098_mapping_outcome`): every mapping
  decision (auto, manual, proposal apply) now writes a machine-readable
  outcome state/reason pair on the posting (`mapped`/`unmapped` + a closed
  reason vocabulary) and carries the human ignore overlay columns for the
  console. `posting_facts` stays the display/trace projection; the funnel
  buckets never-extracted/no-description/needs-review rows at read time.
  The triage queue, trace and actions follow in the next slices.
- **The unmapped triage queue is live** (`GET /admin/mappings/unmapped`,
  keyset-paginated, filterable by funnel state/source/detail/needs-review/
  title) with the per-posting **decision trace**
  (`GET /admin/mappings/postings/{id}/trace` — outcome, signals, bounded
  candidates, journal and AI-generation ids, never prompt/response text)
  and the bulk actions extract / re-decide / ignore / unignore / unmap /
  mark-reviewed (bounded 200, one audit event + per-posting journal rows
  each; ignore answers 409 "unmap first" on a mapped posting; unmap
  writes `unmapped_by_admin` and clears a stale overlay). The unused bare
  `GET /admin/postings` review list is retired — one surface, the console.
- **The breakdowns land** (`GET /admin/mappings/sources` and
  `GET /admin/mappings/job-types`): the per-source funnel (active /
  described / extracted / mapped / accounted, top unmapped bucket, detail
  mode, last sync) and the per-job-type table (mapped postings, open
  roles, the zero-posting flag) plus the capped proposed-type clusters
  from the v2 job-proposal queue — both in the console's Types & sources
  view with links to Sources, the catalog pages and the proposal queue.
- **The Overview and Runs views compose phase 1**: funnel stat tiles with
  distribution bars, the accounted-for gate (floor + pass/fail + the
  mapped / machine-terminal / human-reviewed split), the run controls'
  three mapping switches shown **read-only** with a link to their
  Taxonomy → Relations → Resolution home (no switch move), the job-index
  link to Tools → Retrieval, audit and runbook links, the pending
  proposal count and the legacy-outcome backfill action. New user page
  `docs/user/mapping-coverage.md` and the `catalog-mapping-ops`
  capability.
- **The quality review set lands** (`0099_mapping_reviews`): the human
  golden set and the sampled audit rows live in one table — one row per
  posting (`kind` golden|sample, `status` pending|approved|rejected,
  nullable `expected_job_id` RESTRICTing on deleted types so a positive
  expectation cannot silently become "no good type"). Golden add/update,
  a bounded deterministic source-stratified sample batch
  (`POST /admin/mappings/quality/sample`, excludes ignored/terminal),
  resolve correct/wrong from the review row, and
  `GET /admin/mappings/quality` with precision/recall/agreement over the
  resolved rows ("none" is a class), confusion pairs and the **advisory**
  gate (no-golden until a golden set exists — never a release gate).
- **The Quality view composes the review set**: the golden/sample
  precision-recall-agreement cards, the confusion pairs, the pending
  review rows with Mark correct/wrong, the bounded sampled-audit batch
  card, and the gate badge (pass / below floor / No golden set) — advisory
  only. The posting trace drawer carries Add-to-golden and the
  Mark correct/wrong actions for a pending review row.
- **The mapping policy is editable** (`app_settings["catalog.mapping_policy"]`,
  `GET/PUT /admin/mappings/policy`): the four thresholds — τ_job, δ, the
  semantic rescue threshold and the min shared skills — are admin-editable
  with the blend weights and candidate cap read-only; the defaults are
  bit-identical to the shipped constants, so an unconfigured deployment
  decides exactly as before. Every decision now records the effective
  policy hash in its trace. `POST /admin/mappings/policy/dry-run` runs the
  candidate policy over ≤50 selected postings and restores the rows'
  prior state in place (explicit restore on both dialects) — no
  indexing/embedding/spend (both semantic stages skip the index write and
  report a degrade), no deferred enqueue, no commit — and reports the
  per-posting before/after diff. The Runs view carries the policy card
  (edit, bounded dry-run over the oldest triage rows, confirmed save with
  an audit event).
- **Coverage snapshots, trend and admin alerts** (`0100_mapping_ops`): a
  daily `mapping_coverage_capture` job folds the funnel into
  `mapping_coverage_snapshots` (90-day retention, pruned on capture), the
  Overview tile carries the accounted-for sparkline and a manual
  **Capture snapshot** action (`GET /admin/mappings/trend`,
  `POST /admin/mappings/snapshot`). The daily `mapping_alert_sweep` job
  emits `mapping_alert` notifications to admins through the single
  notification funnel — accounted-for floor breach, a source that
  extracts but maps nothing, a failed re-decide run, degraded semantic
  signals, aging proposals — each rule with severity, a rule+scope+day
  dedup key (recovered keys release so a later recurrence re-alerts), a
  daily cap and the console as the manage link. The schedule and task
  CHECKs widen in the same migration (both mirrored CHECKs).

### Changed (job proposals are catalog job types, 2026-11-06)
- **Job proposals now describe catalog job types, not posting titles.** A
  proposal is an occupation archetype — level-, employer- and team-agnostic
  — so the queue shows the **source posting** separately from the proposed
  type. The flow prefers an existing catalog type (an exact title maps with
  no AI call), offers one-action **Map to existing** or **Create job type**
  with an archetype-level description, and blocks exact duplicate types with
  a structured warning (an explicit override is the only path to a `-2`).
  **Catalog hygiene** retires duplicate published types into a survivor with
  every posting, skill, tag, relation, fit and plan repointed and one audit
  record. Old v1 proposals are regenerated or cleared by a bounded backfill,
  and the posting detail now shows its **catalog job type** plus a short
  **similar catalog job types** row instead of the ingest candidate trace.

### Fixed (mapping console review round, 2026-11-06)
- **The console can map again.** The triage trace now offers a **Map**
  action with a searchable picker over **any published catalog type**
  (the trace's candidates are pinned first), so a posting with no good
  candidate is still mappable; it delegates to the manual-map seam, so
  draft/retired catalog types are refused (409) and the posting gets the
  manual outcome, a journal row and one audit event.
- **Every console action's audit event is persisted.** The eight action
  routes wrote their `AuditEvent` after the final commit, so the request
  session rolled it back; the audit row is now written in the same
  transaction as the action.
- **The mapping schedules actually run.** `system_mapping_coverage`
  (daily 02:45 UTC) and `system_mapping_alerts` (daily 02:50 UTC) are now
  boot-provisioned by `ensure_system_schedules`; previously the job
  handlers existed but nothing enqueued them.
- **The semantic threshold is a real gate.** The editable
  `semantic_threshold` now reaches the semantic rescue signal (and a
  threshold of 0.0 no longer falls back to the shipped default); a
  boundary test pins both directions.
- **Multi-source alerts keep their dedup keys.** The alert sweep releases
  a rule's stale keys once per rule with the full active set, so two
  sources under one rule no longer free each other's key and re-alert.
- **The mapping cursor is the shared keyset helper** (`app/core/keyset.py`
  from plan 206, after merging `main`) and the accounted-for floor is
  editable from the Runs view.
- Smaller fixes: the triage total respects the active filters, the trace's
  funnel state agrees with the queue for failed extracts, the sources
  breakdown runs one aggregate instead of an N+1, the dry-run restores
  every field the decision writes, and the duplicate job-type queue stays
  keyset-paged with its legacy-v1 banner.

### Changed (compact filter rails and a filter sheet on narrow windows, 2026-11-06)
- **Filters collapse instead of stacking.** Below 64rem of page width the
  filter rail is one row — the search field plus a **Filters** button with an
  active-count badge — and the sections open in a filter sheet whose footer
  clears them or returns to the list (**Show N jobs**). Results now start at
  the top of the page instead of a full screen of collapsible rows. Applies to
  `/catalog`, `/postings`, `/companies` and `/autopilot` (whose own rail toggle
  is gone in favour of the shared one); `/rankings` stays inline because its
  rail also carries the score chart and recent searches.
- **Only active filters take up page space.** A removable chip row renders
  only while something is filtered, one chip per applied value, and the sheet
  opens with its active sections already expanded. Toggles still apply
  instantly, so the URL stays shareable with the sheet open.
- Wide windows keep the inline rail unchanged. The compact band lives in the
  shared rail template (`components/filters/FilterRail.tsx`) and the chip row
  in `components/filters/ActiveFilterChips.tsx`.

### Changed (taxonomy enrichment queue: paged, and the proposal cap is gone, 2026-11-06)
- **Both review queues on Taxonomy → Enrichment are paged.** The enrichment
  cards load 25 at a time and the next window appends automatically when you
  near the bottom (the same auto-load as `/postings`); job proposals load 50
  at a time and auto-load the same way, with the **Load more** control kept
  as a manual fallback. The old silent 50-row cap that hid every later
  proposal is gone. `GET /admin/jobs/enrichment` and
  `GET /admin/postings/job-proposals` now take `cursor`/`limit` and answer
  `{items, next_cursor, total}`.
- **A review decision no longer throws away the loaded queue.** Applying,
  discarding or batch-moderating removes the reviewed rows in place instead
  of refetching page one (which also refetched the whole family tree); the
  tab badge and the stats bar recount from the server.
- **The work-queue bar counts job proposals.** `taxonomy/stats` gained
  `queue.job_proposals`, so the Enrichment tab badge is the sum of both
  queues and no longer derives a count from loaded rows.

### Changed (market intelligence: a tabbed dashboard, one filter vocabulary, 2026-11-04)
- **`/postings/stats` is now the Market intelligence workspace.** The one
  long scroll became five tabs — **Overview**, **Demand**, **Skills**,
  **Pay** and **Companies** — that all read the same window, status basis
  and filter set. Every card the page had before is still there (the
  weekday × hour clock lives in Demand; the openings-per-company histogram
  is now rendered in Companies).
- **One filter bar and one request.** Time presets/custom range, basis,
  compare and segments (source, company, career family, seniority, work
  mode, employment, contract, education, city, country, skills, salary
  floor) scope every card. The page loads through one `/postings/stats/
  dashboard` request sharing a single `as_of`; a failed or timed-out card
  shows an inline error with **Retry** instead of blanking the page or
  claiming "No data". The custom comparison range is compiled through the
  same filters as the main series; the "include hidden postings" escape
  hatch is admin-only.
- **Drills are honest.** A structure row or skill opens `/postings` with
  the page window as `posted_within`, the status basis (new `basis=open|
  all` on the list) and every active filter — so the list count matches
  the card it came from. `basis=all` is every status except system-hidden
  and postings you hid, exactly like the list.
- **The workspace adapts to its own width**: on narrow windows the filters
  move behind a Filters sheet with an active count, tables render as cards
  with a "view all" expansion and the heatmap becomes Data-first; the chat
  dock opening or closing reflows the page the same way. The combined CSV
  export and Copy link live in the header and cover the whole view.
### Fixed (retrieval coverage snapshot 500, 2026-11-06)
- **An impossible coverage snapshot bricked the retrieval admin surface.** A
  chained reconcile wrote a posting snapshot with `embedded=2470 > total=2400`
  (the chain's embedded counter accumulates across batches while `total` is
  re-counted per batch, so postings leaving the population mid-chain push it
  over) and the contract validator rejected the derived `coverage > 1`,
  500ing `GET /admin/retrieval/spaces` — which also took down the Tools →
  Retrieval console whose space picker reads it. Two fixes: the writer clamps
  `embedded` to the partition the snapshot itself claims before storing it,
  and the reads layer clamps an impossible historical row instead of raising.
  Repaired the stored dev row in place.

### Changed (audit tab strips wrap, 2026-11-06)
- **The Audit & monitoring tab strips wrap instead of scrolling.** With eight
  entries each, both strips — the page tabs and the retrieval sections —
  overflowed common desktop widths inside a horizontal-scroll wrapper, and a
  deep link like `/settings/audit?tab=retrieval&section=query-health` landed
  on an entry that was not even visible. They now use the library
  `SegmentedTabs` `wrap` mode: entries flow onto a second row when they do
  not fit, and the sliding thumb follows the selection across rows. Library
  change rides the next `assistant-ui` release (tarball overlay until then;
  restart the dev server to see it).

### Fixed (chained reconcile continuations never ran, 2026-11-05)
- **A reindex that needed more than one 200-document run died at its first
  continuation** with `after[posting] must be an object`: the cursor map was
  parsed twice (once in the job handler, once in the service), and the
  second parse saw already-parsed `(updated_at, id)` tuples as "not an
  object". The cursor parser now accepts both shapes, so the chain resumes
  from its cursor and indexes the whole corpus (regression test runs the
  chained payload through the real handler). This is why coverage could
  stall at a small percentage with the coverage gate failing.


### Added (cross-document embedding windows, 2026-11-05)
- **Repeated queries stop paying twice.** Query embeddings are cached
  per process, keyed on the space's identity and a digest of the normalized
  query text — a repeat (or a whitespace/case variant) is served from cache,
  makes no provider call, and writes no audit row.
- **A reconcile window embeds many documents per provider request.** The
  bounded reindex run now prepares a window of documents (default 128, tunable
  per run), dedupes their records by content hash, and sends them through as
  few embedding requests as the model's batch limits allow — a 200-document
  run costs a handful of requests instead of 200. A failed batch retries once
  per document so failures stay attributable, and identical texts (shared
  boilerplate) are embedded once per window.
- **Embedding requests can overlap.** `CAREER_EMBED_CONCURRENCY` (unset = auto:
  1 on SQLite, 4 on web) pipelines the provider calls of one window under a
  semaphore; the audit rows are written after the calls settle, so SQLite's
  single writer is never held across a network call.
- **The run's token counter is the deduped sent total**, matching the audit
  rows; shared texts sent once count once.

### Added (embedding spend is auditable, and the client is reused, 2026-11-05)
- **Embedding calls record their real token usage.** Every `embed` audit row
  now carries the caller-counted input tokens, so Analytics → Usage and the
  **EMBED token budget** reflect actual embedding spend (they read `0` before).
  Consequence: an EMBED budget that was silently inert now applies — a reindex
  that hits it **defers** its remaining documents (they stay `missing`, never
  `failed`), and an AI request on an exhausted budget answers **429** instead
  of 400.
- **Transient embedding failures retry inside the gateway** (3 attempts with
  backoff, honouring `Retry-After`), so one 429/timeout no longer fails a whole
  document and its job retry.
- **One embedding client per process.** The embeddings model (and its HTTP
  connection pool) is cached instead of rebuilt for every request, and the
  configured batch limits — not a hidden 1000-item default — decide how many
  texts travel in one request.

### Added (ingest queue fairness, 2026-11-05)
- **The extraction backlog is bounded now.** A source sync queues at most 200
  never-extracted postings per run (`CAREER_EXTRACT_BACKLOG_LIMIT`, oldest
  first so every row eventually drains; `0` disables the automatic backlog), so
  the first sync of a large source no longer floods the job queue and starves
  digests, CV generation and the vector index. The sync report carries
  `extract_queued` and `backlog_remaining`.
- **Job families can run in their own worker lane.**
  `CAREER_JOBS_INGEST_WORKERS` (posting sync, detail enrichment, extraction,
  company triage, remap) and `CAREER_JOBS_VECTOR_WORKERS` (the `VECTOR_*` runs)
  give a family a dedicated serial worker and remove it from the generic pool's
  claim set; the web compose stack ships the ingest lane on. Desktop stays
  single-lane (SQLite has one writer).

### Added (uniform bulk selection across every queue, 2026-11-05)
- **Every admin queue and the CV variant library now batch through one
  selection mode.** A single *Select* entry opens a bar with a count, a
  select-all that names its scope (what the filters match, a named subset
  such as proposed skills or archived variants, or everything loaded), the
  queue's actions with per-action counts, and keyboard support (`Esc`,
  `Ctrl/⌘+A`, `Shift`-click ranges). Every group header carries a tri-state
  checkbox.
- **A filtered-out selection is never deleted blindly.** Changing a search
  or status filter keeps the selection; the bar reports how many selected
  rows are hidden and offers to show or drop them, and a destructive
  confirmation restates the count and the hidden subset.
- **Interests, enrichment proposals, draft paths and job proposals gained
  batching for the first time.** Enrichment applies a batch with one fit
  refit and one transferability rebuild, and reports a warning (rather than
  a failed apply) if that derived refresh fails after the rows committed.
  Job proposals batch dismiss only — applying one still needs a family and
  code per row.
- **Profile workspaces (experience, education, achievements) and job
  sources use the same bar**, replacing their local bulk widgets.


### Added (retrieval: token-aware chunking and a v2 space identity, 2026-11-04)
- **A token-aware vector space now chunks every embeddable view by token
  ids, with exact character offsets, token overlap and token counts.**
  Summary, requirements, responsibilities, skills and body all split;
  `max_chars` is a hard ceiling rather than a silent truncation. The model
  input limit is checked per item (including the document prefix and a small
  safety margin) and requests are batched by both item count and token sum.
  An item that still cannot fit is a recorded `input_too_long` failure, not
  a retry loop.
- **The tokenizer and chunk configuration are part of the space identity.**
  `VectorSpace` gains an optional `tokenizer`/`chunk` pair and a
  `space_key_v2` pre-image; migration `0096` persists the flattened scalars
  and the record token offsets, while every existing row keeps its stored v1
  key and NULL tokenizer columns. The effective profile (admin override →
  curated → fallback, including Hugging Face) drives writes, builds and the
  live token accounting.
- **A token-aware space is built beside the legacy one, never re-chunked in
  place.** `vector_spaces.py build --token-aware` (or the lifecycle/action
  service with an explicit tokenizer and chunk) builds it, the ordinary
  backfill writes the token records, and activation still requires the
  coverage and golden-query quality gates. The retired space's stored key
  drives the posting remap and the old space is retained.

### Added (retrieval: build and cut over a token-aware space from Tools, 2026-11-04)
- **Tools → Retrieval can now build a token-aware v2 space beside the active
  one.** The build dialog resolves the effective embedding profile, shows
  the tokenizer source, exactness, pinned revision, checksum and model input
  limit, warns visibly when the selection is the labelled fallback, and
  lets an admin edit the chunk budget (max tokens, overlap, max chars)
  within safe bounds. Submitting pins that profile and budget through
  `POST /admin/retrieval/spaces`; leaving token awareness off deliberately
  submits the legacy v1 char-chunk build. A half-configured tokenizer/chunk
  request is refused.
- **Spaces, runs and the tokenizer report carry the real chunker identity.**
  The space card, Audit space drawer and Audit run drawer render
  `token_aware`, the tokenizer source/exactness/revision/checksum, the model
  input limit and the chunk budget, with a runbook link. The tokenizer report
  claims `token_aware: true` only when the active space actually persisted a
  tokenizer and chunk config; a legacy active space still reports v1 char
  chunks. Migration `0097` persists the selection source; the space key is
  unchanged and no existing space is re-chunked in place. The old space
  stays retained until an explicit retire/drop.

### Fixed (retrieval: a space keeps its identity through a cutover, 2026-11-04)
- **A vector space now stores its space key on the row, so a later
  tokenizer/chunker version can never change what an existing space is.**
  Builds stamp the key once; activation, the posting-remap job and the space
  status read compare that stored value verbatim instead of recomputing it
  from the row fields. Migration `0095` backfills every existing space with
  its v1 key (and drops the column cleanly on downgrade), so the first
  post-upgrade cutover still invalidates exactly the semantic mappings that
  recorded the old key. No chunk, token-column, token-aware write or
  `space_key` v2 change in this slice.

### Added (retrieval: pinned HF tokenizers and open-source mappings, 2026-11-04)
- **Tools → Retrieval can now resolve verified open-source embedding
  tokenizers instead of only the fallback.** Curated profiles for nomic,
  mxbai, bge, Qwen3-Embedding and multilingual-e5 carry the Hugging Face
  repository, pinned revision, `tokenizer.json` SHA-256, license and source
  link. A known family that cannot be fetched honestly (currently gated
  `embeddinggemma`) is listed as an unavailable preset and stays visibly on
  the fallback; unknown models are never guessed from their name.
- **Admins can fetch a pinned Hugging Face tokenizer as a bounded job.** The
  editor takes a repository, a full 40-character commit and the expected
  checksum; **Fetch tokenizer** queues an audited `tokenizer_fetch` job,
  shows its progress, and fills the verified SHA-256 for saving. Downloads
  are host/file allowlisted, size-capped, redirect-checked, checksum-verified
  and cached by content hash under the instance data directory. Nothing
  downloads on a page load, request path or boot.
- **`hf_tokenizers` loading is exact when the asset is cached and honestly
  approximate when it is not.** The service verifies size and SHA-256 before
  parsing the Rust `tokenizers` JSON, supports count/encode/decode, and keeps
  the bounded LRU. A missing/corrupt asset degrades to the labelled
  heuristic; `sentencepiece` remains reserved and unshipped.
- The family retrieval-ops contract gains the non-space `TOKENIZER_FETCH` job
  vocabulary and the `vector.tokenizer.fetch_requested` / `.fetched` /
  `.fetch_failed` audit events. This remains settings only: no token-aware
  chunk write, `space_key` change or cutover (plan 52 T3).

### Added (retrieval: embedding tokenizer profiles, 2026-11-04)
- **Tools → Retrieval now resolves an embedding model's tokenizer and limits
  by precedence: admin override → curated catalog → conservative fallback.**
  The Tokenizer & limits card shows the source, exact flag, max input tokens,
  per-request batch item/token limits and the default token chunk
  (tokens/overlap/chars), with a visible warning when no curated or admin
  profile matches. An admin can save a bounded override for a
  provider-class + model pair, or reset it to the curated profile.
- **The build-space form previews the same profile** for the provider/model
  being entered, so a fallback is visible before a space exists. The existing
  provider/model/dimension controls are unchanged.
- **Curated profiles are the three usable OpenAI embeddings**
  (`text-embedding-3-small`, `text-embedding-3-large`,
  `text-embedding-ada-002` → bundled `cl100k_base`). Unknown, Ollama and HF
  models stay visibly fallback — a model name alone never selects an exact
  tokenizer, and provider class + model is the key.
- **A new `embedding_model_profiles` table** (PG + SQLite, typed scalar
  columns, no JSONB) holds the admin override; changes are audited as
  `vector.model.changed`. This is settings only: no existing chunk, token
  column, record or space is rewritten, and token-aware writes/cutover stay
  in plan 52 T3. Profile changes apply to future spaces.

### Added (retrieval: live indexing progress, 2026-11-04)
- **Vector reindex/backfill runs now show real indexing progress instead of a
  bare percentage.** Tools → Retrieval recent runs, Audit → Retrieval → Runs
  and the run drawer render a progress bar with processed / total documents,
  pending chunks (marked *estimated* when the corpus-wide chunk total is not
  known), embedded/skipped/failed documents and chunks, measured tokens and
  embed calls. Document totals are exact at scan start and are carried across
  chained reconcile continuations, so the bar never resets mid-backfill.
- The counters live in a bounded `background_jobs.progress_detail` document
  written in the same per-document progress UPDATE as `progress`/`stage`
  (no extra write, no ids or text). The detail is pruned when the final run
  `result` commits; the result stays the authoritative audit record.

### Added (retrieval: tokenizer/source truth, shadow only, 2026-11-04)
- **Tools → Retrieval now shows which tokenizer counts the active space's
  text, whether it is exact, the model input limit and the current
  char-chunk budget.** The card also shows the measured char-vs-token spread
  for English, Greek, German, CJK and code/markdown plus a bounded sample of
  the real corpus. It is read-only evidence: no chunk, token column, space or
  stored record is written.
- **Exact `tiktoken` counting ships for the curated OpenAI embedding models**
  (`text-embedding-3-small`, `text-embedding-3-large`,
  `text-embedding-ada-002` → `cl100k_base`). The BPE asset is bundled and
  checksum-verified, so counting never touches the network. Every other model
  is visibly labelled as the conservative UTF-8/codepoint fallback — never
  silently treated as exact.
- **A canonical family `tokenizer_contract`** pins the tokenizer vocabulary,
  the exact/fallback law, pinned serialization/cache keys and the
  `ChunkConfig` bounds (`overlap < max/2`, fit after prefixes and safety
  margin). It is additive: `space_key` and `IndexRecord` are unchanged until
  the token-aware chunking wave.

### Fixed (filter rails: one template, one independent scroll owner, 2026-11-04)
- **The filter side panel now looks and scrolls the same on `/postings`,
  `/catalog`, `/companies`, `/autopilot` and `/rankings`.** Every rail renders
  through the shared `FilterRail` shell — header (title, live active count,
  **Clear all**) and the shared library `SearchInput` — with the page's
  sections as children. The shell is transparent and borderless, so the bordered filter
  sections are the only boxes and the panel no longer reads as a card nested
  inside another card.
- **The catalog search moved into the rail**, above the collapsible sections,
  matching `/postings`, `/companies` and `/rankings`; the results column now
  starts with the family drill chips and the count/sort strip.
- **Only the rail scrolls, and only where it should.** Scroll ownership now
  lives in `.ca-stats-rail`: above 64rem of page width the rail sticks below
  the app header and scrolls on its own; below that the card stacks in normal
  page flow. The old per-page `sticky`/`max-h`/`overflow` utilities put a
  percentage `max-height` scroll box inside an auto-height aside, so the box
  never actually scrolled — `/postings`, `/companies` and `/autopilot` behaved
  differently from `/catalog`.
- `Section` and the tri-state chips now use the semantic `--as-*` tokens
  everywhere; the last hard-coded `slate`/`primary` filter chrome is gone. The
  dead legacy feed `FilterRail` component was removed.

### Fixed (desktop: the embed audit write no longer re-locks the index, 2026-11-04)
- **The inline vector index no longer stalls the API for 30 seconds while
  writing.** The embedding call audits itself by flushing an `ai_generations`
  row into the caller's session — which takes SQLite's single writer lock after
  the pre-index release, so the store's own connection still waited the busy
  timeout and the rescue degraded to overlap-only. The indexer now releases the
  session again between the embed and the store write (SQLite only; Postgres
  keeps one transaction), so the document lands and the semantic rescue works.

### Fixed (profile: legacy bare link URLs no longer 500 the profile, 2026-11-04)
- **The profile page loads again when a stored contact link has no scheme.**
  Profile links require an `http(s)` URL, but rows written before that rule
  (or by a hand-edited local profile) carry bare hosts such as
  `github.com/x`; the read validates the stored JSON, so the whole profile
  endpoint answered 500. A data migration (`0092`) prefixes `https://` on any
  link URL without a scheme and leaves already-schemed links untouched — the
  read stays strict, the stored rows are now legal.

### Fixed (desktop: the inline semantic index no longer freezes SQLite, 2026-11-04)
- **Desktop: a posting's inline semantic index write no longer deadlocks the
  database.** The vector store commits through its own connection and SQLite
  allows one writer, so the rescue now commits the caller's pending
  transaction before indexing (Postgres keeps the single transaction). Before
  this, every inline rescue waited the 30s busy timeout, stalled the API while
  it waited, and degraded the mapping to overlap-only; now the document lands
  in milliseconds. The caught failure still logs one info line, with the
  traceback moved to debug.

### Changed (catalog layout — the /postings template and readable cards, 2026-11-04)
- **`/catalog` now uses the `/postings` page template**: a filter rail on the
  left, the results in the middle and a recent-searches rail on the right.
  Below 64rem of page width the filter card stacks above the results and the
  recent panel follows them. The separate **Job families** navigation list is
  gone — the filter rail's **Job family** section (live counts + a
  select/clear cycle; families are include-only) is the one family surface,
  and the `family` URL parameter is unchanged, so old links still filter.
- **Result columns follow the results column's own width** (`ca-card-grid`:
  1 → 2 at 32rem → 3 at 54rem), never viewport breakpoints — the shell rails
  and the chat dock no longer crush cards into per-word wrapping. On
  `/catalog` that is 2 cards of ≈340px in the three-column mode at 1440px
  (rails narrowed to 190-210px) and 3 cards of ≈320px when the page stacks
  at 1280px.
- **Catalog cards adapt to their own width**: the open-roles count and salary
  band are one node that reads as a leading rail on wide cards and as one
  inline strip above the body on narrow cards. The catalog type floor is now
  11px (11px kickers, 12px meta/footer, 12.5px family), titles wrap to two
  lines instead of truncating, descriptions clamp to three lines, and skill
  and badge chips never wrap inside their label (a `max-w-[12rem]` truncate
  guard keeps long labels in one line).
- **Recent searches moved to the right rail**: the panel keeps at most four
  real records and prunes `filters only · 0 results` rows; applying a record
  restores both the query and its job family. Rankings is unchanged.

### Changed (catalog cards and filters — posting anatomy and a URL-driven rail, 2026-11-04)
- **Catalog job cards now carry the facts a student acts on**: a metric rail
  with the job's **open live-role count** and **salary band**, `CardMeta`
  facts (education, typical experience, contract, travel, schedule cues, work
  hours), required **skill chips with their levels** (skill peek included),
  the work-style/physical summary and interests. Cards render only facts the
  job has; the compact density keeps the rail and skills for narrow
  containers. The footer's **"N open roles →"** link opens
  `/postings?job=<code>`.
- **`/catalog` gained a full filter rail in the `/postings` grammar**:
  tri-state include/exclude chips with live facet counts, skills with
  per-skill and global minimum levels plus any/all mode, interests,
  education, demand, salary band, contract, schedule, travel, experience,
  environment and a **has open roles** flag. A zero-count value is disabled;
  the header strip carries the result count, removable active chips,
  **Clear all** and the sort (title, demand, salary, open roles, family).
  The URL is the state and the family nav writes the same `family` parameter.
- **`GET /api/v1/jobs` returns a page DTO** (`items`, `total`, `facets`)
  instead of a bare list, with the new filter axes and **`open_roles`**
  filled by one grouped aggregate per page. The detail endpoint leaves
  `open_roles` empty. The frontend client and every consumer moved in the
  same change.
- **`/postings` gained a `job` axis** mapping a catalog job code to its
  mapped postings, with a bounded `job` facet — the destination behind the
  catalog card's open-roles link.

### Added (per-posting retrieval status — admin detail row and debug card marker, 2026-11-04)
- **A posting's own page now tells an admin whether the semantic index has
  reached it**: one line under the facts with the state (Indexed, Indexed ·
  text changed since, Not indexed, Index incomplete or Semantic index is
  off), the active space's name, model, dimension and backend, and the
  record count, linking to Tools → Retrieval. A failed read says “status
  unavailable” instead of hiding. The state is computed at read time from
  the existing vector tables — no schema change, no new `PostingOut` field.
- **Operators can opt into a per-browser debug marker**: Settings → Tools →
  Retrieval gains a switch that draws a small state dot on the `/postings`
  cards (one batched read per page, never per card). The flag lives in this
  browser only; it is not server state and changes nothing for a normal
  user.
- **New admin endpoint** `GET /api/v1/admin/retrieval/documents/status`
  (`kind` + up to 50 `source_ids`) returns the five-state enum with record
  counts and space facts — aggregates only, never document text. Empty or
  oversized id lists are a 400 rather than a silent truncation.

### Added (retrieval operations — operator runbook and doc links, 2026-11-04)
- **The vector-index operations now have a developer runbook** at
  `docs/dev/retrieval-ops.md`: where Tools → Retrieval and Audit →
  Retrieval live, how to reindex by kind/view/since and read a run result,
  the build → backfill → coverage+quality gate → activate → remap →
  retire/drop sequence, the four maintenance actions, idempotency keys and
  the one-active-run-per-space lock, stale-heartbeat recovery, the ten alert
  kinds with their dedup/recovery and manage URLs, honest cold/degraded
  states, the no-raw-text rule and a troubleshooting table. The family
  contract remains `the family retrieval-ops.md standard`.
- **The user settings page now deep-links the exact surfaces** —
  `/settings/tools?section=retrieval` and
  `/settings/audit?tab=retrieval&section=overview` — and names the cold and
  degraded states (“never reconciled”, “not sampled”, lexical-fallback
  reason) instead of leaving them implicit.

### Changed (retrieval operations UI — responsive and accessible, 2026-11-04)
- **The Audit → Retrieval and Tools → Retrieval surfaces now hold up on a
  phone**: the eight-section strips scroll instead of clipping their labels
  (the selected section scrolls into view from a deep link), wide tables are
  keyboard-focusable horizontal regions, and section-card actions stack under
  the card header on narrow screens instead of squeezing the title/description.
- **Clickable run, space and golden-query rows now expose a real labelled
  button** for keyboard and screen-reader activation (row clicks still work),
  drawers keep their accessible title/close label and return focus to the row
  that opened them (or the active section for a `?detail=` deep link), and the
  usage budget bar reports as a progressbar.
- **The empty-store Quality section reports an honest “no vector space yet”
  state** instead of surfacing the API's validation error, and notification
  kind rows give each “Manage” link the kind's name as its accessible label.
  The notification kind matrix keeps its first column readable on a phone.

### Added (retrieval operations — the Audit observation tab, 2026-11-03)
- **Audit → Retrieval is the read-only observation tab**: URL-addressable
  sections (`?section=overview|spaces|runs|quality|query-health|failures|usage|changes`)
  cover spaces and backend/model, coverage, query latency and degradation,
  run stage/progress/result counters with bounded failed ids and truncation,
  the versioned golden-query compare and bad-match ids/scores, failure groups
  by embed/indexing/cutover/maintenance, embed usage and budget versus usage,
  and the `vector.*` change trail. `?detail=<id>` opens the matching run,
  space, golden-query or failure drawer.
- **Retrieval adds a 90d window preset** without widening the existing audit
  endpoints; the change trail caps at 30d and says so. The AI ledger task
  filter is URL-synced (`?tab=ai&task=embed`) for alert and quality deep
  links.
- **Notification-kind rows now expose their existing `manage_url`** as a
  link, so retrieval alerts point at the exact Tools/Audit section instead
  of a second preference UI. The tab is strictly read-only: cancel, retry,
  reindex and lifecycle hand off to Tools → Retrieval.

### Added (retrieval operations — the Tools management surface, 2026-11-03)
- **Tools → Retrieval is the vector-index management surface**: an active
  space card (honest backend label, model/dimension, health, coverage and
  the coverage/quality gates), a bounded reindex form by kind/view/since
  with budget and document limit, active/building/retired space rows with
  build/activate/retire/drop (typed name), index maintenance with dry-run,
  the golden-query quality compare, and a danger zone that exports aggregate
  status JSON and deletes retired spaces. Every mutating action sends an
  `Idempotency-Key`; a 409 gate refusal keeps its structured payload and
  gate reasons. A queued reindex is reported as queued (never as finished)
  and links observation to Audit → Retrieval.
- **The Taxonomy embeddings card keeps only mapping-behavior switches** and
  links the store operations to Tools → Retrieval; the Failures-tab
  embeddings maintenance link now points there instead of the AI page.
- **`tools.retrieval` is aligned in the family settings map** (career
  products block + `TOOLS_TAB_SECTIONS` + the pinned conformance test), and
  the canonical map is re-vendored byte-identically.

### Added (retrieval operations — the alert layer, 2026-11-03)
- **The ten retrieval alerts now reach admins through the notification
  funnel**: coverage below the gate, failed and stalled runs, a quality
  compare below the floor, query p95 over budget, an excessive degraded
  share, an unassigned embeddings task, a missing pgvector index, an
  exhausted token budget and a retired space past its drop grace. Each is
  boot-seeded with its contract threshold, dedup scope and daily cap, and
  points at the real Tools/Usage/Audit destination.
- **Dedup recovers instead of silencing forever**: an alert whose condition
  clears releases its dedup key, so a later recurrence notifies again; a
  still-true condition is not repeated inside the dedup window. Every
  payload carries ids, counts, scores and reasons only — never document,
  query or prompt text.
- **The evaluator is a bounded system job**, `retrieval_alert_sweep` on a
  five-minute schedule: one pass reads the latest snapshots, recent runs,
  the 15-minute rollups, the persisted quality compare and the token budget,
  never the corpus or the full history. Missing kinds, muted recipients and
  a cold/empty store fail soft. Migration `0091`.

### Added (retrieval operations — the admin action API and its runtime guards, 2026-11-03)
- **`/admin/retrieval` now has the only retrieval write seam**: reindex,
  cancel/retry, build/activate/retire/drop a space, typed maintenance
  (index rebuild, vacuum, orphan sweep, retry failed documents) and the
  golden-query quality compare. Every action is admin-only, CSRF-protected
  and rate-limited by the existing middleware, and audited under the
  `vector.*` group.
- **Idempotency is persisted, not assumed**: an `Idempotency-Key` replay
  within 24 hours returns the original run; reusing the key with a different
  body is a 409. Bulk runs take `vector_space:<id>` and one active run per
  space is enforced at the database, so two admins cannot race a reindex.
  A stale-heartbeat reaper fails a crashed `running` run after 15 minutes,
  releases its lock and records `vector.run.stalled` instead of blocking the
  space until restart.
- **Activation now needs coverage and quality**: the pre-cutover compare
  scores the versioned golden-query set on the active and building space
  (recall/precision@k and per-query misses, no query text in the response)
  and its result is stored on the cutover run, so the activation decision is
  reproducible. A missing golden set is an honest refusal, never a fabricated
  score.
- **Maintenance is dialect-aware**: `REINDEX INDEX CONCURRENTLY` and
  `VACUUM` run on an AUTOCOMMIT PostgreSQL connection; SQLite uses its
  `VACUUM` path. A linear desktop store reports the action as skipped rather
  than pretending it ran.

### Added (retrieval operations — the admin read API and its data checkpoint, 2026-11-03)
- **The admin retrieval surface now has a composed read API** under
  `/admin/retrieval` (admin-only, desktop owner included): instance
  `overview`, per-space `spaces` and `coverage`, `runs` and `runs/{id}`,
  `quality`, `query-health`, `failures` and `usage`. Every response is an
  explicit state — `ok`, `empty`, `never_reconciled`, `not_sampled` or
  `no_golden_set` — so a space that was never reconciled reports “never
  reconciled” instead of a fake 0 %/100 %.
- **`ai_generations` now carries caller-supplied retrieval tags**
  (`metadata` plus a schema-version sibling): embed calls record the space,
  kind, view and chunk index they served, and embeddings are attributable in
  the usage and query-health reads. No prompt, document or query text is
  selected or returned by any retrieval read.
- **`background_jobs` now has `idempotency_key` and `lock_key`** with
  active-status partial unique indexes — the database-level request-replay
  and one-active-run-per-space invariants the Q1b action API will use.
  Migration `0090`.
- The vendored family retrieval-operations contract
  (`app/storage/retrieval_ops.py` + its fixture table) is now in the tree,
  byte-identical to the dev canonical and covered by a contract test.

### Added (job detail — similar jobs and live postings, 2026-11-03)
- **`/jobs/:code` now shows two read-only rails: similar catalog jobs and
  live postings for this job.** Each card opens a per-view drawer with the
  overall score, source and the cosine behind each text view, and links to
  the full job or posting. Both rails load after the job without blocking
  its render; an empty or failed rail hides itself instead of breaking the
  page. When the vector match is unavailable the cards fall back to the
  deterministic skill-overlap/catalog lists and say so, with the structured
  reason.
- **Live posting matches now carry `per_view`,** so their drawer shows the
  same per-view detail as similar jobs; the catalog fallback reports an
  empty breakdown.

### Changed (catalog matching — mapping controls and the deferred pass in the UI, 2026-11-03)
- **Settings → Taxonomy → Relations now exposes all three mapping switches
  side by side:** job proposals, semantic rescue (default ON) and semantic
  rerank (default OFF), each read from the API per decision and saved
  through the existing settings endpoint — no restart.
- **A job proposal whose semantic stage was deferred shows a pending chip
  and reason** instead of pretending the decision finished. Re-decide still
  runs, then says whether it recorded only the deterministic decision or
  also queued the semantic pass and disables itself to prevent duplicate
  clicks; **Check again** reloads the list once the worker settles. Manual
  and terminal 409 messages are shown verbatim.
- **The frontend dependency `@neuronection/assistant-ui` moved to 0.78.0**
  (ModalContent padding rhythm, `SwitchRow.hideLabel`), and the posting card
  menu uses the library's current `ContextMenuItem` API (no local fork, no
  separator variant).

### Changed (catalog matching — the semantic pass moves off the request path, 2026-11-03)
- **Ingest, extract, retag and admin remap now decide deterministically and
  defer the semantic rerank/rescue to one background pass per posting.** The
  request path no longer embeds or matches a posting: it writes the
  deterministic verdict, records `mapping_signals.semantic_pending` with the
  reason, and queues one single-posting `POSTING_REMAP` job in the same
  transaction (deduplicated across queued/running jobs). The worker re-decides
  with both semantic stages and overwrites the trace; it never queues another
  pass. With both semantic switches off — or when no stage would run — no
  marker, job, embed, index or match happens, and the deterministic decision
  is unchanged. Manual and terminal postings are never queued or overwritten,
  and the cutover batch mode of `POSTING_REMAP` is unchanged.
- **A committed local benchmark proves the switch-off path is zero-cost**:
  over 40 request decisions, 0 index/match calls and 0 jobs with both switches
  off, and 0 index/match calls with exactly one deduped job when the stages
  are needed. Local timings (2.21 ms p50 / 2.46 ms p95 off, 2.66 ms p50 /
  3.56 ms p95 on) are deterministic fixture timings, not provider latency.

### Added (catalog matching — rerank kill switch, calibration sweep and expanded golden set, 2026-11-03)
- **The bounded semantic rerank is now behind its own per-decision kill
  switch, `catalog.semantic_rerank`, default OFF.** It is independent of
  `catalog.semantic_rescue`: turning rescue off leaves the rerank available
  and turning the rerank off leaves the rescue available. With the rerank
  switch off there is no rerank call and no rerank candidates/provenance
  beyond the deterministic mapping, so an unconfigured deployment behaves
  exactly as it did before the rerank landed. The switch is exposed in the
  admin mapping-settings GET/PUT payload and generated OpenAPI/frontend
  types; no UI card ships in this slice.
- **The golden mapping corpus grew from 17 to 164 cases over 123 jobs and 13
  families.** It keeps the P2b slice and adds synthetic clear matches, wrong
  deterministic winners, below-threshold lifts, margin/threshold abstentions,
  delta/blend boundary cases, misleading semantic signals, draft-gated
  candidates, family-only (S3-pending) rows, no-shared-skill rows, manual rows
  and terminal postings. All data is public/synthetic; no private-integration
  or scraped personal data is present.
- **A committed calibration sweep measures the full policy matrix**
  (`τ_job ∈ {0.34, 0.40, 0.45}`, `δ ∈ {0.05, 0.08, 0.10}`, blend
  `0.75/0.25`, `0.70/0.30`, `0.80/0.20`, K=25 fixed) on the expanded corpus,
  with precision@1, family recall, abstention, candidate recall@25/@200 and
  a compact failure breakdown. On the measured corpus the shipped
  `0.34 / 0.08 / 0.75-0.25` point scores precision@1 1.0, family_recall@1
  1.0, abstention 0.194 and candidate recall 1.0, and is the recommended
  point. The recommendation is **advisory**: the live constants stay
  unchanged until the owner ratifies them.

### Added (vector retrieval — embedding-space lifecycle and the real cutover, 2026-11-03)
- **A model or dimension change is now an operable cutover, not an in-place
  rewrite.** `VectorSpaceLifecycleService`
  (`backend/app/services/vector_space_lifecycle.py`) builds a `building`
  space beside the active one, provisions its physical table off the request
  path, backfills it through the ordinary bounded reconcile writer (a
  `VECTOR_RECONCILE` payload now accepts `space_id`, and coverage snapshots
  are stamped against that space), and activates it only after the physical
  index and the latest coverage snapshot of every selected kind clear the
  configurable gate (default 99.5%). Activation flips active/retired in one
  transaction, enforces one active space per name and, when there was a
  previous space, calls `invalidate_mapping_space` with the retired key —
  the `POSTING_REMAP` hook is no longer dead. Manual and terminal mappings
  stay untouched.
- **Non-interactive space operations.** `scripts/vector_spaces.py` exposes
  `list`, `status`, `build`, `backfill`, `activate`, `retire` and `drop`.
  `backfill` only enqueues the job; `drop` only accepts a retired space,
  after a seven-day grace period or with `--force --confirm <name>`, and an
  active space can never be dropped. The plan-51 HTTP action API wraps this
  service rather than duplicating it.

### Added (catalog matching — bounded semantic rerank and mapping provenance, 2026-11-03)
- **Ambiguous catalog decisions get a bounded semantic rerank.** The
  deterministic weighted skill overlap remains the gate and the only
  decision score; where its outcome is ambiguous (best below the job floor
  or a runner-up margin under 0.08), the new stage-2 rerank scores only the
  deterministic candidate set (top 25) against the posting with the
  job↔posting match and applies plan 164's pinned
  `0.75·deterministic + 0.25·semantic` blend. A rerank is accepted only when
  its top candidate clears the job floor with the margin, so semantic can
  reorder a decision but never introduce a candidate or map a gated-out
  row. It is recorded as `semantic_rerank`, distinct from the existing
  plan-185 `semantic` rescue; every embedding/index failure degrades to the
  deterministic verdict.
- **Every automatic mapping now records versioned provenance.**
  `job_postings.mapping_version` and `mapping_features` (migration `0089`)
  carry the top candidates with deterministic/semantic/blend scores, shared
  taxonomy keys, per-view scores, the pinned policy thresholds, the
  embedding `space_key` and any degradation reason — bounded to five
  candidates and twenty shared skills, four decimals. The existing
  `posting_facts.mapping_signals` trace is unchanged and gains a `rerank`
  block.
- **Space cutover invalidates semantic mappings through one seam.**
  `invalidate_mapping_space(space_key=…)` enqueues a bounded
  `POSTING_REMAP` job over rows whose method is `semantic`/`semantic_rerank`
  (never `manual`, never terminal postings), re-running the catalog decision
  without rewriting skill rows or firing alerts. Plan 51's space-retirement
  action calls the hook; no second sweep exists.
- **Golden mapping benchmark.** A versioned posting↔catalog fixture pins
  `precision@1`, `family_recall@1`, abstention and
  `candidate_recall@25/@200` for the deterministic baseline and the rerank,
  with the measured floors recorded in the test.

### Added (catalog matching — the semantic rescue and the job match reads, 2026-11-03)
- **Catalog jobs are indexed as documents, and postings are matched against
  them by long text.** A catalog job now composes the same views as a
  posting (summary, requirements, responsibilities, skills and a chunked
  short-description body) with pointers at the `jobs` row instead of copied
  text, and joins the `VECTOR_INDEX`/`VECTOR_RECONCILE` vocabulary (`job`).
  The reconcile backfills jobs; publishing or editing one queues its index.
- **The semantic catalog rescue is back, on the family vector store.** Where
  the deterministic weighted skill overlap misses, `decide_catalog` asks the
  new job↔posting match (bounded MaxSim on view pairs — requirements and
  responsibilities lead, body is the fallback) for candidates. Every
  candidate must pass the same shared-skill gate and be published, so a
  semantic hit can never map a job the deterministic evidence excluded;
  reruns record `top`, `threshold`, `space_key` and the per-view candidate
  scores in `posting_facts.mapping_signals.semantic`. The posting is indexed
  through the sanctioned synchronous writer first (one embed batch only when
  its content changed; a fresh install records `index_missing` until the
  index/reconcile job provisions the space — provisioning never runs inside
  an ingest request), and any embedding/index failure degrades to the
  overlap-only decision — a posting write never fails because of embeddings.
  The `catalog.semantic_rescue` run switch is back on the catalog-mapping
  settings endpoint (default ON, effective on the next decision).
- **Two job-detail reads.** `GET /api/v1/jobs/{ref}/similar` returns similar
  published catalog jobs and `GET /api/v1/jobs/{ref}/postings` the live
  postings ranked against the job, both with per-view scores and a
  structured degradation reason. A job the index has not reached yet answers
  from its composed text embedded once as the query; when the vector store is
  unavailable they fall back to the skill-overlap / already-mapped lists, and
  the posting read keeps the feed's visibility rules (live statuses, never a
  hidden posting).

### Changed (retrieval read cutover — semantic now runs on the family vector store, 2026-11-03)
- **Semantic ranking moved onto the new retrieval store, and the old
  embedding table is gone.** Explore's relevance fusion and smart-sort
  interest affinity, the autopilot by-meaning sweep and the skill-candidate
  matcher now read `vector_spaces`/`vector_documents`/`vector_records`
  through one retrieval service (query embedding → per-view search → chunk
  aggregation → weighted RRF), with pgvector/HNSW on web and sqlite-vec (or
  the exact linear fallback) on desktop. The legacy `ai_embeddings` table is
  dropped (migration `0088`): no dual read path remains. Every semantic
  degrade — no provider, a failed embed, a missing space, a dimension
  mismatch, an over-cap desktop store — falls back to the lexical/neutral
  result with a structured reason instead of an error.
- **A backfill/reconcile job fills and repairs the index.**
  `VECTOR_RECONCILE` (daily at 04:15 UTC, `system_vector_reconcile`)
  composes postings, skills and profiles in bounded keyset batches, indexes
  only the documents whose content changed (a rerun of unchanged content
  costs zero embedding calls), sweeps orphans, and writes a per-kind coverage
  snapshot once that kind's chain completes. Each run is bounded by a source
  scan limit, a document cap and an embed budget; a partial batch returns its
  cursor and automatically enqueues the next bounded batch (unless
  `auto_continue` is off), so the whole corpus is covered without loading it
  into memory. Admins can enqueue one from
  `POST /api/v1/admin/retrieval/reconcile`; operators run
  `scripts/reindex_vectors.py`. Embed spend lands on the system budget, never
  an admin's personal one.
- **Behavior notes.** The smart sort no longer embeds anything per request:
  the affinity is a stored-document similarity, and a profile the index has
  not reached yet keeps the neutral 7.0 affinity. The semantic catalog
  rescue (plan 185) is temporarily removed with the old store — it returns
  with the long-text job↔posting matcher (plan 50 P2), so the mapping
  decision is the deterministic skill overlap until then and the trace keeps
  its empty semantic block. The `template` kind had no writer or reader in
  this app (only served-kind labels in the retired status read), so it is
  dropped with the store rather than migrated. The `TaxonomyEmbeddingsCard` keeps only the job
  proposals switch (the embeddings buckets/recompute are gone with the
  store). Explore's hybrid relevance ordering is now best-first (the fused
  score replaced the inverted rank-as-score assignment).

### Added (internal — retrieval index pipeline, 2026-11-03)
- **The retrieval store now fills itself.** Versioned, pure composers turn a
  posting, skill or profile into named views (summary, requirements,
  responsibilities, skills, chunked body) with source pointers instead of
  copied text, and a `VECTOR_INDEX` background job embeds only the records
  whose content changed, keeps unchanged records, and prunes the ones that
  no longer compose. A re-index of unchanged content makes zero embedding
  calls, and a missing embedding provider reports a degraded result rather
  than failing. Admins get two read-only facts for ops — space documents/
  records/coverage (`GET /api/v1/admin/retrieval/status`) and backend,
  extension and per-space health (`GET /api/v1/admin/retrieval/health`) —
  plus `POST /api/v1/admin/retrieval/index` to enqueue one document.
  Explore, autopilot and mapping still use the existing embedding store;
  the read cutover lands next.

### Changed (internal — vector retrieval foundation, 2026-11-03)
- **Groundwork for multi-view semantic retrieval.** The database now carries
  versioned embedding-space, document and record tables (plus two bounded
  operational rollups), the app vendors the family vector contract, and a
  metadata-owning store service drives three physical backends: exact linear,
  pgvector/HNSW and sqlite-vec. Provisioning creates the per-space index
  (pgvector table + HNSW on web, `vec0` + rowid map on desktop) off the
  request path, and Alembic ignores those extension-managed objects. The
  sqlite-vec extension is now an explicit `sqlite`/`desktop` dependency.
  No existing embedding call site, ranking surface or stored vector changes
  in this step — the read cutover and the remaining `VECTOR_*` jobs land
  next.

### Added (card entity menu on /postings, 2026-11-02)
- **Filter straight from the cards.** On `/postings`, clicking or
  right-clicking a skill chip or the company name — and right-clicking a
  spec value (work mode, seniority, contract type) — opens an entity
  menu: include or exclude that exact value using the rail's tri-state
  filter language, remove it again, jump to the skill peek or open the
  full skill/company page. Excluding refetches with an **Undo** strip;
  remaining cards tint their chips with the include/exclude state. On
  the company name, Ctrl/Cmd-click keeps the native open-in-new-tab. No
  schema or API change — the menu drives the existing URL filters.

### Added (ATS catalog import, 2026-11-02)
- **Layer curated ATS catalogs over the bundled presets.** Admins can
  import preset catalogs from an operator/community **URL** or a local
  **JSON file** (schema-validated, size-capped, connector-key
  allowlisted) — imported entries merge into the preset gallery by slug
  (imported wins) and every card shows its **provenance tier**
  (bundled · operator · community · user) with a tier filter.
  Provider connection hints open the custom-source wizard prefilled.
  Fetching happens in your browser (no server-side URL fetches); the
  per-catalog **Refresh** uses conditional requests (304 = already
  latest) and reports `revision`/content changes precisely. Refresh
  never creates sources — it updates the gallery only. Stored
  instance-wide (`app_settings`), admin-scoped API.

### Changed (explore — handled postings leave the feed, 2026-11-02)
- **The feed no longer re-shows postings you've already handled.** Seen,
  applied and hidden postings are excluded from Explore by default — the
  include-hidden filter brings them back when you want the full history.
  Autopilot searches follow the same rule, and hiding a card drops it
  from the list immediately.

### Added (two-pass skill resolution, 2026-11-02)
- **Postings now read skill labels verbatim before matching them to your
  catalog.** Deep extraction runs in two passes: the first records each
  skill label exactly as the posting writes it — level, priority and its
  evidence quote intact, with no skill catalog in view — a deterministic
  matcher proposes the existing skills the label might mean, and one
  batched AI step decides per label between an offered match and a
  genuinely new skill. Exact matches skip the AI step entirely, and every
  label keeps its resolution trail (which route resolved it, the
  candidate shortlist, the verdict's confidence), so "why is this posting
  tagged X?" has an answer on the posting itself.
- **Auto-promotion gained a near-duplicate guard.** A label two different
  postings corroborate still promotes itself, but when an active skill is
  already a near-duplicate — similar wording or meaning — the promotion
  stops, the block is stamped on the proposal, and the row waits for your
  merge instead of creating a second active skill.
- **Resolution has its own admin controls.** Settings → Taxonomy →
  Relations → Resolution shows last-run and rolling match / new / block /
  replay / degrade rates, edits the candidate floors, dedup-gate bars and
  corroboration threshold, replays stored labels across up to 200
  postings after a merge or alias change, and reconciles skill
  embeddings — all without paying for the expensive first pass again.
- **Bulk replay** is exposed as `POST /admin/postings/replay` for the
  wave after a taxonomy cleanup; postings on an older extraction version
  are reported as skipped and re-extract when next needed.

### Fixed (job-proposal apply crashed on repeated skill keys, 2026-11-02)
- **Applying a job proposal whose extract mentioned the same skill twice
  (two mentions, one taxonomy key) hit the `job_skills` UNIQUE constraint
  with a 500.** Apply now keeps the best entry per key (must-have first,
  then strongest level) — one link per skill, never a 500.

### Added (hybrid catalog mapping, 2026-11-02)
- **The catalog decision is now a join of two signals.** A posting still
  maps by weighted skill overlap first (unchanged verdicts), but when the
  overlap misses, a semantic cosine ranking against the embedded catalog
  jobs can rescue the map — only with a similarity ≥ 0.6 AND at least one
  resolved skill shared with the job; draft jobs are never candidates and
  any embedding failure degrades to the overlap-only decision. Both raw
  scores and runner-ups land in the posting's `mapping_signals` facts and
  the `retag` audit row.
- **Unmatched postings become job proposals an admin can apply.** When
  the join ends unmapped and the deep extract is rich enough (a kept
  title + at least three kept skills), the posting lands in the new
  "Job proposals" queue on the Taxonomy settings page. Applying creates
  the catalog job published (slug deduped, skills from the extract with
  must-have→core priority mapping, capped at the catalog's 15-link
  contract — must-have first), maps the posting manual and embeds
  the new job — one transaction; dismissal clears the proposal with an
  explicit audit trail. Applying preselects the job family by skill
  affinity with the published catalog — only on decisive evidence (at
  least two shared skills and a clear margin over the runner-up; generic
  overlap ties leave the picker empty), and the picker offers the full
  family tree (child families included, e.g. "Technology & IT › IT
  Operations & Security"). The proposed archetype title is
  level-generic — seniority qualifiers ("Senior …") are stripped, the
  posting keeps its own title and seniority attribute, and the proposal's
  description standardizes too: the deep extract now also writes a
  2–3-sentence catalog summary in the instance's default language
  (Settings → default locale; English when unset), free of board
  scaffolding ("Job Title:" / "Job Location:" headers), and the proposal
  shows that summary — truncating at a sentence end, never mid-word.
  Re-extract a posting (its detail page) to normalize an existing
  proposal. A posting the join has since mapped (the
  "Re-decide" action) leaves the queue, and an unmapped verdict's reason
  names the signal that actually blocked it. New admin endpoints:
  `GET /admin/postings/job-proposals`,
  `POST /admin/postings/{id}/job-proposal/apply`,
  `POST /admin/postings/{id}/job-proposal/dismiss`.
- **The join is observable and steerable from Settings.** Every catalog
  decision journals its signals (method, overlap score, semantic top and
  the closest candidates) into the `retag` row the audit console already
  renders; the Taxonomy settings page gains an "Embeddings & mapping"
  card with the per-kind embedding buckets, admin recompute passes for
  postings and catalog jobs, a per-proposal "Re-decide" action
  (`POST /admin/postings/{id}/remap` — re-runs the join without re-paying
  the extract, manual mappings refused), and two run switches (semantic
  rescue, job proposals) that are read per decision — effective on the
  next decision, no restart.
- **The deep extract re-decides the catalog mapping.** After the extract
  fills skill levels on the resolved rows, the two-signal join
  runs again before the extract commits — a job published (or embedded)
  while the posting waited in the queue is picked up there. A manual
  mapping always stands, and the re-decision never touches the extracted
  skill rows. Requeued `posting_extract` jobs (plan 184 bulk reprocess)
  re-run the join through the same handler.
- **Catalog jobs are now embedded.** The admin embeddings pass gained a
  kind: `POST /admin/embeddings/recompute?kind=job` embeds every
  published catalog job (title, short description and its skill
  requirements, content-hash deduped — postings stay the default kind).
  Draft jobs never embed; the `/admin/embeddings/status` buckets show
  the new `job` kind alongside the existing ones. This is the substrate
  for the semantic catalog mapping above.

### Added (sources list country lens, 2026-11-02)
- **Your integrations, organized by country.** The job-sources list
  gained the same country lens as the preset gallery: multi-select chips
  derived from where each source came from (preset-added sources carry
  their preset's country; everything else groups under ⚙️ Custom), with
  counts and a flag badge on every preset row. A **Problems only**
  toggle isolates failing, paused and needs-secret sources in one click
  — the fastest path from "something's wrong" to the exact source.
  No schema change: countries derive from the preset catalog.

### Fixed (hide now curates /postings, 2026-11-02)
- **Hiding a posting finally removes it from the list.** The card's
  **hide** action wrote the curation marker correctly, but the explore
  query only excluded hidden postings behind an opt-in filter nothing
  sent — so the card silently stayed in place (reported on the hide
  button). Explore now excludes hidden postings **by default** — the same
  rule every other posting list already had — with `hidden_include=true`
  as the explicit opt-back-in. Autopilot drops its now-redundant
  `hidden_exclude` default.

### Added (job-source presets, 2026-11-02)
- **Find your country's sources at a glance.** The preset gallery gained
  a country lens: multi-select chips (🇬🇷 Greece · 🌍 Worldwide — counts
  per chip) derived from the preset catalog, so new countries appear
  automatically as presets land. The app language preselects the chip
  when that country has presets (Greek opens on Greece); "All sources"
  clears the lens. Chips only filter the curated presets — the global
  bring-your-own-tenant connectors stay one click away under Custom
  source, and the chip row combines with search and the ATS/Remote tabs.

### Added (bulk AI-job reprocessing, 2026-11-02)
- The admin audit console can now **reprocess failed AI jobs in bulk**: a
  new Failures preview (`GET /admin/audit/jobs/failures`) groups terminally
  failed background jobs by type × error family with dedupe/cap estimates,
  and a confirmed action (`POST /admin/audit/jobs/requeue`) requeues them
  as fresh queue rows (`requeue_of` markers in both directions) — dedupe
  against queued/running twins, 200-job cap per action, one bulk action at
  a time.
- The audit console gains the **Failures tab** (`?tab=failures`): grouped
  failure cards with the top error, window selector, an explicit confirm
  step showing counts/cap/dedupe before requeueing, an outcome summary
  (`requeued / skipped_dup / skipped_cap`), per-row requeue with a detail
  drawer, related-maintenance links (embeddings recompute, scheduled
  sweeps), and failure badges on the AI activity + Jobs tabs linking into
  Failures pre-filtered.

### Added (preset freshness + tile parity, 2026-11-02)
- Preset cards now carry **freshness signals**: a live-verified openings
  count and the verification date per tenant (all 17 ATS tenants
  re-probed on 2026-11-02 — ~530 open roles across the catalog), rendered
  as muted meta on every card; remote boards show Worldwide + verified.
- The wizard's connector tiles match the preset-card grammar and show the
  connector's own description.
- Sources created from presets keep their identity: the list card and the
  source page header show the preset logo (monogram until artwork is
  dropped into `public/presets/<slug>.svg`), and the source page header
  prefers the display title.

### Fixed (ATS integration honesty wave, 2026-11-01)
- **Remotive sources can finally sync.** Remotive's robots.txt disallows
  its JSON API (`Disallow: /api/*`), so every Remotive sync died with
  `net-denied: robots.txt disallows /api/remote-jobs` and never ingested
  anything. The connector now rides the feed robots allows
  (`remotive.com/remote-jobs/feed`) — same listings, plus the full job
  description per row (better than the old API, which truncated them).
  The optional category filter is now applied client-side (robots
  disallows `category=` URLs); existing sources keep working.
- **Failed runs no longer show "Last run —"** on the source page: a
  connector failure (robots denial, network error) now stamps the last
  run time like any completed run.
- **The "Follow my job radar" label no longer lies on feed connectors.**
  Sources created before the mode picker knew about connector
  capabilities could sit in radar mode over connectors that ingest whole
  boards (no query rotation). Such a source now normalizes to static on
  its next sync, so the label matches the behavior.
- **AI connection tests are audited.** The Settings → AI connection
  probe spends tokens like any other model call and now lands an
  `ai_generations` audit row (task `connection_test`) for both the OK
  and the failing probe, visible in `/settings/audit?tab=ai`.

### Fixed (JOIN.com connector, 2026-11-01)
- **JOIN.com postings now carry full descriptions.** The board's public
  list feed has no description field, so JOIN postings previously never
  got one — and because detail enrichment drives extraction, they never
  gained skills either. The connector now honors the same `detail_ids`
  targeted-fetch knob the enrichment funnel already sends: it fetches
  each job's own page (addressable by the list id) and reads its embedded
  schema.org JobPosting JSON-LD, so descriptions, employment type,
  salary and skills extraction land like on every other connector.
  Existing description-less JOIN postings backfill on the next
  enrichment run.

### Fixed (integrations UI audit, 2026-11-01)
- **Job-source configs are editable again.** The source page's
  Configuration tab now renders the connector's own settings form for
  every builtin source (Recruitee, Workable, RSS, CSV…) — previously only
  managed bundles had a form, so a wrong company slug or a size cap could
  not be fixed after adding the source. The list page's ⋯ menu also gained
  **Edit**, opening the source wizard in update mode.
- **The mode picker no longer promises what a connector can't do**:
  sources whose connector ingests a whole board (no search rotation) show
  the radar option disabled with an explanation, and preset-added tenants
  now start in **static** mode instead of an inert radar.
- **The "needs secret" badge only fires for required credentials** —
  optional slots (e.g. an unused bearer token) no longer paint a working
  source as incomplete.
- **Run history shows ingestion runs**: detail-enrichment ticks (the 3 ms
  "Completed · 0 items" rows) are no longer mixed into the sync history,
  where they could mask a fully-failed source.
### Added (smart discovery, 2026-11-01)
- **Daily smart digest (opt-in).** Enable **Daily smart matches** in
  Settings → Notifications and the daily job ranks fresh, unseen,
  unapplied postings with the smart recipe and notifies you — only on
  days when at least one new match exists, once per day (payload carries
  the count and date; the notification deep-links into the living smart
  view `/postings?sort=smart`). The same job prunes the smart-search
  cache (7-day TTL). Zero AI in the daily path.
- **Smart search on `/postings`.** Describe what you are looking for in
  plain language ("remote junior python roles") and the smart search box
  maps the sentence onto the real explore filters through one small
  cached AI call — the feed reruns with live facets, and an
  "Interpreted as …" chip row shows (and lets you remove) every applied
  filter. Repeat phrasings cost nothing: the mapping is cached
  cross-user, resolved against the skill taxonomy (exact names and
  aliases), and never personalized.
- **Smart sort on `/postings`.** The new **Smart** option ranks the feed
  by your fit score blended with a semantic interest-affinity signal
  (`0.65·fit + 0.35·affinity`), demotes already-seen postings (they stay
  visible, just lower) and caps the first page at two postings per
  employer. Zero AI per request: the interest signal reads stored
  embeddings, refreshed lazily only when your profile changes
  (content-hash deduped). Missing interest data, a dimension mismatch or
  an unconfigured AI provider all degrade to the neutral fit ranking —
  the request never fails. Cards show a small **Smart** chip while the
  sort is active.

### Changed (autopilot findings workspace, 2026-11-01)
- **"Dismiss all from this run"** on the run page clears that run's open
  findings from the feed in one action — cleanup, not feedback: it
  teaches the goal nothing. **Mark applied** on a finding card records a
  real application through the same path as the posting page, and the
  Applied badge appears.
- **Each run gets a full page: `/autopilot/runs/:id`.** The runs rail
  links there, `?run=<id>` deep links land on the page, and the deliver
  notification points at it — old notifications keep working. The page
  shows the step trace, the graph, the run's AI calls (admin-gated
  audit links), the "what I searched & why" timeline and the run's
  findings with a one-click "show in the feed" filter; the feed's
  finding cards open the quick-peek modal from their run/date line, now
  with an "Open full view" shortcut.
- **`/autopilot` is now a findings workspace.** The shortlist is the
  surface: a flat feed of the same job cards `/postings` uses — each with
  its evidence row (why, verified quote, must-have coverage, 👍/👎), a
  **Mark applied** button (an Applied badge appears when the posting is
  already in your applications), and run/date provenance. A **runs rail**
  on the right lists the latest runs across all goals with status, live
  findings, examined counts and tokens; the goal switcher filters the
  feed, and Flat/By-run toggles between the latest evaluation per posting
  and the full history. **The filter rail** narrows the feed server-side
  — state, dedupe, hide-applied, fit-score and must-haves floors,
  employer text, board, seniority, remote-only and posted-within, with
  self-excluding facet counts, a newest/best-fit sort and keyset
  pagination; the whole filter set rides the URL. Dismissed findings are
  hidden by default; both rails collapse on small screens. The old
  run-grouped listing with the inline timeline is replaced (the run
  detail keeps the searched-queries timeline; a dedicated run page
  follows).
### Added (job-source presets, 2026-11-01)
- **Adding a job source is now one click.** A new preset gallery (Tools →
  Connectors → *Add source*) lists verified employers and boards as
  provider cards — logo, company, provider, country — with search and
  All / Company ATS / Remote filters. Cards **multi-select**: tick as many
  as you like (already-added presets show an *Added* badge and stay
  inert) and the footer adds them all in one action, reporting per-item
  failures. Ships 12 Greek-employer tenants (Recruitee, Teamtailor,
  Workable), the three remote boards; the catalog is a JSON file with a
  contract test, and missing artwork degrades to a deterministic monogram
  until the logo is dropped into `public/presets/<slug>.svg`.

### Added (Workable connector, 2026-11-01)
- **New bundled connector: Workable careers feed** — Workable is the ATS
  behind much of the Greek product scene (Skroutz, Hack The Box, Plum,
  Epignosis, Spotawheel…), and its public careers-widget API needs no
  credentials. One source per account (the slug of the tenant's
  `apply.workable.com/<account>` URL), free like the Recruitee/Teamtailor
  feeds, with title, department, city/country, remote flag and publish
  date per posting — fetched with `details=true` so every posting carries
  its full description for skills extraction. Ships with 5 Greek tenants
  as presets (Skroutz, Spotawheel, Hack The Box, Plum, Epignosis — 130+
  open roles combined) and a captured-payload connector wall.

### Fixed (first ingest of a known employer crashed, 2026-11-01)
- A **new posting whose organization resolved to an existing org** (exact
  name match) crashed the whole sync with `ValueError: badly formed
  hexadecimal UUID string` — the change journal received the posting's id
  before the row's first flush. The preset gallery's ATS tenants exposed
  it (their employers already existed in the org catalog from other
  sources); it also affected every connector ingesting a known employer.
  New postings now get their id assigned before any journal record.

### Added (job-source presets, 2026-11-01)
- **Adding a job source is now one click.** A new preset gallery (Tools →
  Connectors → *Browse presets*) lists verified employers and boards as
  provider cards — logo, company, provider, country — with search and
  All / Company ATS / Remote filters; picking one opens the source wizard
  with the connector, company slug and display title already filled.
  Ships 12 Greek-employer tenants (Recruitee, Teamtailor) and the three
  remote boards; the catalog is a JSON file with a contract test, and
  missing artwork degrades to a deterministic monogram until the logo is
  dropped into `public/presets/<slug>.svg`.

### Fixed (blocked sources pause themselves, 2026-11-01)
- A job source that hits a **non-retryable operator-action error** — a
  provider block, a sign-in wall, missing credentials, or an unsupported
  host — now **pauses itself** with the reason on the source row and
  alerts admins once (the existing background-failure notification
  funnel). Previously the hourly schedule kept retrying an external block,
  refreshing the provider's bot score and extending it, while the ledger
  filled with identical failures. Retryable errors (empty result pages,
  rate limits) keep scheduling as before; resuming a paused source stays
  an explicit user act.

### Fixed (run status honesty, 2026-11-01)
- A radar-mode sync whose searches fail (e.g. Indeed served pages with no
  readable job cards) is now recorded as **degraded**, not **skipped** —
  every radar run carries a rotation note, and the old precedence let that
  note mask real provider errors at zero items, hiding failed runs in the
  ledger. Genuine polite skips ("radar has no keywords yet") are still
  skipped.

### Changed (sources — radar by default, card picker, 2026-10-30)
- **New job sources follow your job radar by default.** `query_mode`
  now ships a `radar` default (migration 0081, model + create/update
  fallbacks + the add-source wizard) — a fresh source rotates your
  radar's role groups instead of asking for manual keywords; existing
  sources keep their mode until you switch. The Configuration tab's
  "Search source" control is now a two-card picker (radar / static, with
  icons and accessible radio semantics) instead of a native dropdown.

### Fixed (source config guard, 2026-11-01)
- A managed bundle source can no longer be saved into a state that only
  fails at sync: the `options` passthrough is now validated against the
  bundle's own config schema when the source is created, edited, switched
  between static and radar mode, or enabled — a missing required field
  (e.g. search keywords) is a clear 400 naming the field instead of every
  run dying with `config rejected: keywords Field required`. Radar mode
  stays exempt for keywords/location (the radar supplies them per sync),
  and the source page now blocks the static-mode switch with the same
  message while the fields are still empty.

### Fixed (source display names, 2026-11-01)
- Imported job sources show their board's name: the extension manifest
  grows an optional root `title` ("LinkedIn", "Kariera.gr", "Indeed"),
  the managed import seeds it as the source's display name and keeps it
  fresh on every consented re-apply, and the posting page's
  **Open on …** button + source attribution show it instead of the
  generic connector label ("MCP script (external process)"). Admins can
  also name manual sources; untitled bundles keep the old fallback.

### Fixed (list return state, 2026-10-31)
- Opening a posting no longer costs you the list: coming back to
  `/postings` — via the browser's back button or the **All postings**
  link (and after hiding from the posting page) — keeps the filters, the
  sort, every already-loaded infinite-scroll page and the scroll height.
  The same contract now covers `/companies` and its **All companies**
  link. Actions taken on the posting keep the restored list honest
  (hidden postings drop out; read/saved state updates in place), while a
  fresh visit from the navigation still starts at the top.

### Added (market statistics stretch, 2026-10-31)
- **The posting clock** (plan 171 slice 1): `GET /postings/stats/clockwork`
  joins the market stats API — a complete 7x24 weekday-by-hour matrix over
  the shared effective-posted predicate (always UTC, stated on the wire),
  with per-cell previous-window deltas and a deterministic peak
  (ties break weekday-then-hour). Two stats tightenings ride the same
  slice: the rail sparkline is clipped to today (future-dated rows still
  count in every KPI) and the "skill lead changed" insight card now
  requires the new leader's rise to clear the trailing-baseline gate.
- **"When the market posts"** (plan 171 slice 2): the stats page renders
  the clock — a weekday × hour heat grid over the `--ca-heat-hot` token
  ramp in its own row after the volume card, zero cells muted, the
  deterministic peak ringed and named ("Busiest: Wed 09:00 UTC"), the
  weekday axis localized and hour ticks at 0/6/12/18/23, plus a
  screen-reader summary of the condensed totals. UTC is stated in the
  docs (`docs/user/market-stats.md`).
- **Chart⇄Data table views** (plan 171 slice 3): every data card on the
  stats page (volume, dimensions, salary, top hiring, the posting clock)
  grows a segmented Chart⇄Data toggle — default Chart, local state — and
  the Data view renders the same rows the card's CSV export downloads
  (the shared per-card builders), so the table is the chart's textual
  twin by construction. Backed by the assistant-ui `Table` module; the
  skills lists and the demand quadrant carry `sr-only` captions instead.
- **Custom comparison + copy link** (plan 171 slice 4): the market-stats
  comparison becomes URL state (`compare=off|previous|custom`, default
  `previous` — the old local ghost toggle dies same-commit). `custom`
  overlays an arbitrary B window beside the selected one — seeded to the
  equally-long span before A, with an inline date pair (its end
  auto-mirrors A's span; in `window=all` nothing pre-fills and a hint
  asks for both dates). The B fetch reuses A's resolved bucket and the
  overlay aligns by bucket offset — longer grids crop, shorter ones
  zero-pad, and a `compare-hint` chip names the shift; while a split is
  on, the overlay pauses with a hint instead. A too-long B window degrades
  on the API's real HTTP 400 into the same localized hint, page intact.
  The volume chart renders the B series as a dashed token line over the
  bars with a localized legend. Header gains a `Copy link` action
  (family clipboard with the execCommand fallback) with a transient
  "Link copied ✓" state announced politely.

### Added (market statistics rails, 2026-10-31)
- **Market pulse rails** (plan 170 slice 3): a consolidated stats rail now
  sits on the right edge of `/postings` and `/companies` — pulse tiles
  (new in 24h/7d/30d with deltas), the 14-day volume sparkline, rising
  skills and top sources on the postings feed; companies hiring, the
  new-companies chip, top hiring companies and the industry mix on the
  directory. Every chip that has an honest filter mapping applies it to
  the host page's URL state (posted-within, skill include, source
  include, new-companies status, industry facet), the rest render plain,
  and both rails link into the full `/postings/stats` analysis. The rail
  keys off the page column's own width (container query — chat-dock
  safe) and collapses to a "Market pulse" card above the results when
  the page is narrow.

### Added (market statistics page, 2026-10-31)
- **Market statistics page** (plan 170 slice 2): `/postings/stats`, reached
  from the sidebar (after Companies), turns the market statistics API into
  a first-class analysis page — window presets (24h/7d/30d/90d/all plus a
  custom date range), an open/all status-basis toggle, a previous-period
  comparison, the deterministic "what changed" insight cards, pulse tiles
  with deltas and a sparkline, volume-over-time charts with split
  selectors, the skills suite (top list, rising/cooling, volume ×
  momentum quadrant, category donut, level histogram, priority mix), a
  nine-dimension market-structure explorer including demand by career
  family, per-currency salary bands and histograms, the companies card,
  and the coverage + source-freshness footer. Chart marks that have a
  filter vocabulary link straight into `/postings` and `/companies` with
  the matching filters; the URL carries the whole view so analysis
  windows are shareable. Documented in `docs/user/market-stats.md`;
  registered in the feature registry (beta, with a demo-tour scene).
- **Market stats CSV export** (plan 170 slice 4): the header button downloads the
  whole loaded dashboard and every data card its own payload; cells beginning
  with `=`, `+`, `-` or `@` are quote-guarded against spreadsheet formula
  execution.

### Added (market statistics API, 2026-10-31)
- **Market statistics, computed live** (plan 170): new read-only
  endpoints under `/postings/stats/*` — pulse summary (fixed-window
  counts with deltas and a 14-day sparkline), overview with deterministic
  "what changed" insight cards and data-coverage chips, volume over time
  with the previous-period comparison, skills demand with rising/cooling
  trends, market-structure breakdowns (including demand by career
  family) and per-currency salary bands — plus `/companies/stats/*`
  (companies hiring, new companies, top hiring, industry mix). Every
  count carries an explicit status basis (open vs all) and its delta
  against the previous window of equal length, and a freshness footer
  names stale or paused ingestion sources. The pages and rails that
  surface these numbers land with the frontend slices.

### Changed (market statistics groundwork, 2026-10-31)
- **One posted-date truth across the postings surfaces** (plan 170): the
  "posted within" windows of the explore feed, the filter-spec search
  (`POST /postings/filter`), the RSS saved-search feeds and the explore
  date facets now read the effective posted date — the market date, or
  the ingestion date when the source never supplied one — instead of the
  market date alone. Postings without a market date no longer fall in no
  window; they surface by the date they were ingested, so "new in the
  last 7 days" finally matches what the feed shows. The RSS wire
  vocabulary keeps its `1d` key (translated to the shared `24h` window).

### Added (autopilot profile usage, 2026-10-31)
- **Per-goal profile controls** (plan 169): every autopilot goal gains a
  "What the autopilot uses from your profile" section — six toggles
  (skills, education & certificates, languages, location, experience,
  lifestyle constraints) plus a stage source (your profile or the goal's
  seniority). Defaults reproduce today's behavior; a live preview shows
  the effective snapshot ("Skills: react, python · Stage: student …")
  while you edit, each goal card carries chips for the inputs you
  switched off, and the run detail's Inputs panel shows exactly which
  profile inputs a run used. Disabled inputs score neutral instead of
  penalizing, and the search itself honors them.

### Changed (autopilot profile usage, 2026-10-31)
- **Disabled profile inputs stop dragging scores down** (plan 169): a
  goal-run's fit scoring neutralizes exactly the toggles you switched
  off — a disabled dimension or prerequisite reads a neutral 7/10 with a
  visible "disabled for this goal" note, prerequisite sub-scores merge
  over the inputs still in play (switching one off can only raise or
  keep the merged score), and the goal's seniority selection can drive
  the career stage (`stage_source=goal`: intern→student,
  junior/mid→early career, senior+→experienced). The search windows,
  the ranking, the sweep recall and the findings all rank on the
  goal-adjusted score; the posting-detail card and chat "my fit" keep
  showing the canonical score, and match estimates ignore the toggles.
- **The planner honors the same toggles** (plan 169): disabled profile
  inputs are dropped from the planner's context (with everything off it
  plans from your goal text and the job-market vocabulary alone), your
  languages join the context when enabled, and the run trace's Inputs
  panel shows exactly which profile inputs a run used. Autopilot
  explanations never cite a dimension you switched off as a strength or
  a weakness.

### Added (autopilot run trace, 2026-10-31)
- **Every autopilot call is now linked to its run in the AI audit ledger**
  (plan 168): plan, replan, curation and the semantic-sweep embedding call
  record which run and stage they served, so the `/settings/audit` run-id
  filter works for autopilot like it already did for CV runs.
- **Each run now persists a durable step trace** (plan 168): plan → search
  → filter → replan → evaluate → graph sweep → budget guard → curate →
  deliver record timing and argument/output summaries on the run row —
  surviving restarts and checkpoint pruning — including failed and
  cancelled runs, which used to lose everything.
- **`GET /autopilot/runs/{run_id}` opens one run's detail** (plan 168):
  the step trace, the graph's node list, the run's AI calls (metadata
  only — no prompt text), its findings and its timeline, addressed by id
  so runs beyond the 30-row history resolve. A foreign and a missing run
  answer the same 404.
- **The Autopilot page opens any run in a detail modal** (plan 168): a
  "Details" action (or `?run=<id>` deep link) shows the step-by-step trace
  with each step's arguments and outputs, the replan branch, the graph
  strip, the run's AI calls — with a "View call" link into the audit
  ledger for admins — and its findings. Pre-trace runs fall back to the
  search timeline.
- **Optional OpenTelemetry span export** (plan 168): opt in per
  environment with `CAREER_OTEL_EXPORT=console|otlp` (plus
  `CAREER_OTEL_ENDPOINT` and `CAREER_OTEL_SERVICE_NAME`, an infra knob
  like `CAREER_MOCK_AI` — install the new `otel` extra). Off by default;
  without the extra every span is a no-op, so desktop stays zero-setup.
  Spans (`autopilot.run`, `autopilot.node` on every graph node including
  `deliver`, `llm.call`) carry run/node
  metadata only — never prompt or output text — and a misconfiguration
  degrades to disabled with one warning, never a crash.


### Changed (autopilot retrieval quality, 2026-10-30)
- **Autopilot plans from your profile and searches by keyword** (plan 158):
  the planner now sees your skills (plus the taxonomy skills around them),
  education level, location and target seniority, and it writes keyword
  variants that match titles and employers — instead of one
  natural-language phrase that matched almost nothing. The plan prompt also
  lists the real explore vocabulary, so variants stop inventing filter keys
  and being dropped. A literal `%` or `_` in a search phrase is matched
  literally instead of acting as a wildcard, and the keyword axis (a list of
  terms, any of which may match a title or employer) now applies to every
  search that uses it — it was parsed but never applied, so keyword variants
  silently matched everything.
- **Your must-terms are a guarantee, not a hint** (plan 158): a shortlist
  is ordered by must-term coverage first and fit second, so a posting that
  matches what you said you must have always outranks a higher-scoring one
  that matches none. Each finding's card shows its coverage (for example
  "Must-haves 2/3"), its evidence records it, and the curator weighs it when
  writing the explanation.
- **Autopilot looks deeper and wastes less work** (plan 158): each search
  variant now ranks a 200-posting window (40 examined per variant) instead
  of 125, the curated pool widens with the goal's shortlist size, and the
  windows hold fresh postings only — seen, applied and hidden vacancies no
  longer consume slots before the filters drop them. Runs also stop
  computing the explore sidebar facets they never render, and the timeline
  shows how many postings each search examined next to its total.
- **Autopilot broadens once instead of coming back empty** (plan 158): when
  a run's filtered pool is thinner than the shortlist size, one bounded
  replan relaxes the wording and widens the scope (never-terms stay
  respected) and searches again; the timeline shows the broaden step with
  the queries it chose. A run whose budget is already spent skips the extra
  call, so a capped goal still ships its deterministic findings.
- **Skill filters can widen over the curated skill graph** (plan 158):
  explore, the chat's `search_postings` tool and saved searches accept
  `skill_expand=off|down|related` (default `off`, so nothing changes unless
  asked). `down` also matches sub-skills and synonyms of a listed skill;
  `related` additionally walks related concepts. Exclusions only ever widen
  the precision-losing mode never widens what you banned.
- **Autopilot also searches related roles** (plan 158): the strongest mapped
  matches seed a one-hop walk over the catalog's curated
  `similar_to`/`alternative_to` edges, and open postings for those neighbour
  roles join the pool — deterministic, no embeddings and no AI, so it works
  on the desktop profile too. The same gates (open, unseen, never-terms,
  cooldown) apply, and a catalog without relations simply adds a no-op
  timeline entry.
- **The Autopilot graph is documented as a reference flow** (plan 158): the
  developer docs now carry its topology, the candidate funnel with the real
  bounds, the checkpointed state channels, the three recall signals (keyword,
  semantic, curated job relations) and the budget/abort routing table, plus a
  plain-language diagram on the user page. A docs-truth test pins every
  number and node name to the code, so a stale diagram fails CI.
- **Autopilot also searches by meaning** (plan 158): one semantic pass over
  the posting embeddings already stored adds vacancies whose wording never
  matches a keyword variant. It is a recall source, never a bypass — every
  semantic candidate passes the same open/seen/never-term/cooldown gates, and
  a missing or failing embedding simply leaves the keyword results intact.
  Coverage grows as postings get embedded (admin recompute today).
### Changed (filters — excluded picker chips, 2026-10-30)
- **Excluded skills and organizations now look excluded**: the chips of
  the "Excluded skills" and "Exclude organization" pickers render in the
  same rose as the tri-state exclude chips (with the `−` marker) instead
  of the picker's default accent, so one value reads the same however it
  was excluded.

### Added (postings — presets, 2026-10-30)
- **Saved views are one click away**: a preset bar above `/postings`
  results saves the whole search (text, facets, state toggles, sort) as a
  named chip. Chips re-apply on click and highlight when active; the `⋯`
  menu shows what the preset holds and offers **Update with current
  filters**, **Rename** and **Delete** (confirmed). Saving a view that
  already exists updates it instead of duplicating; names are unique per
  user.
- Presets are **saved searches** (`search_history.name`, new
  `PATCH /me/searches/{id}`), so the existing scheduler, digest and RSS
  surfaces can run them; the old "Save this search" button is replaced
  by the bar.

### Changed (filter chips — one cycle, one clear, 2026-10-30)
- **Every filter chip now cycles off → include → exclude → off.** The
  rails on `/postings` and `/companies` previously bounced between
  include and exclude forever on click (clearing needed a right-click);
  a third click now clears, and right-click still jumps straight to
  exclude.
- **Selected chips carry their own ×**: one click clears the value
  without cycling through the other state. The remove control is a
  sibling button (a nested button would be invalid markup), with a
  "Remove …" accessible name.
- **Companies industries can now be excluded** too (`industry_exclude`
  on `GET /companies`), so the last include-only facet axis follows the
  same tri-state rule as work mode, seniority and employment.

### Added (taxonomy backlog bar, 2026-10-30)
- **`/settings/taxonomy` shows the backlog**: a work-queue bar over the
  skill ontology (active, proposed, deprecated, auto-promoted all-time and
  the last seven days) plus every review queue's live count — relations,
  enrichment, draft paths, translations. Queue tabs carry their counts, so
  pending work is visible without opening each section. Counts come from
  one server-side aggregation (`GET /admin/taxonomy/stats`), so the bar and
  the tabs can never disagree, and the enrichment moderation queue now
  filters its proposals in SQL instead of loading every published job.

### Changed (URL state + company sorting, 2026-10-30)
- **A `/postings` search now lives in the URL**: the search text, every
  facet (includes, excludes, skills with their levels, organizations,
  sources, the state toggles) and the sort ride the address bar, so a
  reload, the back button, a bookmark or a shared link all reopen the
  same view. Malformed or unknown values are dropped and the page falls
  back to its defaults.
- **`/companies` sorts the directory**: Most open roles (default), Name
  A–Z and Recently hiring (latest open posting first). **Its whole filter
  rail is URL state too** — name search, status chips, every tri-state
  facet, location, the open-roles floor and the sort
  (`/companies?status=new&work_mode=remote&min_open=5&sort=recent`); the
  open-roles select gains an "Any number of roles" entry for no floor.

### Changed (postings — hide seen + sorting, 2026-10-30)
- **Hide seen** joins the `/postings` filter rail: one toggle drops the
  postings you already opened (and still counts as an active filter), so
  a long list can be reduced to what is actually new.
- **Results sort from the header**: Best fit (default), Newest, Highest
  salary (annualized, unknown last) and Relevance once a query is typed —
  all four orders the explore engine already implemented, now reachable.
  Every sort still carries the deterministic fit score on the returned
  page, so score rings never go blank when you change the order.

### Changed (posting cards — one-click seen + a seen rail, 2026-10-30)
- **Unseen postings on `/postings` carry a one-click seen action** — a
  quiet "Mark as seen" action in the card's status line (no menu, no trip
  to the detail page); clicking it turns that same slot into the seen
  mark in place. Apply and opening the detail still mark seen as before.
- **Seen postings are visible at a glance**: the card's leading edge
  gains a 3 px neutral bar next to the existing quiet double-check — a
  read marker, not a warning colour, and the card keeps full contrast
  (nothing is dimmed). The same rail marks seen cards on `/catalog` and
  the dashboard feed.

### Fixed (postings — live-instance findings from the kariera review, 2026-10-30)
- **Salary annualization no longer crashes on database numerics.** The
  extraction path multiplied the `Numeric` column value (a `Decimal` on
  both dialects) by a float factor — "unsupported operand type(s) for *:
  'decimal.Decimal' and 'float'" failed one posting's deep extraction
  live on the desktop profile. `annualized()` now normalizes to floats;
  a regression test pins the Decimal inputs.
- **Detail enrichment drains the backlog in one run.** It processed a
  single knob-sized batch per run (the 5-batch cap existed but the loop
  ignored it); it now drains up to `MAX_BATCHES_PER_RUN` batches, reports
  the batch count and the bundle's `run_summary` (previously discarded),
  and carries the detail rung's provenance (`detail_extractor` /
  `source_page`) into the posting's raw bag — the data now shows whether
  a description came from JSON-LD or the DOM fallback.

### Changed (sources — clickable cards + custom pacing values, 2026-10-30)
- **Job-source cards open their manage page on click** — the whole row is
  the target (title is the keyboard-reachable affordance); the enable
  toggle, Test and the ⋯ overflow keep working on their own. Cards follow
  the app-wide item-card grammar (hover accent, focus ring), so the
  sources list reads like every other card grid.
- **Pacing knobs take custom values, not only presets**: role groups per
  sync (1–6), time budget (20–90 s) and any bundle numeric field with
  choices (pages per sync, …) gain a trailing **Custom…** entry that
  swaps the chips for a bounded number input — a stored value outside the
  presets opens the input prefilled. New defaults: every integration
  fetches all detail pages, role groups 2, budget 90 s, detail fetch
  session Guest.
- Status chips render their labels instead of raw i18n keys.

### Changed (audit auto-refresh + export coverage, 2026-10-30)
- **Overview gains an auto-refresh toggle** (plan 157): a 30-second
  cadence refetches the KPIs, charts and failure feed in place — the
  monitoring console no longer needs manual reloads. **CSV export covers
  every stream**: source runs and the data-change journals
  (`stream=changes&entity=postings|skills`) join the existing AI,
  security and jobs exports, with export buttons on the Jobs tab's
  source-runs card and the Changes tab.

### Fixed (failure-alert deep links, 2026-10-30)
- **Scheduler failure notifications and the seeded notification kinds
  follow the Automations move** (plan 156): the failure-alert payload and
  the `manage_url` of `digest_ready`, `background_failed` and
  `checkin_due` now point at `/settings/automations` instead of the
  legacy `/settings/scheduler` redirect; existing databases heal via
  migration `0076`. The scheduler's failure alerting itself (threshold 3,
  deduped re-alerts, admin/owner routing, recovery reset) was already in
  place and is now link-pinned by a test.

### Changed (connectors — full-length job descriptions, 2026-10-30)
- **The 8 KB raw-bag cap for MCP-script sources is now 64 KB** — job
  descriptions arrive complete instead of trimmed around ~6,000
  characters (the envelope's progressive shrink remains the last-resort
  guard; `next_state` stays at 8 KB — cursors don't need more). The AI
  deep-extraction prompt slice rises with it (6,000 → 24,000 chars), so
  skills/seniority/salary extraction sees the full text. The connector
  template's authoring guide and the SDK caps table document the new
  bound.

### Fixed (extensions — one source per origin+subpath, 2026-10-30)
- **Multi-bundle repositories can register one source per bundle.** The
  "source already exists" rule now keys on origin **+ subpath**: the
  same repo at different subpaths (the integrations shape — several
  `*/src/` bundles side by side) registers cleanly, each source
  discovering and offering only its own subpath's manifests. A new
  `extension_sources.subpath` column backs the rule (migration 0075,
  backfilled from the descriptors); GitOps reconcile disambiguates
  same-origin sources by the install they host (an uninstalled
  extension drifts typed instead of guessing); and the sources list
  shows each row's subpath. Discovery hardening included: a declared
  subpath that is missing from the fetched ref is a typed `not-found`
  instead of a raw crash.

### Added (update checks — family version API, plan 48 W6)
- **A discreet update badge in the sidebar footer**, backed by
  `GET /api/v1/instance/update-check`: a public, 6 h-cached endpoint over
  the synced family version-check contract
  (`backend/app/core/version_check.py`, canonical in `the family contract canonical/` —
  ADR-0048) that checks the neuronection.com version API with real semver
  ordering and the stable-channel law (prereleases are never offered to
  stable clients; validation before use; failures read as "no update",
  never a blocker; no telemetry). Clicking the badge opens the release
  links; dismissing isn't needed — the dot is a status, not an
  interruption. Updates still install through the package manager or
  installer — check-only by family law. Accepted by the shared
  cross-language fixture wall
  (`backend/tests/fixtures/version_check.fixtures.json`).
- **The badge anchors the sidebar footer's version text** (compact and
  full layouts), and the About page names the installed version with
  direct links to the new release and its notes whenever an update is
  out.

### Changed (AI-call detail drawer, 2026-10-30)
- **AI activity rows open a detail drawer instead of inline expansion**
  (plan 154): parsed and raw views over one call — parsed renders the
  output as labelled pairs/chips (never raw JSON strings) with a
  copyable prompt block; raw shows the full prompt + pretty JSON with
  copy buttons; a meta grid carries exact tokens, latency, tier, skill
  pack, prompt version and run/stage; prev/next steps through the loaded
  page without closing. Deep-linkable via `?detail=<id>` — the
  generations endpoint gains an `id` filter so reloads resolve rows that
  are not on the loaded page.

### Changed (postings + companies graduate from beta, 2026-10-30)
- **Live postings (`/postings`) and Companies (`/companies`) are
  shipped** — the beta chips leave the navigation; the feature
  registry, README status table and banner tests reflect the
  graduation.

### Changed (tools — connectors split into MCP and Sources, 2026-10-30)
### Changed (tools — connectors split into MCP and Sources, 2026-10-30)
- **The Tools tab grows a third section: Web search | MCP | Sources.**
  The old connectors view stacked six differently-scoped surfaces in
  one scroll; the MCP server subsystem (endpoint, tokens, live tools,
  call audit, GitHub credential) now has its own URL
  (`?section=mcp`), and data ingestion — job-source connectors plus
  extension sources — has another (`?section=sources`). Legacy
  `?section=connectors` deep links land on MCP. The settings-map
  contract narrows `tools.connectors` to the MCP surface and adds
  `tools.sources` for ingestion (canonical + re-vendored).

### Changed (audit slice 3: usage & throughput, 2026-10-30)
### Changed (audit slice 3: usage & throughput, 2026-10-30)
- **The audit surface gains a Usage & throughput tab** (plan 153): a
  per-model usage view (calls, tokens in/out, average latency and errors
  grouped by provider/model), a token-usage trend chart, and production
  throughput metrics — postings ingested (with processing activity by
  actor: sync runs, extractions, detail fetches, re-tags), skill
  lifecycle events (created/promoted/merged/deprecated), company
  profiles created and catalog jobs created split by status and origin
  (seed/AI/user), tying content production back to the AI ledger. New
  `GET /admin/audit/production` endpoint; `/admin/audit/breakdown` gains
  `dimension=model`. No schema change — aggregation over existing tables
  and journals.

### Changed (companies — postings-derived filters, 2026-10-30)
- **The companies directory filters by the hiring those companies are
  doing right now**: work mode, seniority, employment type and
  industries as tri-state chips with live facet counts (company counts
  computed over their active postings), plus a location box and a
  minimum open-roles floor — `GET /api/v1/companies` grows the filter
  params and an optional facet envelope (plan 154). The chips reuse
  the Explore filter language (the filter bits moved to
  `components/filters/`, app-level shared).

### Changed (audit & monitoring slice 2, 2026-10-30)
- **Two new audit tabs + drill-down affordances** (plan 152).
  **Jobs & runs** shows every user's background jobs (status, owner,
  attempts, expandable payload/result, job-type facets) and the
  cross-source ingestion ledger with deep links into each source, plus a
  failing-schedules strip that links to Automations for management.
  **Data changes** unifies the append-only `posting_changes` and
  `skill_changes` journals into one cross-entity "who changed what" view
  with actor/outcome filters. Every read endpoint accepts a custom
  `from`/`to` range alongside the presets, and the AI ledger, security
  trail and jobs views export the filtered rows as CSV
  (`GET /admin/audit/export`, capped at 10k rows).

### Changed (audit & monitoring surface, 2026-10-30)
- **`/settings/audit` is now "Audit & monitoring"** — the page grows
  from an AI-ledger viewer into the cross-stream observability surface
  (plan 151, admin-only; the desktop owner is admin by default). An
  **Overview** tab shows server-aggregated KPIs (AI calls with delta,
  error rate, tokens, latency, failed jobs, denied sign-ins), a
  volume-and-errors time chart, a per-category split and a recent
  failures feed; **AI activity** upgrades the ledger with facet-driven
  filters (task/provider/status/tier/window/search — options come from
  live data, no more stale hard-coded task list), pagination and
  expandable row detail with run/proposal-lineage chips; **Security &
  access** exposes the identity `audit_events` trail (logins, denials,
  admin acts) for the first time. Mock-provider rows now visibly carry
  the `Simulated` badge the docs already promised. Backend:
  `GET /admin/ai/generations` moved to
  `GET /admin/audit/ai/generations` (extended filters and response
  fields), plus new `GET /admin/audit/overview|timeseries|breakdown|events`
  endpoints and an `ai_generations.created_at` index (migration `0074`).

### Fixed (docs — confirmation-audit follow-ups, 2026-10-30)
- **Three doc truths corrected** (docs-parity confirmation audit): the
  postings guide no longer claims "anyone can add more as plugins
  through the entry-point registry" (external code is extensions-only
  — imported or external-process, never in-process; the surface is
  Settings → Tools → Connectors); the SDK reference now says
  `config.options` reaches the tool as a **parsed object** (it is
  stored as a string, handed over parsed — a literal reader's
  `json.loads` would crash); and the Remotive robots caveat became a
  real heading so the troubleshooting anchor resolves. The template
  guide's row table gained the five missing optional fields, so its
  "whole contract" claim is true again — and the docs-truth pin now
  asserts the two repos' row-contract **field sets** are equal, not
  just the cap numbers.

### Changed (shared infinite scroll, 2026-10-30)
- **Auto-load is a reusable mechanism.** `hooks/useInfiniteScroll.ts`
  (sentinel + IntersectionObserver, 480px early-start, in-flight guard)
  now drives both the Explore results and the skill page's Positions tab —
  the positions "Load more" button is gone (auto-loads with a spinner
  instead), and the explore page rides the shared hook.

### Changed (settings overhaul follow-ups, 2026-10-30)
- **Taxonomy and Companies adopt the settings page scaffold** — both
  keep their own tab strips; the shell header and width handling come
  from the kit now (visual; testids preserved).
- **Query plan provenance**: each rotation group shows which radar
  terms contributed it and how many radar configurations back each
  term.
- **Profile deletion** on the account page: non-active profiles can be
  deleted behind a cascade confirm (last-profile deletion
  re-provisions Default server-side).

### Changed (connector SDK — audit follow-ups, 2026-10-30)
- **The authenticated-source credential patterns are public law now.**
  The SDK security chapter gains "Authenticated sources at T3": why
  secrets can ride neither `config` (stripped) nor environment
  variables (stdio spawns run under the MCP SDK's sanitized
  environment), and the three workable patterns — the user's own
  logged-in session held in bundle-owned state, CLI arguments on an
  admin-authored command, and the http transport's sealed `token`
  slot — each with its honest costs. The template's authoring guide
  mirrors the short version (its old env-var advice was wrong and is
  gone). Also: the dynamic-queries section now says every `mcp`
  source — including managed imports — can *Follow my radar*;
  `run_summary.budget.limit_s` is documented as the emitter's own
  declared soft budget (keep it under `timeout_seconds`); recipe 2's
  envelope wording includes `run_summary`; the `x-*` form hints get a
  real worked example; and the two orphaned user pages (Career paths,
  Skill pages) joined the docs tree. A new docs-truth pin asserts the
  RawPosting cap facts agree between the SDK chapter and the template
  guide across repos.

### Changed (settings overhaul phase 5 — automations + admin pages, 2026-10-29)
- **The automations page is rebuilt on the settings kit**: saved-search
  rhythms keep the preset picker; your own runs (check-ins, digests,
  radar scans) now show last run, outcome and failure counts with a
  pause switch and run-now over the user-schedule endpoints; the
  system schedule table for admins keeps run-now/pause. The AI Audit
  and Users pages adopt the settings page scaffold (visual; all
  testids preserved). Taxonomy and Companies adoption deferred — those
  files are owner-active.

### Changed (settings overhaul phase 4 — account, 2026-10-29)
- **The account page is rebuilt on the settings kit**: an identity
  header (name, email, admin badge) with the profile surface (create
  additional profiles, choose the default — switching stays in the top
  bar), the appearance card, signed-in devices with device glyphs and
  **Sign out everywhere** (`POST /auth/logout-all`), the password card,
  a **Data & privacy** card exposing the GDPR export
  (`POST /me/export` → background job → archive download) that existed
  only in the API until now, and account deletion as a danger-zone card
  with an armed two-step confirm.

### Fixed (taxonomy — bulk selections of any size, 2026-10-29)
- **Bulk skill actions now handle selections larger than the 200-id
  request cap** — "Select proposed" with a big backlog chunks into
  sequential requests and merges the results (affected + per-item
  failures), instead of failing with a validation error. API/validation
  errors across the app now render as readable text too, instead of
  crashing on the raw FastAPI detail object.

### Changed (settings overhaul phase 3 — job radar, 2026-10-29)
- **The job radar page is rebuilt on the settings kit**: a status hero
  with the scan cadence chips and the composed scan schedule (last scan
  + outcome, next scan, **Scan now**, and a pause switch over the new
  user-schedule endpoints `PUT/POST /api/v1/me/schedules/{id}` and
  `/run-now`); keyword chips (library ChipInput); location rows with a
  flag country combobox, city and per-row remote; seniority chips and
  salary floor with a currency combobox; a **Connectors to watch**
  source picker (`source_keys` — previously always empty); and a live
  preview card. Explicit Save with a dirty guard and beforeunload
  warning; Test previews the unsaved draft. docs/user/job-radar.md
  rewritten.

### Changed (settings overhaul phase 2 — tools/connectors, 2026-10-29)
- **The connectors tab follows the family provider-card grammar**: each
  posting-source row keeps its status + enable toggle and a primary
  Test probe, while Sync / Docs / Query plan / Manage / Remove move
  into a ⋯ overflow menu; a health strip shows active, failing and
  degraded counts with the last sync. **Add source** is now a two-step
  wizard in a modal (catalog tiles → config form) instead of an inline
  raw form. The MCP server surface becomes section cards — endpoint
  hero with the write switch, token lifecycle, client-setup
  disclosure, the live tool catalog collapsed behind a searchable
  disclosure, and the recent-call audit — with the chat-tools GitHub
  credential folded into the same card. Extension sources get their
  own card and a distinct "Install from Git" label (no more two
  "Add source" buttons on one page).

### Changed (settings overhaul phase 1 — notifications, 2026-10-29)
- **The notifications page is rebuilt on the settings kit**: channel
  cards with live delivery health (the new per-channel dispatch log,
  `GET /api/v1/notifications/deliveries`), a grouped kind-routing matrix
  with real switches (desktop/browser per-kind routing now reachable),
  reset-to-default per kind (`DELETE /api/v1/notifications/preferences/{kind}`),
  debounced quiet hours (no more a PUT per keystroke), alert rules
  editing (fit threshold, family targeting, per-day caps), the admin
  zone (full SMTP transport form + announcements to every active user)
  and an in-page section rail. Notices now render inside the card that
  caused them; switches save instantly with rollback, forms keep
  explicit Save buttons. Also fixes the raw `notifications.webhook.generic`
  key that leaked into the payload-preset select.

### Changed (taxonomy settings UX, 2026-10-29)
- **Catalog translations is the taxonomy page's own Translations
  segment** (plan 150, phase 4). The review panel that sat above every
  tab moves into its own sixth tab and becomes a proper review board:
  locale and status pills carry live counts (derived from one bounded
  fetch), search runs across the base label and the drafted value,
  cards group by entity kind with icons (jobs/skills/families first),
  and each card keeps base → draft with edit, approve and reject.
  Select mode gains batch approve/reject over the per-id endpoints
  with per-item outcomes — successes summarized, failures listed by
  base label — with the batch reject confirmed first, and *Load more*
  pages long queues past the old 200-row cap. The Draft-with-AI flow
  and its result note are unchanged.
- **Every taxonomy segment carries its icon, and the tab strip is
  phone-proof** (plan 150, phase 5). All six tabs render icons
  (SegmentedTabs icon prop); on narrow screens the strip scrolls
  horizontally at a fixed floor width instead of squeezing six labels,
  and the header wraps under the tab strip. The relations review
  queue, manual editor and runs empty states get the same icon
  treatment as the rest of the page.
- **The taxonomy listings are searchable, grouped and clickable**
  (plan 150, phases 1–2). The Interests and Skills tabs drop their raw
  tables for a shared listing: debounced search (label, key, skill
  aliases / interest descriptions), status filter chips with counts,
  and collapsible icon groups — interests by their eight categories,
  skills by status with **proposed first**. Clicking a row (or Enter
  on a focused row) opens a generalized details drawer (full-screen on
  mobile): the skill drawer keeps the plan-148 stats + history preview
  and gains the admin actions — promote on proposed rows, deprecate /
  restore, merge with an in-drawer target select, a confirmed delete
  and the open-skill-page link; the interest drawer edits label,
  category and description and carries deprecate / restore plus a
  confirmed delete. The inline Deprecate/Delete text buttons are gone
  from the rows; bulk select mode (bulk bar, select-all, *Select
  proposed*, per-item failure report) is unchanged.
- **Paths and enrichment review cards are structured and typed**
  (plan 150, phase 3). Draft path cards match the listing language —
  route icon, status badge, mono target-job code, description, source
  chip — with the steps as compact numbered chips (kind icon, resolved
  skill / family label, optional badge) and the full step list (edge
  labels, education levels, keys) collapsed behind *Show all steps*;
  Publish is a proper button and Reject confirms first. Enrichment
  proposals drop the raw JSON dump for typed rows — contract type,
  working hours, schedule cues, travel and benefits render as
  translated chips (lists as chip rows) and the model's note as text,
  while any unknown proposal keys collapse into a *Raw proposal*
  disclosure so nothing is hidden; Apply is immediate, Discard
  confirms first, and each card shows when the proposal was made.

### Changed (settings overhaul phase 0, 2026-10-29)
- **Settings navigation is grouped.** The rail now renders display
  sections — Personal (Account, Job radar, Notifications), AI & tools,
  Automation, Administration (admin-only) — from the settings-map
  contract groups; Notifications moved next to Job radar (family
  settings-map contract updated + re-vendored). Narrow widths collapse
  to the same chip row as before.
- **Settings shell is fluid.** The old fixed `max-w-6xl` wrapper is
  gone — settings content now adapts from phones to 2K displays via
  container queries (`ca-settings`), the same dock-aware rule as the
  workspaces.
- **New settings UI kit** (`components/settings/`, plan 148): page
  scaffold with in-page section rail, section cards with save-state
  indicators (Saved/Saving/Unsaved/Retry), the generalized
  `useSettingsDraft` hook and optimistic toggles — the foundation the
  Notifications/Connectors/Radar/Account redesigns build on.
- Tooltips are now app-wide (a `TooltipProvider` mounts in the layout),
  unlocking the library `InfoTooltip` in settings surfaces.

### Added (connector SDK — public contracts + privacy guard, 2026-10-29)
- **The T3 contracts a bundle needs are now public law.** The connector
  SDK reference documents the `detail_ids` enrichment contract (the
  reserved `detail_mode`/`detail_limit` config names, the host's
  ranking/batching semantics), the optional `run_summary` envelope
  block (≤2 KB, persisted verbatim, the keys the run drawer renders)
  and probe semantics (any partial ⇒ probe not-ok); the authoring
  chapter documents the `x-choices`/`x-csv`/`x-presets`/`x-section`
  form hints, and the installation chapter the managed-spawn
  interpreter rule. The `career-connector-template` sibling repo gains
  a zip packager (`scripts/package.py`) and the per-extension docs
  skeleton the SDK set points authors to. A new guard test keeps the
  product repo free of private-integration mentions (their ids,
  third-party dependencies or repo name) — standing rule, now
  mechanical.

### Changed (tooling — gates and version tooling, 2026-10-29)
- **version-manager gains a `check` subcommand** verifying every
  propagated version target matches the repo version. Ruff now excludes
  the vendored search-providers contract module from formatting and
  linting, FastAPI's `Depends`/`Query`/`Body`… calls are recognized as
  immutable by bugbear, and the OpenAI "legacy wire" wording is now
  "completions wire" (D7 vocabulary sweep).

### Added (skill pages — /skills/:key, 2026-10-29)
- **Every skill now has a page.** Open `/skills/:key` from the taxonomy
  table's new **Details** preview, a graph node's right-click menu or a
  related-skills chip: stats (postings demanding it, level distribution,
  profile adoption, first/last seen), its positions on the familiar
  posting cards, the approved relation subgraph and the skill's full
  lifecycle history — created, promoted, auto-promoted, deprecated,
  merged, deleted — with admin actions (promote/deprecate/restore/
  merge/delete/edit) in the header. A history row also lands in the
  drawer, and merged skills keep their page with a banner to the
  survivor. Documented in [user/skills.md](docs/user/skills.md).

### Changed (settings — every settings tab is now URL-addressable, 2026-10-29)
- **Companies rules joins the club.** Settings → Companies tabs sync to the
  address bar (`/settings/companies?tab=aliases|exclusions|queue|thresholds`)
  — refresh or share a link and you land on the exact view instead of
  resetting to Merge suggestions. Unknown params fall back to the default
  and clean themselves up; the default keeps the bare URL.
- **AI Configuration and Tools were rebuilt on the same one-pattern
  tab sync** the rest of the settings shell now uses — same URLs as
  before (`?tab=` / `?section=`), plus unknown-param cleanup. The legacy
  `?tab=web` deep link still redirects to Tools.

### Changed (taxonomy — routable tabs, 2026-10-29)
- **Every Taxonomy tab and subtab is now a URL you can keep.** Tabs sync to
  the address bar (`/settings/taxonomy?tab=skills`, subtabs as
  `?tab=relations&section=graph`) — refreshing or sharing a link lands on
  the exact view instead of resetting to Interests. Unknown or stale
  params fall back to the defaults and clean themselves up; the default
  view keeps the bare `/settings/taxonomy` URL.

### Changed (taxonomy — paths & enrichment cards, 2026-10-29)
- **Draft career paths read like plans, not datasets** — target job as a
  chip, steps as ordered chips (optional steps marked), collapsible full
  step list, publish/reject behind confirmation. **AI enrichment
  proposals render as typed cards**: known fields (demand outlook,
  education, remote policy…) show as labeled rows, lists become chips,
  and anything unrecognized collapses into a raw-proposal disclosure —
  no more JSON dumps.

### Changed (taxonomy — smarter review queue, 2026-10-29)
- **The review queue now tells you what kind of decision each row is.**
  The "save it as an alias instead of an edge" hint only appears when the
  proposed label actually looks like a raw-label duplicate of the other
  skill (prefix, initialism like JS/JavaScript, or contained words) —
  distinct concepts no longer suggest an alias merge. Rows with a
  proposed side that isn't alias-shaped say so instead: **"the proposed
  side is a new skill awaiting promotion — accepting this edge won't
  activate it"** (en/de/el).

### Added (taxonomy — corroborated labels promote themselves, 2026-10-29)
- **Extraction labels that keep showing up join the catalog on their
  own.** When the same normalized label is extracted from **two distinct
  postings**, the proposed skill auto-promotes to the active catalog —
  the orgs corroboration rule applied to skills — with the decision
  stamped into its provenance (`auto_promoted: {at, postings}`) and the
  corroborating posting ids accumulated as evidence. Single-posting
  labels and every non-extraction origin (user, CV, import) still wait
  for admin promotion, exactly as before.

### Added (taxonomy — graph view, 2026-10-29)
- **The reviewed skill graph is now a picture, not a list.** Settings →
  Taxonomy → Relations gains a **Graph** tab rendering every reviewed
  skill (active/deprecated) and its approved relations as an interactive
  diagram (the family `concept-graph` library module, promoted from
  health-assistant's ontology graph): force-directed and hierarchy
  layouts (an `is a` child sits under its parent), search with
  Enter-to-center, a collapsible legend, minimap, pan/zoom and PNG
  export. Curated parent links that have no relation row yet are folded
  in as `is a` edges, node color shows skill status, and clicking a node
  opens a detail card with its key, category, status and relation count.
  Proposed skills stay out of the canvas — they are unreviewed
  extraction labels and live in the review queue.

### Added (posting change journal, 2026-10-29)
- **Every change to a posting is now on record.** An append-only journal
  (`posting_changes`) notes who changed what, with which parameters and
  how long it took — connector syncs, the deep LLM extraction (including
  re-extract waves), detail-page fetches, the company matcher, merges and
  triage, skill re-tags, and expiry. Each entry stores a compact
  field-level diff (capped, content stays out) plus actor links (source
  run, background job, AI generation) so a change can be traced back to
  the exact run that made it. The posting page's right rail gains a
  **History** section: a day-grouped timeline with kind badges, duration
  chips and expandable diffs, newest first (`GET /api/v1/postings/{ref}/history`).

### Changed (posting detail page — the card grammar, 2026-10-28)
- **The posting page reads like its card now.** Key facts are icon-labeled
  spec slots with the seniority dot scale, work mode carries its glyph, and
  the hero shows the company tile, status badges and a structured action
  area (primary open-original CTA, secondary actions, Save/Hide pushed
  right). Similar postings moved to the end of the page as a card grid, and
  first-seen / last-updated moved behind an info toggle in the timeline —
  posted and closes stay visible.

### Added (taxonomy — bulk review actions, 2026-10-28)
- **Admins can now curate the taxonomy in bulk.** The Skills table on
  Settings → Taxonomy gains a **Select** mode: checkboxes with a bulk bar
  for **Promote / Deprecate / Restore / Merge into a chosen active skill /
  Delete** (delete behind a confirm), where each action's button shows how
  many of the selection it applies to — and a "Select proposed" shortcut
  grabs every AI proposal at once. The relations **Review queue** gets the
  same treatment with bulk **Accept / Dismiss**, one decision for the whole
  batch (a nightly learn run can land dozens of edges). Both bulk
  endpoints (`POST /admin/skills/bulk`,
  `POST /admin/skill-relations/bulk`) are best-effort with a per-item
  report: skills still referenced by jobs or profiles are skipped and
  listed with the reason, never a failed whole-call.

### Added (source runs — structured run summary, 2026-10-28)
- **Every connector run can now tell you what it did.** Sources whose
  connector emits the new `run_summary` envelope block (a reference T3
  bundle ships it from its 0.10.0) persist it on the run ledger, and the run
  drawer renders a summary strip: the detail-fetch session
  (guest/authenticated), browser launches per profile, pages loaded by
  kind (search vs detail), the time-budget split as a bar, and the count
  of postings skipped behind sign-in walls with an expandable id list.
  The host slice is generic — any T3 connector bundle may emit the block
  (JSON object, ≤2 KB, persisted verbatim on `source_runs.report`) — and
  runs or bundles without one look exactly as before.

### Changed (explore filters — the feed's filter language, 2026-10-28)
- **The search page's filter rail speaks the feed's language now.** Every
  multi-value axis is tri-state — click to include, click again to exclude,
  once more to clear; right-click excludes directly. Skills use the
  type-ahead + browse-catalog picker with a per-skill minimum level
  (replacing the dropdown + level select + "+" dance), with a second picker
  for **excluded skills**; **organization** is a companies-catalog picker
  with an exclude list; **sources** are include/exclude chips with live
  facet counts; sections collapse with active-dots + counts. The rail is
  **sticky** (stays in view beside the results, scrolls internally when
  tall) and results **auto-load** the next page as you near the end —
  the Load-more button is gone. Backend: the
  explore vocabulary gains `skill_exclude`, `org_exclude`,
  `source_exclude` and `*_exclude` for seniority / work mode / contract /
  travel / schedule (`org` widens to a list, sent as repeated params so
  company names containing commas survive) — additive, so saved searches
  and the chatbot's explore filters keep parsing.

### Changed (postings — search is the default, 2026-10-28)
- **`/postings/search` is the Postings default.** Opening Postings from the
  sidebar lands on the Explore (search) page now; `/postings` redirects
  there. The live feed moved to `/postings/feed` (the Feed tab) — the
  Dashboard "live" link follows it. No compat shim for the old default:
  the redirect is the migration.

### Changed (companies pages — card-language adoption, 2026-10-28)
- **The Companies pages speak the app's card language now.** `/companies`
  cards follow the uniform item-card grammar (org tile, labeled spec slots
  for type · size · founding year instead of pills, industry chips, the
  open-postings count), a **New** filter isolates posting-born companies,
  and searching shows a proper no-match state instead of the empty-catalog
  one. Card grids key their column count off the page column's own width
  (container query, the plan-95 chat-dock rule) — with the chat sidepanel
  open the cards reflow to two columns instead of crushing three-wide.
  The company page gains an avatar header, token-styled
  fact/financial/hiring-signal panels, and sanitized external links; its
  posting list is **the `/postings` card itself** — same fit bubble,
  skills and apply/save/hide actions, fetched through the feed's
  `company=<key>` filter (the slim per-company posting endpoint and its
  card are gone, no-BC); each card opens the posting's in-app page
  (`/postings/:ref`), and postings that closed render in the closed
  state.

### Changed (item cards — uniform card system, 2026-10-28)
- **Postings, catalog jobs, rankings and companies share one card grammar.**
  A posting card now reads as title → company (initials tile + link) →
  location/date → labeled spec slots (mode, level, contract, hours, salary,
  education, "closes in n d") → skills → a quiet footer (seen, source, ref,
  provenance, applied). Fit is the same score bubble the rest of the app
  uses, never a bare number.
- **Fewer, more meaningful chips.** Attribute facts (remote, seniority,
  contract) are labeled slots, not pills; must-have/bonus is no longer
  printed on skill chips. Skills show their requirement as a cold/warm/hot
  bullet plus the level, ordered must-have first; a two-row card ends its
  second row with a `+N` chip that expands the rest.
- **Closed postings are visible and honest.** A posting past `expires_at`
  renders desaturated with a "Closed" mark and a disabled Apply; both saved
  views (Live and Explore) keep postings that closed after you saved them
  instead of dropping them. "Needs review" is now the info dot it always
  meant (extraction confidence), and a seen posting gets one quiet check
  instead of a dimmed card.
- **Deep-extracted postings can show their skills on the card** — the
  posting payload carries the requirement-ordered skill list (bounded at
  40).

### Changed (capability showcase — family contract v1.3/v1.4, 2026-10-28)
- **The capability showcase is text-first now.** `docs/capabilities.json`
  moves to the family contract's v1.4 shape: the family comparison matrix,
  the preview-widget hints and per-capability screenshot references are
  gone — product captures appear once, in the visual tour. The
  taxonomy-relations proof about approving a relation is reworded to the
  tree-placement truth: a parent set — or cleared — by hand never moves.

### Fixed (skill taxonomy — tree-placement provenance, 2026-10-28)
- **Undoing a backfilled tree placement finally sticks.** Every skill
  placement now carries provenance: `curated` (a human set it — or
  deliberately cleared it), `learned` (the background catch-up filled it
  from an approved `is a` edge). A deliberate clear (`parent_id: null`
  through the skill-edit API) is never re-filled by later catch-up
  passes, and removing or dismissing the edge that justified a `learned`
  placement clears it. Placements from before this change keep their
  previous behavior — a parent cleared before the upgrade is
  indistinguishable from an untouched slot and will be re-filled once;
  clear it again and it sticks. The skill admin API exposes the new
  `parent_source` field.

### Changed (posting detail page, 2026-10-28)
- **The modal-era posting popup is gone** — every posting opens as the
  full `/postings/:ref` page (the whole card is the click target), and
  chat reference chips deep-link straight to it instead of the retired
  `?posting=` popup URL. Board markup in a description renders as
  readable plain text — never as third-party HTML.

### Fixed (skill taxonomy graph — slice-C review fixes, 2026-10-28)
- **Postings tagged to a deprecated skill survive re-mapping.** A skill
  deprecated without a merge no longer loses its posting tags on every
  re-map: deprecated rows stay in the matcher as fallbacks (their exact
  key/label fill only tokens no active skill claims), matching the way
  skill resolution already answered. A merged-away label row still never
  shadows the surviving skill whose alias carries the label, and the deep
  extract pass re-tags the same way.
- **The tree catch-up only fills truly empty, truly live places.** A
  candidate parent that is itself deprecated is skipped (the next
  candidate wins), and a parent filled by a concurrent edit is never
  overwritten by a stale catch-up pass.
- **The save-as-alias refusal now names the working path.** Asking to
  save an approved edge as an alias points at dismissing it first —
  deleting the edge would destroy the row handle the save needs.
- **A skill edit can undo a tree placement.** An update that sends
  `parent_id: null` explicitly clears the parent back to the root (the
  documented undo), while an update that omits the field leaves the
  parent alone. Re-parenting also refuses cycles through approved
  "is a" edges — the same walk the relation seam guards with.

### Added (skill taxonomy graph — review queue, 2026-10-28)
- **Skill-relation suggestions can be reviewed and curated** — an admin
  surface lists every proposed, approved and dismissed relation with its
  pair, evidence and provenance. Accept approves the edge (and catches the
  sub-skill tree up), dismiss writes the negative edge so the suggestion
  never returns, and manual relations can be added, re-scored and removed
  per skill — including several relations between the same pair. Label
  rows that are really aliases ("js" for JavaScript) can be saved as
  aliases instead of edges. Discovery knobs (support floor, batch size,
  per-run cap, negative-confidence bar) and the run statistics are
  editable/visible there too. A saved alias resolves immediately — merged
  label rows stop shadowing the surviving skill in matching. The surface
  lives in Settings → Taxonomy → Relations. Review fixes: the relation
  listing is bounded, and merged-away label rows no longer join the
  sub-skill tree.

### Changed (skill taxonomy graph — tree catch-up, 2026-10-28)
- **The skill tree catches up with reviewed relations** — approving an
  "is a" relation (or adding one by hand) now also fills the skill's empty
  place in the sub-skill tree, so the taxonomy keeps reflecting the
  reviewed hierarchy without a second edit. Only empty parents are filled
  (an existing curated parent is never overwritten) and cycles are
  refused. Practical effect on filters: a chain like java → JVM languages
  → programming that needed the 2-hop setting before is reached at the
  default 1 hop once the tree knows it — expansion widens as the tree
  fills, deliberately.

### Added (skill taxonomy graph — relation discovery, 2026-10-27)
- **Internal groundwork: automatic skill-relation discovery** — a daily
  background job proposes typed edges between skills from evidence in your
  own data (skills that co-occur on postings/jobs, extraction labels that
  look like synonyms of catalog skills, curated parent links). A configured
  AI provider judges the candidates in batches and the proposals wait for
  review; without one, only the string-matched label suggestions derive
  deterministically — co-occurrence pairs wait for the first configured
  provider instead of being pinned by the fallback. Once
  pinned — a dismissal or a confident `none` judgement — a suggestion
  comes back never. Nothing user-visible yet —
  the review queue UI lands next.

### Added (skill filter expansion, 2026-10-27)
- **Skill filters can include related skills now** — the Skills section of
  the postings filter rail gains a match switch: **Exact** (only the skills
  you picked), **Sub-skills** (default — the curated sub-skill tree,
  synonyms and is-a children) and **Related** (also part-of / related-to
  links), with a 1 or 2 hop limit for learned relations. Picking
  "programming" now matches postings tagged java or python; the summary
  chips show the active mode. A "min level" without a selected skill is
  refused instead of silently doing nothing. Saved presets and shared
  filter URLs written before this change keep working — applying one fills
  in the new defaults.

### Added (skill taxonomy graph — expansion engine, 2026-10-27)
- **Internal groundwork: the skill graph expansion engine and its single
  write seam** — a pure, dialect-safe walk over the new edge table (curated
  `parent_id` subtree + synonym identity + hop-capped is-a children, with an
  opt-in related mode that also follows part-of/related-to), plus the one
  service every write goes through: canonical endpoint ordering for
  symmetric kinds, vocabulary + endpoint-matrix guards, cycle rejection on
  is-a/part-of (tree-aware), propose/approve/reject transitions with
  reviewer stamping, and rejected rows as permanent negative edges. No
  user-visible behavior yet; the filter knob that consumes the walk lands
  next.

### Added (skill taxonomy graph — schema, 2026-10-27)
- **Internal groundwork: the skill relation graph schema** — a new
  `skill_relations` table of typed edges between skills (is-a, synonym,
  part-of, related-to) with review status, provenance and a reserved
  system schedule slot for the relation-learning job. No user-visible
  behavior yet; filter expansion and the review UI land in the next
  slices.

### Fixed (skills filter axis, 2026-10-27)
- **Skill filters in the postings filter actually filter now** — the
  skills axis referenced a nonexistent column and raised a 500 whenever
  a skill chip was active. It now resolves the selected skill keys
  through the skills catalog onto the posting-skill links; include,
  exclude and min-level all work end-to-end. Presets saved with skill
  chips (previously dead) start applying — intended.

### Fixed (skill picker empty catalog, 2026-10-27)
- **The skill picker showed "No skills found" despite a populated
  taxonomy** — the picker filtered on `status === "active"` but
  `GET /skills` serves active rows and omits `status` entirely, so
  every skill was dropped. The filter is now tolerant of a missing
  status (the endpoint already guarantees active-only), the
  `SkillSummary.status` type is optional, and the test mock now mirrors
  the real endpoint shape so this mismatch class gets caught.


### Changed (filter rail is the only filter UI, 2026-10-27)
- **The old "filter by skill" bar is gone from the feed** — the filter
  rail's Skills section (with the two-path picker) is now the only
  filter surface. The redundant skill dropdown, level select, add
  button, match-mode/priority selects and skill chips are removed.


### Changed (skill picker rides the shared library, 2026-10-27)
- **The two-path skill picker is promoted into `@neuronection/assistant-ui`**
  as the generic `MultiSelectPicker` (with health-assistant's
  CatalogItemPicker as the second adopter of the pattern). The app's
  `SkillPicker` is now a thin mapping wrapper (ontology fetch stays
  app-side). Same behavior; the inline type-ahead gains full combobox
  keyboard navigation (Arrow/Home/End/Enter/Escape) and accessible
  listbox semantics.

### Changed (clean role descriptions, 2026-10-27)
- **"About this role" shows a clean, role-only description** — the
  deep-extraction pass now also writes `description_clean`: the role
  content with all job-board chrome removed (premium upsells, applicant
  counts, recruiter blocks, company marketing, job alerts), preserving
  the text language and structure. The raw scraped text stays for audit
  behind a "Show original" toggle. No extra AI cost — it rides the
  existing extraction call.


### Changed (seniority range + skill picker, 2026-10-27)
- **Seniority is now an ordered range** — pick a "from" level (and up)
  and/or a "to" level (and down), plus per-level exclude chips. The
  query builder maps the ordered scale (intern → junior → mid → senior
  → lead → principal) to an inclusive range.
- **The skill filter gets a two-path picker** (the health-assistant
  CatalogItemPicker pattern): a debounced type-ahead dropdown for quick
  picks, plus a Browse button that opens the full skill catalog modal
  with search, category filter, per-row Add/Added toggles, and
  load-more pagination. Selected skills render as removable chips.


### Added (postings filter system — frontend, 2026-10-27)
- **The filter rail on the feed** — a collapsible rail with one section
  per axis (Skills, Salary, Location, Companies, Seniority, Employment,
  Work mode, Posted within, Match score, Saved, Description). Every
  axis uses three-valued include/exclude/don't-care semantics with
  chips; numeric bounds are open. Sections expand automatically when
  they hold active filters.
- **Active-filter summary chips** above the feed — one chip per active
  filter with a one-click × to remove it.
- **Saved presets** — save the current filter set as a named, tagged
  preset (chips for tags), apply/delete presets inline. Presets are
  profile-scoped.
- **Auto-apply** — every filter change triggers a debounced search
  (250ms); no Apply button. "Clear all" is the only explicit action.
- **URL state** — the active filter spec serializes to the URL query
  (`?f=…`); a filtered view is shareable and bookmarkable.


### Added (postings filter system — backend, 2026-10-27)
- **The full filter spec search** — `POST /postings/filter` accepts
  every axis with three-valued include/exclude/don't-care semantics and
  open numeric bounds: skills (+min level), salary (min/max/currency),
  location (include/exclude/remote-only), companies (by name AND
  industry), seniority, employment type, work mode, languages,
  education, posted-within, match score, source, saved, and free-text
  description search. Empty spec = the unfiltered feed.
- **Saved filter presets** — `GET/POST/DELETE /me/posting-filters`:
  named, tagged, profile-scoped. Upsert by name. The spec is versioned
  JSONB (migration `0066`).


### Changed (skills display + generic re-extraction, 2026-10-27)
- **The Skills section on the posting page is rebuilt** — skills are
  deduplicated (one chip per skill; the strongest demanded level and the
  strictest priority win, with a "×N" mention count), grouped by
  importance (**Must have → Nice to have → Bonus**, each with its count),
  and sorted by level within groups. Unmapped skills lose their
  "(unmapped)" noise — they render with a dashed border and a tooltip
  instead. A **Compact / Detailed** toggle switches between the grouped
  chips and the full per-skill view with evidence quotes.
- **Re-extraction is generic, not source-scoped** — the source-page
  button is gone; re-running AI extraction lives where the postings are:
  per post (the detail page button) and multi-select in the feed
  (Actions → Re-run AI extraction).


### Added (company entity resolution, 2026-10-27)
- **Companies now resolve to one canonical employer** — postings ingest
  through a layered matcher (quality gate for junk labels like
  "Confidential", exact slug/alias/initials/domain keys, then dialect-safe
  fuzzy). Learned name variants (P&G ↔ Procter & Gamble) persist as
  editable alias rows; per-pair "never link" exclusions prevent
  similar-but-different employers from merging. Near-misses land in a
  review queue instead of silently creating duplicate companies, and the
  company pages show every live posting of one employer.
- **Ambiguous employer names are arbitrated by AI in the background** —
  a queued `company_triage` run asks the configured model about each
  gray-band pair (≤40 per call, off the ingest path): a confident match
  links and learns the alias, a confident "different" creates the new
  company and records the exclusion, and anything unsettled becomes a
  merge suggestion a human can accept (merges) or dismiss (excludes).
  Without a configured provider the queue degrades to suggestions rather
  than stalling; verdicts are stored so no pair is ever re-billed.
- **Company rules & corrections surface (`/settings/companies`, admin)** —
  aliases with provenance (add/remove/exclude/reactivate), global and
  per-pair exclusions, the pending-pair queue, merge suggestions with
  their evidence, and the matcher thresholds (auto-link / gray band /
  AI auto-accept).
- **Browsing** — `/postings` gains a company filter chip (`company=<key>`)
  and a "no company" audit filter that splits gate-rejected labels from
  pairs still pending triage; card company names link to the company
  page; posting-born (proposed) companies are visible on `/companies`
  with a New badge; company pages list "also known as" aliases.
  Admin endpoints: `GET /organizations/pairs`,
  `GET /organizations/suggestions`, accept/dismiss.

### Fixed (postings feed, 2026-10-27)
- **The postings feed no longer 500s on unrecognized education levels** —
  a posting whose AI extraction produced a free-form level ("degree")
  crashed the fit computation for the whole feed. Unknown levels now
  score neutral with a note instead.


### Added (bulk AI re-extraction, 2026-10-27)
- **"Re-run AI extraction" on the source management page (Overview)** —
  re-queues the deep extraction for every posting of the source that has
  a description (already-queued ones are skipped). Postings without a
  description are reported as skipped — extraction on list-card data
  wastes the call.


### Fixed (smart enrichment + pacing UX, 2026-10-27)
- **Smart fetch-detail mode now actually fires for managed sources** —
  the mode was read from the wrong config layer (the managed source
  keeps bundle knobs in the `options` passthrough), so enrichment jobs
  were silently skipped. Backlog enriches on the next sync; 50 postings
  gained full descriptions on the first run.
- **The source Configuration tab gets a "Sync & fetching" card** —
  chip presets for fetch-detail modes, queries per sync and the time
  budget (Quick/Balanced/Thorough) with a live fit estimate ("Fits
  comfortably — about 40s per sync") instead of raw seconds, plus a
  plain-language note that budget-capped runs keep what they collect.


### Added (posting detail page, 2026-10-27)
- **Postings open in-app at `/postings/:ref`** — clicking a card opens a
  full detail page (description, key facts, relative timeline of posted /
  first-seen / updated / expiry, categories, typed benefits, skills with
  evidence, match score, similar openings) with prominent buttons to the
  original listing, the cover-letter draft, a practice interview and the
  application tracker. The posting card gains relative "posted …" times
  and contract chips; the detail payload gains the description, the
  contract/hours/travel/education facts and the created/updated stamps.
- **Typed posting extract envelope** — extraction v2 lifestyle fields
  (contract, hours, schedule cues, travel, on-site) and typed benefits
  now arrive as structured objects with their evidence quotes, and
  legacy string benefits read back honestly as `other`.

### Fixed (posting detail page, 2026-10-27)
- **`GET /postings/{ref}` no longer 500s on typed benefits** — stored
  object benefits failed the wire's `list[str]` schema; the envelope is
  typed end to end now.
- **Suppressed extract fields read back as empty, not as a 500** —
  low-confidence fields are stored as `null` (and legacy rows hold
  plain-string benefits), which failed both typed extract readers on
  every affected posting; the wire envelope and the extractor model now
  coerce them at read (cover-letter, CV synth and suggestion flows
  included).
- **Posting links are rendered through `safeExternalUrl`** — no raw
  `javascript:`/`data:` URLs can reach an `href` from connector data.

### Added (live run state, 2026-10-27)
- **Run history and overview show live runs and progress** — the ledger
  row now opens at run *start* (status **running** with its stage:
  fetching → saving results → fetching descriptions) and settles when
  the run ends. The management page follows it: a pulsing "Running now"
  line with stage and live elapsed time, a running badge per run row,
  and enrichment runs report their batch progress ("N enriched"). A
  crashed run never haunts the list — the next run closes a stale
  running row as interrupted.


### Fixed (tool timeout, 2026-10-27)
- **Long syncs no longer die with "tool call timed out after 30s"** —
  the managed-spawn source's tool timeout is now 120s (it must cover the
  fetch's own run budget of up to 90s plus browser spawn and pacing),
  existing sources fold to it automatically, and a batch run clips its
  inter-query interval to the budget left so it can never outlive the
  timeout by one last long pause.


### Fixed (2026-10-27)
- **Re-imports no longer break the managed-spawn interpreter** — a
  re-imported connector now mints its command with the bundle checkout's
  own `.venv/bin/python` (the interpreter that has the bundle's deps),
  instead of the app's Python; a checkout without a venv falls back to
  the host. No more missing-dependency `not-ready` errors after an
  update.
- **Run now on the source management page updates the run history on
  its own** — the queued run's row appears (and the header refreshes)
  when it lands, without a manual reload.


### Added (fetch-detail modes, 2026-10-27)
- **Fetch detail pages now has four modes** on the source's
  Configuration: **off**, **sample** (the newest few per sync get their
  full job description inline), **smart** and **all**. Smart and all
  fetch descriptions *after* the sync, for the postings worth it: the
  app ranks candidates by radar match, recency and salary (with an
  optional AI triage on top that falls back to the deterministic order
  when AI is unconfigured) and fetches in paced, budgeted batches. The
  old on/off setting folds into the modes automatically.
- Enrichment runs appear in the source's **Run history** like syncs do.


### Changed (one toggle per source row, 2026-10-27)
- **Source rows carry a single slider toggle** — the row's name is the
  toggle's label (clicking the name pauses/resumes), and pause is folded
  into it: off parks the schedule, on resumes. The checkbox and the
  separate pause button are gone; the remove button stays as the one
  destructive action. The redundant per-row **Edit** button is gone —
  **Manage** is the one configuration surface.
- **Radar-driven sources no longer require manual keywords** — with
  **Follow my job radar** selected, the keywords and location fields
  become optional (they are the fallback while the radar is empty).
- **Back from the source management page returns to where you came
  from** (the Tools page or Settings), not always to Settings.


### Changed (run history readability, 2026-10-27)
- **Run errors clamp to three lines** in the history table, with a
  **Details** popup per run carrying the full untruncated error, the
  typed error rows from the run report and a **copy button** — long
  failure messages no longer blow up the table.


### Changed (source management consolidation, 2026-10-27)
- **All configuration now lives on the source management page** — the
  full bundle settings form (keywords, filters, pacing: pauses between
  page loads and between batch queries) plus the query settings, saved
  in place; the per-row Edit button is gone (Manage is the one entry).
- **The query plan says WHEN, not just what**: each group shows its next
  search estimate (rotation + batch + cadence), an explainer line, and a
  coverage summary ("full pass ≈ Nh · groups · batch/sync · cadence")
  with a warning when a full pass would take over a day.

### Fixed (managed spawn digest, 2026-10-27)
- **A managed spawn no longer poisons its own pin.** Running a managed
  bundle creates `__pycache__` in the content dir — the content digest
  now ignores interpreter/runtime byproducts (`__pycache__`, `.pyc`,
  `.venv`, `node_modules`, …), so the second spawn stops failing with
  "content no longer matches its pinned digest". Existing broken
  installs self-heal on the next sync. The bundle's not-ready error also
  got managed-aware guidance (swap the interpreter; never `uv sync`
  inside the managed content dir).


### Added (source management page, 2026-10-27)
- **A full management page per posting source** (`/sources/<id>`, *Manage*
  on each source row): overview (status, last/next run, ingested counts,
  errors), the merged query plan inline, configuration (search source +
  queries per sync), and a **run history** — started, trigger, status,
  duration, items synced, errors — with per-run **Run again** and page
  actions (run now / test / pause / remove). Backed by a new
  **source-run ledger**: every sync attempt records one row (the worker's
  retries are honest extra attempts).

### Fixed (query plan freshness, 2026-10-27)
- **The Query plan dialog fetches the live plan when it opens** — a
  long-lived page could show a stale (or empty) plan from before the
  first radar-mode sync computed it. The empty states now say what is
  actually true: radar-mode sources point at *Sync now*, static sources
  say Follow my radar is off.


### Added (query plan management, 2026-10-26)
- **Query plan per posting source** — a *Query plan* button on every job
  source row opens the merged-query management view: all rotating role
  groups (the next one marked), the grouping mode (AI-curated vs
  deterministic) and its compute time, the location, the effective
  arguments (queries per sync, pages, interval, nav pause, budget) and
  the cadence from the source-sync schedule. The API's `query_info` now
  carries the full plan (groups, rotation index, per-term provenance).

### Added (job source removal, 2026-10-26)
- **Job source connectors can finally be deleted** — a Remove button per
  source row with an explicit destructive confirmation showing the exact
  counts (the schema's cascade is deliberate: the source's ingested
  postings, and the applications/autopilot rows derived from them, go
  with it — the dialog says so before you confirm). The source view now
  reports `posting_count` so the impact is visible up front.

### Added (zip bundle import, 2026-10-26)
- **Import bundle (.zip)** on the extension sources panel: hand over a
  zipped bundle instead of typing a path — it is staged as a pinned
  source and flows through the identical consent + digest-pinned install
  (the zip itself is never executed; update = upload again + re-consent).
  Zip hygiene is enforced (path-escape/symlink refusal, entry and size
  caps); like local-path sources this is a dev/test feature. In the
  desktop shell the button opens the native file picker.

### Changed (extension source add/edit UX, 2026-10-26)
- **Add extension source is now a two-step wizard** (family kit
  `AddIntegrationSourceDialog` `kind` mode): first choose the source type
  as cards — *Git repository* or *Local folder* — then only that type's
  fields appear (local prefills `branch`/`main`). Sources gained an
  **Edit** button (pencil) that reopens the dialog prefilled and updates
  the descriptor in place (`PATCH /admin/extensions/sources/{id}`) —
  no more delete-and-re-add to fix a typo. The remove button semantics
  are unchanged (installs park, data never deleted).

### Fixed (extension source add form, 2026-10-26)
- **Adding an extension source no longer mis-submits refs.** The dialog
  validated value-less `tag-pattern`/`branch`/`commit-pin` strategies at
  the schema seam with an opaque error, and `release-tag` on a tagless
  repo failed with an unhelpful empty-glob message. The form now blocks
  value-less strategies with a clear message, and a tagless repo gets an
  actionable hint ("release-tag picks the latest tag — use branch or
  commit-pin, or add a release tag").

### Added (radar-driven ingestion, 2026-10-26)
- **Posting sources can follow your job radar.** A source marked *Follow
  my radar* (the new **Search source** switch on the source form) takes
  its keywords/location from your Job Radar instead of its own static
  config — one focused role group per sync, rotating, so traffic stays
  constant however many keywords your radar holds. The form shows the
  effective query and rotation position (nothing hidden); radar edits
  recompute the query plan in the background. Grouping is AI-first: with
  a provider configured (the normal case) an AI curator clusters
  near-duplicate terms into role groups — and without one, a
  deterministic auto-merge groups near-duplicates the same way, with
  un-curated plans quietly upgrading the moment AI is available.
  **Queries per sync** (1–3, default 1) sizes a sequential batch of
  rotating groups — each extra query runs one after another with a
  jittered pause in between, never in parallel, and the ban-safe
  defaults hold the traffic line. MCP-script sources also gain a
  **Tool options** JSON field so tool-level settings no longer need to
  ride the command line, and a source minted from an imported bundle
  now shows **the bundle's own settings form** (its declared fields)
  instead of the transport/command plumbing.

### Changed (provider settings adoption, 2026-10-26)
- **Settings → Tools → Web search renders through the family
  `web-search-providers` module** (assistant-ui 0.72–0.74; dependency
  bumped `^0.68.0 → ^0.74.0`). Configured providers are now provider
  cards — type/priority/disabled/no-key badges, the probe result as the
  connection line — with every management action (enable/disable,
  reorder, test, edit, delete) in the card's ⋯ menu, deleting asks for
  confirmation, and **Add provider** opens a choose-then-configure
  wizard (provider tiles → catalog-driven form in a modal) that seeds
  the connection name (`Tavily`, `Tavily 2`, …) and keeps the main page
  minimal (key, get-key link, base URL for self-hosted instances;
  name, endpoint override and the timeout/result-count tuning fields
  live under Advanced). The tuning fields now persist through the API
  (the form never sent `timeout_ms`/`max_results` before), and the
  vendored family catalog re-synced (hosting chips, current get-key
  URLs). The AI-configuration trio already rendered through the family
  assembly and is unchanged.

### Added (radar digests, 2026-10-26)
- **Plan 129 phase 4b — the radar's match digest ships.** An enabled
  radar with a cadence now provisions its own per-user schedule
  (instant ≈ every 15 minutes, daily at 08:00 UTC, weekly on Mondays);
  each run evaluates the saved configuration as a live search and emits
  a digest through the notification funnel only when there are unseen
  matches — identical runs dedup, and a disabled radar or `off`
  cadence removes the schedule. New schedule kind `user_radar_digest`
  + job type `radar_digest` (migration `0058` widens both CHECKs).

### Added (job radar, 2026-10-26)
- **Plan 129 phase 4a — the job radar: configure your job search once.**
  A new Settings surface (`/settings/radar`) saves the profile's search
  configuration — keywords, preferred locations, work mode, seniority
  bands, a salary floor on the normalized annual basis, and a match
  digest cadence (instant/daily/weekly; digest delivery rides the
  notifications wave). Explore gains a **My radar** button that runs the
  saved configuration as a live search, and
  `POST /postings/preview-radar` powers a no-save **Preview matches**
  action in the form. Per profile (each profile keeps its own radar);
  `source_keys` is schema-ready for per-user source follows. New
  additive migration `0057` (`job_radars`).

### Added (structured prerequisites, 2026-10-26)
- **Plan 129 phase 3 — stated prerequisites become typed data.** The
  deep-extraction pass now returns a `prerequisites` list (kind ∈
  degree | certificate | license | language | other) with a label, a
  verbatim evidence quote and per-row confidence; low-confidence rows
  are suppressed like every other field. The posting detail page shows
  them grouped under a Prerequisites heading, and the deterministic fit
  score's prerequisite dimension matches certificate/license rows
  against the profile's certification entries — a stated certificate
  with no profile match caps the dimension at 6.0 and says so ("not
  evidenced"); degree rows are note-only (the level comparison rides
  the education field). Certification changes invalidate cached fit
  scores. Extraction version bumps to 4, so demand-path re-extracts
  pick the field up.

### Added (salary normalization, 2026-10-26)
- **Plan 129 phase 2 — salary figures become comparable.** Postings now
  carry a stated `salary_basis` (gross / net — NULL when the source
  never said, and the app never guesses) and an annualized range
  computed at ingest and at extraction (posted amount scaled to a year
  on its own basis — no FX, no gross/net conversion; an unknown period
  annualizes to unknown). The Explore salary filter and the salary sort
  run on the normalized pair, so a monthly and a yearly posting are no
  longer compared unit-blind; existing rows were backfilled by
  migration `0056`. Cards show the figure as posted **and** the
  annualized approximation, with the basis named when known.

### Added (company section, 2026-10-25)
- **Plan 129 phase 1 — the Companies section lands (`/companies`, beta).**
  A new sidebar surface over the normalized employer entity: every
  company with open postings, busiest first, with a detail page per
  company — reviewed facts (type, size, HQ, founded, industry,
  description), financial claims that each carry their own source and
  as-of date (revenue / valuation / market cap / funding / net worth —
  unknown stays explicitly unknown, never guessed), derived hiring
  signal (seniority mix, work-mode split, top locations), and all of
  the company's open postings. Admins maintain facts via
  `PUT /admin/companies/{key}`; org merges re-point a lone profile
  (flagged for review) and refuse to merge two. New migration `0055`
  (`company_profiles`, additive). Ships with the feature registry
  entry, docs page, demo-tour scene and en/de/el strings.

### Fixed (connector SDK docs, 2026-10-25)
- **Plan 128 — the connector SDK doc set is pinned to the law it
  describes.** Drift had accumulated behind a structurally green docs
  gate: the template manifest example printed without `entry`/`mcp`/
  `docs` (it failed registration as printed), a retired rule (fixed
  `extension.py`/`server.py` filenames deciding the tier) was still
  stated as law in six places, and the reference error table disagreed
  with the charter (`io`, `budget`). All corrected, plus coverage: the
  full manifest field set and constraints, `RawPosting`'s fields and
  closed enums, the `PostingConnector` surface, the family-vs-host
  capability vocabulary, per-extension docs bundles, the bounded 7E
  error-detail object, the `release-tag` ref strategy and an honest
  out-of-scope list. New `backend/tests/test_sdk_docs_truth.py` wall —
  every manifest printed in `docs/dev/sdk/` is materialized and run
  through the vendored registration validator, the verbatim claims are
  compared to their pinned files, and the error/RPC/knob tables are
  compared against the charter and `Settings`. A code block that lies
  now fails the suite.

### Added (economic context schema, 2026-10-25)
- **Plan 127 slice 3.0 — the Economy data layer lands (no UI yet).**
  Schema for the money-flow evidence layer: region join keys + alias
  cache, versioned dataset packs, dimensional series with
  evidence-bearing observations (four provenance tiers), code
  crosswalks, occupation exposure scores, the scenario/claim registries
  and per-user watchlists. Purely additive migration `0054` via the plan
  113 design-review route; nothing is exposed in the UI until the T1
  surfaces land.
- **Plan 127 slice 3.1 — region resolution + coverage contract (backend
  only).** Deterministic offline gazetteer resolution (profile
  country/city → canonical region: accent/case folding, alias cache,
  homonym candidates for the caller to disambiguate) and the honest
  coverage summary (the most specific *active* series wins; no data
  reads as "no data", never as an estimate). Ships with a starter
  gazetteer seed (`./scripts/seed.sh`); no UI surface yet.
- **Plan 127 slice 3.2a — market-data provider registry + first Layer-1
  source (backend only).** Sources are now **extension bundles**: each
  lives under `backend/app/extensions/builtin/market_data/<key>/` with
  its own `extension/v1` connector manifest (the charter's
  `ObservationCreate` item contract), and core holds only the contract,
  the bundle/manifest loader and the ingest seam — adding a source never
  edits core. Registration is fail-closed (manifest vs provider
  cross-checks, duplicate keys, research-only licenses refused).
  Third-party sources arrive through `career_assistant.market_data`
  entry points behind the new `market_data_plugins_allowlist`. The first
  bundle is World Bank WDI (country-level worldwide, open license, no
  key) with fixture-driven parsing and guarded-transport fetching; ingest
  writes `econ_packs` / `econ_series` / `econ_observations` with
  idempotent upserts, revision history and vintage supersede. Adopting
  the existing BLS/Adzuna demand adapters into the registry, plus the BLS
  OEWS/EP and OECD bundles and the scheduler trigger, land in 3.2b.

### Changed (wave residuals, 2026-10-25)
- **Tour screenshots regenerated** against the seeded demo workspace —
  first capture set including the career-paths explorer and the four
  beta surfaces (postings, autopilot, interviews, growth); gallery,
  manifest and the animated tour GIF rebuilt.
- **Family settings-map re-vendored** from the dev canonical (ADR-0033):
  career's Account → Appearance locale switcher, the notifications tab
  channel surfaces, the connectors-hosted MCP server section, and the
  `tools.translation` alignment note are now canonically recorded
  (byte-identical re-copy; `verify-wiring.sh` sm probe green).
- **`.env.test` untracked** (family secrets-probe S2): the pytest env file
  ships as `backend/.env.test.example` and `./scripts/run-tests.sh`
  self-bootstraps it on first run — fresh clones work with zero manual
  steps; existing checkouts keep their local file (plan 126).


### Added (career path explorer, 2026-10-24)
- **Plan 125 — career paths are a destination.** New `/paths` explorer
  (beta, sidebar entry "Career paths"): curated + your own paths +
  computed routes, filtered by target job / family / stage. One typed
  `PathView` renders through a modular `PathRenderer` in three views —
  graph (default), tree (reduced-motion fallback) and list — with
  keyboard navigation and reduced-motion support.
- Marks on paths and steps (`interested` / `pinned` / `dismissed` +
  note) stored in `user_path_flags`; marks are preferences and never
  feed fit or rankings (wall-tested). Dismissed steps leave the path
  header's profile-completeness count.
- Path editing with fork-on-edit: curating is ours, editing is yours —
  "Fork to my paths" copies a curated route into a personal one; add,
  branch (`parent_step_id` + `edge_label`), reorder, optional-mark and
  remove steps on your own copies. Chat-created paths and manual
  creation are review-first drafts: nothing activates automatically.
- Chat creation flow: a checkpointed LangGraph draft flow
  (`app/ai/graphs/path_draft.py`, task `path_draft`) grounds the request
  with `search_jobs`, proposes missing jobs through the existing catalog
  moderation queue (never auto-activated), and renders the structured
  draft in chat as an embedded path preview with "Save to my paths".
  `my_paths` joins the read tool registry (chat + MCP projection).
- Product integration: JobDetail's path rows render through the same
  `PathRenderer`; the growth near-miss radar and growth handoffs link
  into the explorer; JobDetail paths and the explorer share the
  `/jobs/{ref}/paths` family of endpoints (now including your own
  copies).
- Docs: `docs/user/career-paths.md`, feature-registry row (`/paths`,
  beta) with a demo-tour scene, README feature-status row.
### Fixed (manual_url 304, connector conformance v1, 2026-10-24)
- **`manual_url` no longer treats HTTP 304 as an error.** A conditional
  GET answered "Not Modified" (the cached page is still current) was
  surfaced as a typed `provider-error`, failing the source sync for
  perfectly healthy sources. It now short-circuits to an empty success
  that re-stamps the cache state — the same shape every other builtin
  connector already had. Caught by the hardened family conformance kit
  (contracts v1: the new 304 floor).

### Changed (generated wire types, 2026-10-24)
- **Plan 123.4 — the wire contract is now generated.** The SPA's API
  types come from `contracts/openapi.json` via openapi-typescript
  (`src/types/api.gen.ts`, regenerated by `npm run gen:api`; a
  regenerate-and-diff CI check blocks drift). Hand-maintained wire
  types are gone; what remains in `src/types` are view models for
  JSONB payloads the contract intentionally leaves open (chat message
  metadata, posting extraction) and SSE shapes outside OpenAPI.
  Backend responses tightened per-schema where raw `dict` degraded the
  wire: proposal diff rows, university detail, admin scheduler and
  i18n surfaces, growth plans/radar, market snapshot, check-in,
  bootstrap (incl. the AI-status payload) and the explore facets.
  No route or endpoint changed.

### Changed (codebase restructure, 2026-10-24)
- **Plan 123 — structure-only wave, zero behavior change.** The 2,660-line
  `profile_proposal_service` is now the `app/services/proposals/` package
  (kinds / anchors / diff / snapshots / apply / preview / telemetry +
  lifecycle core); `app.services.profile_proposal_service` stays as the
  stable import surface. Backend domain packages, frontend feature
  folders, generated wire types, JSON seeds and the enum split land in
  the following commits of this series. No route, schema or API changes.

### Added (demand data, GitHub intake, source health, 2026-10-22)
- **Demand import is live** (plan 122 phase 3): the dormant
  `system_demand_import` schedule now enqueues a `demand_import` job that
  reads market-data sources (BLS wage/employment series, Adzuna job-market
  history) and writes salary/outlook observations into `market_snapshots`
  and `jobs.demand` with **field-level provenance** (source, dataset,
  observed date, URL). Market sources live in Settings → Tools →
  Connectors as **Market data**.
- **GitHub intake** (Profile → Import → **GitHub**): preview a public
  GitHub profile, tick repositories and create **draft** projects with
  achievement highlights — review-first, never auto-written, and
  repositories already on the profile are skipped.
- **Source health and pause/resume** (plan 122 phase 3): Settings → Tools
  → Connectors groups sources by kind (Job boards, Market data,
  Universities, Search, Inbound webhooks), shows a health badge
  (healthy / degraded / failing) with the last successful run, and lets
  an admin pause or resume a source without deleting it.

### Added (keyed web-search providers, 2026-10-22)
- **Web search supports five keyed providers** (plan 122 phase 2):
  **Tavily**, **Brave Search**, **Exa**, **Serper** and **Google
  Programmable Search** join SearXNG in Settings → Tools → Web search.
  Keys are sealed in the settings row (last-4 hint only), the ordered
  fallback is unchanged, and every call rides a new guarded transport —
  SSRF/egress guard, DNS pinning, per-host rate caps, response caps and
  **refused redirects** so a provider key can never follow a redirect.
  Google PSE asks for its engine id (cx) in the row form.

### Added (DACH board pack, 2026-10-22)
- **Five new German-market job sources** (plan 122 phase 1): **Personio**,
  **JOIN.com**, **Recruitee** and **Teamtailor** employer career-site feeds
  plus **StepStone/Xing** job alerts. Each ships as a bundled T1 connector
  with a file manifest, its own docs tree, captured-truth fixtures and
  watermark incremental sync; the StepStone/Xing alert URL is a sealed
  secret slot, never stored in config. Settings → Tools → Connectors lists
  them with per-source config.
- **EUR/CHF dot-thousand salaries parse correctly** (plan 122). Strings
  such as `52.000 - 65.000 €` now read as 52 000–65 000 per year instead of
  52–65; the parser is currency-aware, handles Swiss apostrophes, German
  period words (`pro Monat`, `pro Stunde`) and is locked by fixtures.

### Fixed (desktop upgrade path, 2026-10-22)
- **A populated desktop database upgrades past the 0051 schema wave**
  (plan 122 commit-zero). `career_path_steps.edge_label` and
  `profile_proposals.origin` were added `NOT NULL` without a surviving
  server default, so SQLite's batch rebuild failed on any instance that
  already had rows (`_alembic_tmp_career_path_steps.edge_label`). Both
  columns now keep their defaults, and a populated-SQLite upgrade
  regression test pins 0050 → head.

### Added (German and Greek UI, catalog translations, 2026-10-22)
- **The interface ships in English, German and Greek** (plan 121).
  Settings → Account → **Appearance** switches the language per user
  (admins also set the instance default); the choice applies immediately,
  sets `<html lang>`, and drives number/date formatting. Every remaining
  hard-coded UI string moved into the translation catalog — a new reverse
  lint fails the test suite on raw English in pages/components, and the
  unused-key detector keeps the catalog honest.
- **Catalog labels now follow the UI language through review-first
  overlays** (plan 121.4). Settings → Taxonomy → **Catalog translations**
  drafts job/skill/family labels with AI; drafts never render, and each
  one is reviewed against its base label before approval. Approved
  translations flow through the catalog, rankings, feed, skill lists and
  the CV context; university names stay authoritative.
- **Translation batches are an audited AI task** (`translate`): the
  gateway records every batch in `ai_generations`, and the offline
  maintainer script writes the locale files. `check_translations.py` is
  now a blocking CI gate for locale completeness.

### Fixed (MCP endpoint routing, 2026-10-22)
- **The MCP endpoint actually answers at `/mcp`** (plan 119.2). The
  mounted Streamable-HTTP app served at its own root while the mount
  stripped the prefix, so `/mcp` returned `405`; the mount now serves at
  the documented URL (no trailing-slash redirect) and the session
  manager's lifespan is composed into the app lifespan.

### Added (MCP connection surface, 2026-10-22)
- **MCP is now a real connection surface** (plan 119.2). Settings → Tools
  → Connectors → **MCP server** shows the Streamable-HTTP endpoint,
  manages **tokens** (mint with a label and scopes — the secret is shown
  exactly once — plus rotate and revoke; rotation kills the predecessor
  immediately), offers copy-ready **Claude Desktop** and **generic HTTP**
  client snippets, lists the **live tool surface with its scopes**, and
  shows **recent MCP calls** from the audit ledger. Tokens are stored as
  hashes in `mcp_tokens`; every call is budget-checked, per-host
  rate-limited and audited. An admin **write-access switch** (default
  off) gates all write tools.

### Added (MCP write scope, 2026-10-22)
- **MCP can now write — only through approval cards** (plan 119.4). An
  admin switch (default **off**) plus a per-token `write` scope adds
  `profile_update`, `application_transition` and `cv_ops`. Every call is
  an ADR-0015 Class-B card: `profile_update` opens the real profile
  proposal card with its diff; the other two are confirmation cards that
  run through the application/CV services on approval. Each card carries
  its origin (token label + request id), appears in the MCP section's
  pending list, and is budget-checked, rate-limited and audited like any
  other call. With the switch off, write tools are absent from the
  client's tool list.

### Added (MCP resources and prompts, 2026-10-22)
- **MCP clients can browse and plan, not just call tools** (plan 119.3).
  The server now publishes resources — `career://profile` (a
  privacy-minimized digest), `career://applications`,
  `career://saved-searches` and `career://cv/{id}` — and three prompts
  (`tailor_cv_to_posting`, `prepare_interview_plan`,
  `summarize_my_fit`). Resources return only the token owner's data;
  prompts carry references, never data. A token that is not bound to a
  user sees no user-data resources, and a read-only token never sees a
  write tool.

### Added (assistant read parity, 2026-10-22)
- **The assistant can now answer questions about your own activity** (plan
  119.1). Alongside the application reads from plan 116, chat and MCP
  clients can list your **saved searches**, read recorded **market demand
  history** for a job family or role, and open the **fit breakdown** behind
  one posting or catalog job (deterministic dimensions and gate reasons,
  never a guessed score). Empty results are stated as "nothing tracked
  yet" with the page that creates them instead of a made-up summary.

### Fixed (PDF engine flake, 2026-10-22)
- **CV export no longer degrades on a transient Chromium launch failure**
  (plan 119). The PDF engine retries the launch once across every
  browser channel before reporting "no engine on this host", so a
  parallel test/render burst cannot silently turn page-count gates and
  PDF export into the print-view fallback. The skip wall now also pins
  that dynamically-raised capability skips (not only marked ones) are
  recorded against the reviewed allowlist.

### Changed (Explore & fit performance, 2026-10-22)
- **Explore stays fast as the job board grows** (plan 120). Filters
  (including minimum education and language requirements), counting and
  paging now run in the database instead of loading every matching
  posting into memory; `total` is exact and cursor pages cannot drift
  when new postings arrive. Fit scores are cached and written through as
  they are computed — the posting detail, the feed and Explore read the
  same cache, and a background refit sweep backfills it in batches.
  Fit- and relevance-sorted Explore rank the newest matching postings
  (a bounded window of five pages, at least 100 and at most 500 rows);
  the facet sidebar's counts are unchanged and still live. No schema
  change.
### Added (notification reach: email, webhooks, calendar, RSS, 2026-10-22)
- **Notifications now reach your inbox, your team chat and your calendar**
  (plan 117). Settings → Notifications gains an **email** channel (a
  confirmed notification address, optional digest mode, and an admin SMTP
  transport whose password is sealed at rest), a **webhook** channel with
  Slack/Teams/Telegram/ntfy payload presets, SSRF-guarded URLs, a shared
  token header, background retries and a test-delivery button, and
  **calendar / RSS subscriptions** built on rotatable tokens: the `.ics`
  feed carries admission deadlines, application deadlines, scheduled
  interviews and follow-up review days with stable UIDs, while the Atom
  feed follows a saved search (or all new postings). Per-kind routing
  sends any notification kind to email or a webhook; follow-up reminders
  keep their own per-stage overrides. Email respects quiet hours by
  waiting for the digest run, webhooks queue, and pull feeds are never
  suppressed. Tokens are shown once, stored only as hashes, revocable and
  rotatable; revoked links answer `404`.

### Added (application tracker, 2026-10-21)
- **Your applications finally have a home** (plan 116). A new
  `/applications` page shows the pipeline as a board (default) or a
  list: stage columns, applied/deadline/next-follow-up dates, linked CV
  and cover-letter thumbnails and an unread-activity dot. The drawer
  holds the reverse-chronological timeline, a note composer, stage
  moves, document links, follow-up snooze and close-with-outcome; every
  real stage move writes exactly one timeline event. **Track
  application** on a posting creates the row, the dashboard shows a real
  saved → applied → interviewing → offers funnel, and follow-up
  notifications deep-link into the drawer. Follow-up reminders now run
  on a configurable cadence (default 7 and 14 days) with
  interview/offer check-ins, editable in Settings → Notifications or
  from the tracker; the assistant can read your pipeline and proposes
  stage changes and notes as approval cards that resolve through the
  same service as the forms.

### Removed (dead Studio copilot mirror, 2026-10-21)
- **The chat no longer mirrors a live copilot turn into the CV builder.**
  Chat sessions stopped being bound to a CV in plan 114 (the builder runs
  per turn through a CV attachment), so the plan-67 mirror, its
  `CopilotActivityCard`, the CV-bound chat empty state, the "Open in
  builder" chat header action and the builder-link trace chip could never
  appear. They are deleted; the builder copilot itself is unchanged —
  builder turns, their persisted trace, the attachment handoff and the
  "Profile changed" live-sync all keep working. No user-visible surface
  changes.

### Removed (no-BC legacy sweep, 2026-10-21)
- **Every remaining code-level compatibility path is gone** (plan 114;
  the no-BC directive). Saved searches validate strictly against the
  explore-filter vocabulary (the pre-plan-32 `{"remote": true}` shape is
  gone), CV variant pins have exactly one key form (`{source}:{id}`; the
  `:bullets` read tolerance is deleted), a chat session is never bound to
  a CV any more (the builder runs per turn via a CV attachment +
  build-intent wording — plan 78's only route), and proposal cards carry
  the snapshot's real child ids. Six enum classes no code path could
  reach were deleted from the vocabulary registry, and nineteen unused
  API-client functions left `frontend/src/api/*` (a new wall fails an
  export with no consumer). No user-visible surface changes: every
  removed path only served a shape that nothing has written since plans
  32/78/99/110.

### Changed (failure copy is sanitized, 2026-10-21)
- **Failure messages cannot leak credentials or provider dumps.** Connector
  sync failures, university-document parse errors, AI provider connection
  tests, chat/tool errors and the CV builder's op results now pass through
  one sanitizer (`sanitize_error_detail`) and, where the operator needs the
  detail, log it with the stack trace instead of showing it. Unconfigured /
  budget / rate-limit AI failures keep their typed copy. No behavior change
  on the happy path.

### Added (first-run AI setup, 2026-10-21)
- **A fresh install now walks you through connecting an AI provider**
  (plan 118). The bootstrap payload reports the effective AI state
  (`ai: {configured, provider_type, default_model, task_coverage,
  mock_active}`), an unconfigured app opens the new `/onboarding/setup`
  step on boot, and every surface that needs a provider (chat empty
  state, the CV builder's AI actions, generate-with-AI, Autopilot) offers
  the same setup prompt until one is configured. The step composes the
  assistant-ui AI-settings kit — provider tiles → guided form → review →
  connection test → task assignments — is skippable with a persisted
  dismissal, and the desktop tray gained **Configure AI provider**. AI
  failures (unconfigured, budget exhausted, rate limited) render typed
  copy instead of the raw provider message, and a **Mock provider active —
  dev only** chip is visible in the header whenever the mock serves a
  call. No schema change: the skip rides a typed `profiles.preferences`
  key.

### Changed (beta pages un-gated, 2026-10-21)
- **Live postings, Career Autopilot, Interview prep and the Growth toolkit
  are reachable from the sidebar** — they were hidden behind a five-tap
  lock icon (a dev-mode easter egg), while the dashboard and onboarding
  already linked into them. All four now render a **Beta** chip with one
  expectation line from a single feature-state registry
  (`frontend/src/config/features.json`); the easter egg is gone. The demo
  tour shoots the same four pages, and the README/feature-status table is
  checked against the registry by the test suite.

### Added (cover letters shipped, 2026-10-21)
- **Cover letters are available.** Every posting's **Draft cover letter**
  button now works (it previously had no handler and was disabled), and
  CV Studio's **New cover letter** modal creates a letter from a saved
  posting and an optional base CV. Letters use the existing brief,
  evidence-cited AI drafts, template rendering, versions and exports —
  no new surfaces, just the two entry points that were gated.

### Internal (plan 113 schema foundation, 2026-10-21)
- **Application pipeline schema foundation.** `applications` +
  `application_events` replace the application fields on
  `posting_interactions` (seen/saved/hidden stay there); the apply path
  writes the first `stage_change` event. The wave also lands the shapes
  plans 114–125 consume (follow-up rules, feed tokens, per-channel
  notification config, inbound webhook endpoints, catalog label overlays,
  MCP tokens, career-path branching/flags, fit analytics columns) in two
  migrations, so no later plan needs one. No user-visible behavior change.

### Added (per-extension docs surface, 2026-10-19)
- **Connector documentation is now served in-app** (plan 34 wave 8):
  `GET /api/v1/admin/postings/connectors/{key}/documentation` returns the
  bundle's `extensionDocsTree` + markdown (opens on the landing page,
  traversal-safe, fence-aware raw-HTML neutralization); the Tools →
  Connectors source rows gain a **Docs** action for connectors whose
  manifest carries the docs pointer (the documented set: the three job
  boards + mcp — absent pointer, no affordance). The connector's own
  `security.md` now embeds the T3 perimeter disclosure as a verbatim
  blockquote (byte-checked by the suite). The vendored
  `app/extensions/contract.py` joins the mypy exclude (study's precedent —
  strict-mode findings in a byte-identical canonical are the dev
  canonical's; the gate is green again after the unification wave's sync).

### Changed (manifest unification, 2026-10-19)
- **Every builtin connector's manifest is now a FILE at the bundle
  root — `builtin/<key>/manifest.json` — never code-declared** (the
  family-wide one filename/one form law; D18 clean break, no dual
  path). All nine builtins (csv, jsonld, rss, ats_api, manual_url,
  arbeitnow, remotive, jobicy, mcp) extracted with identical content,
  plus the envelope-shared fields filled honestly: license corrected
  to the repo's Apache-2.0 (the old code default said MIT),
  `repository` added, closed-vocabulary `categories` (job boards →
  `search`, csv → `data`, mcp → `developer`). The `connector_manifest`
  helper is deleted; `PostingConnector.manifest()` is now the
  file-loader (`builtin/<key>/manifest.json` by convention,
  `manifest_file` override for out-of-tree T1 entry-point plugins).
  Registration semantics unchanged: same envelope validation, same
  self-disable reasons — a missing or corrupt `manifest.json` fails
  registration exactly like an invalid manifest.
- **Registration now validates the per-extension docs binding (plan 34
  §10.5)**: a manifest carrying the `docs` pointer must ship a
  `docs/docs-tree.json` that exists and validates (extensionDocsTree
  form + wall semantics) — a broken promise self-disables like an
  invalid manifest. The three real job boards + the T3 `mcp` builtin
  ship real docs trees (the mcp one carries the charter's T3 perimeter
  disclosure verbatim).
- **Fixed (found by the wave's red-checks): the registration-time
  envelope gate had swapped `contract.validate` arguments** (manifest
  passed as the schema, the bundled def as the instance) — the gate
  was inert and never rejected an envelope-invalid manifest. The
  arguments are now in the correct order and the new
  `test_builtin_manifests.py` pins both directions. (Health's registry
  carries the same latent swapped call — surfaced to the owner,
  out of this repo's scope.)
- Rider: `tests/fixtures/mcp_template_manifest.json` refreshed to the
  current `career-connector-template/manifest.json` (the template
  gained its docs pointer in plan 34 wave 7; the fidelity test was red
  on main).

### Fixed (security — the 2026-10-18 extension-platform evaluation, H1)
- **T2 secrets now ride headers only — URL substitution removed, and
  everything crossing back over the seam is scrubbed.** The evaluation
  found three leak channels in the sandbox's "structurally impossible"
  secret seam: (a) `cap.net.fetch`'s `finalUrl` returned the
  post-substitution URL (secret in the query) to the sandbox; (b)
  `polite_http` guard denials embedded the full substituted URL
  (`credentials in URL are not allowed: 'https://u:SECRET@…'`) in the
  error detail that crosses back; (c) the host substituted
  `{{secret:<slot>}}` into URLs at all — exfiltration by design to any
  domain the manifest declared at consent (URLs leak via logs,
  redirects, Referer and error paths). Owner policy: **secrets ride
  HEADERS only** — a placeholder in a fetch URL is a typed `invalid`
  at the seam; `finalUrl` and every error detail are scrubbed of
  resolved values before crossing back (upstream reflections of a
  received credential re-substitute to the placeholder); the vendored
  guard now redacts userinfo/query from any URL it embeds in a denial
  (dev-canonical change, re-synced family-wide). New back-crossing
  walls: the audit's two one-liners (query-secret URL, userinfo-secret
  URL) are refused typed; a reflecting redirect cannot leak the token
  through `finalUrl` or the credentials-in-URL denial; an end-to-end
  child probe confirms the typed refusal and a clean envelope while
  header substitution keeps working.

### Added (the connector SDK documentation set — plan 34 wave 2)
- **The connector SDK docs are now a ten-chapter, SDK-grade doc set at
  `docs/dev/sdk/`** (overview, quickstart, core concepts, installation,
  authoring, five recipes, security, reference, versioning,
  troubleshooting) following the family's extension-docs taxonomy —
  replacing the single `docs/dev/extensions.md` page. The quickstart is
  real: clone the connector template repo, import it as a local source,
  consent, enable, sync — verified end-to-end, with the transcript in
  the doc and the same pipeline pinned by the e2e walls.
- **New user guides**: [Add a job source](docs/user/add-a-job-source.md)
  (the zero-config boards, with the honest Remotive robots caveat),
  [Import extensions from git](docs/user/import-extensions-from-git.md),
  [Consent, explained](docs/user/extension-consent.md) (the tier
  disclosures verbatim), [Chat tools, risk badges and
  approval](docs/user/chat-tools-and-approval.md), and [Extension
  troubleshooting](docs/user/extension-troubleshooting.md).
- **The doc set's navigation tree validates as a contract**: the
  family's `docs-tree.schema.json` + fixtures are vendored into
  `contracts/` (byte-identical via the dev sync), and a new backend
  test walls `docs/dev/sdk/docs-tree.json` — schema + fixture suite +
  unique ids, resolvable files and chapter conformance.

### Added (the first real content — bundled job-board connectors, ADR-0040 T1)
- **Three real job boards are live, zero-config: Arbeitnow, Remotive,
  Jobicy.** New bundled T1 connectors over free, no-auth public JSON
  job APIs — no credentials by design (the manifests declare no secret
  slots by absence), network scoped per-board to the real API hosts
  (`net` + `sync`), polite per-host request budgets, and watermark
  incremental sync (`posted_at` boundaries in `next_state`, plus the
  runtime's conditional-GET validators; unchanged content dedups by
  content hash). Optional config only: tag/category filters and
  max-items caps with sane defaults, so an empty config is a working
  source. Mapping stays honest — slug/id external ids, free-text job
  types mapped only where unambiguous, Remotive salary strings parsed
  into structured ranges where parseable, Jobicy's structured salary
  and job levels carried through, malformed rows surfacing as typed
  `invalid` errors that never persist. Wire shapes were captured from
  the live APIs (2026-10-17), which surfaced real drift: Arbeitnow's
  documented endpoint now redirects home (the connector targets the
  live `/api/job-board-api`) and Jobicy v2 grew cursor paging (walked,
  bounded). One recorded deviation: Remotive's robots.txt disallows
  `/api/*`, so the fail-closed robots law denies its live syncs under
  the default posture (typed `net-denied`, pinned by a fixture built
  from the captured robots body); the documented
  `CAREER_CONNECTOR_RESPECT_ROBOTS` escape hatch is the operator's
  explicit decision. The same manifests ship as adoption data in the
  sibling `career-connector-template` repo (`connectors/`) for hosts
  that don't bundle them. Tests: per-connector fixture walls from the
  captured payloads through the real runtime stack (dedup, watermark
  increments, malformed rows, 429, robots denial, domain-drift
  redirects) plus the vendored conformance kit — no network in unit
  tests.

### Changed (the integrations UI swap — plan 33 Phase B / ADR-0040 D25)
- **The connectors settings surfaces render through the family kit.**
  `@neuronection/assistant-ui` grows the plan-33 integrations UI kit
  (contract-generated vocabularies + presentational modules), and this
  app's local-first implementations swap onto it in the same commit:
  the extension-sources surface (sources list with pinned refs, gitops
  indicators, verbatim-reason candidates, grouped installs) now renders
  through `IntegrationSourcesList`, the add-from-git flow through
  `AddIntegrationSourceDialog`, the two-step consent through
  `ConsentDialog` (the T3 perimeter disclosure still renders VERBATIM
  from the backend payload — law text as data), the job-source rows
  through `IntegrationInstancesList` (probe/sync stay app-owned domain
  actions), and the catalog-driven config form through
  `IntegrationConfigForm` (sealed x-secret slots, async probe shape).
  The local `ConsentDisclosure` + `InstallRow` copies and the hand-rolled
  forms are deleted. The library pin moves to ^0.67.0 (the owner's next
  publish wave — surface-renderer + the kit, one Version-Packages run).

### Added (the D20 destructive-confirm runtime funnel — plan 32 follow-up / ADR-0011 / ADR-0015)
- **Destructive chat tools confirm every call, through a card.** Every
  chat tool now carries its ADR-0011 risk class (`read-only |
  state-changing | destructive`, registration-gated against scope). A
  destructive call can no longer execute directly: it becomes an
  ADR-0015 Class-B proposal card on the existing HITL machinery
  (idempotent resolve, notification fanout, cross-session inbox, live
  chat card with two-step confirm) and runs exactly once on that card's
  approval — re-validated server-side, never from model output (the
  model sees only an awaiting-approval reference; feeding it back emits
  another card at most), never grant-bypassable. State-changing tools
  ride per-grant enablement: the tools catalog dialog gains a "Needs
  your enablement" section (`PUT/DELETE /ai/tools/{key}/grant`) — off
  by default, with a typed model-visible error while off. Read-only
  tools are unchanged. Bundled connectors can contribute chat tools by
  declaring `chat-tools` + a `tools` list in their manifest (riskClass
  required) and implementing `chat_tools()`; the registration bridge
  throws on any manifest/code disagreement. Both halves are audited:
  the card row and one `tool_run` audit row per execution.

### Fixed (the T2 frozen-packaging capability check — plan 32 Phase 5 follow-up)
- **T2 imports on frozen builds self-disable honestly instead of
  crashing at spawn.** The sandbox child spawns
  `<interpreter> -I -B child.py`, and a PyInstaller-frozen install has
  no real interpreter behind `sys.executable` — a spawn attempt could
  only fail opaquely. A capability check now runs before any spawn
  (enginecheck precedent): the child bootstrap must exist as a real
  file (the spec ships it as data at
  `_internal/app/extensions/runtime/sandbox/child.py`) and the
  interpreter must answer an isolated `-I -B` probe (cached per
  process); absent ⇒ the extension self-disables with a surfaced reason
  naming the remedy (run from source, or ship a bundled runtime at
  `<bundle>/runtime/python`). Detection logic pinned by mocked-lookup
  tests — no frozen build required.

### Added (the T2 sandbox runner — plan 32 Phase 5 / ADR-0030 Python port)
- **Imported code packs run sandboxed, behind the capability RPC.** An
  imported connector whose artifact is an `extension.py` module installs
  as tier **T2** (provenance-at-install; the consent surface renders the
  charter's "runs sandboxed, not reviewed" disclosure verbatim) and
  executes in one dedicated subprocess speaking `capability-rpc/1`
  (line-JSON over stdio per the vendored contract): `cap.net.fetch`
  through the polite runtime scoped to the manifest's declared domains
  on every hop, `cap.state.get/set` on the install row (charter state
  quota), `cap.items.emit` schema-validated against the manifest
  itemSchema, `cap.secrets.need` returning resolution status only —
  values cross host-side into the next fetch via `{{secret:<slot>}}`
  substitution, structurally never toward the sandbox. Frozen module
  surface enforced by a `sys.addaudithook` wall (no sockets, no
  subprocess, no filesystem, no env, no eval-family; imports limited to
  the vendored `capability` client + pure helpers), a per-call
  wall-clock watchdog (default 30 s, SIGKILL), a POSIX `RLIMIT_AS`
  memory cap, per-extension quotas (typed `budget`), one audit row per
  capability call on the `ai_generations` funnel, and
  `extension_sandbox_runs` records with boot reconciliation (host
  restarts close as `interrupted` — never extension failure). Sandbox
  death self-disables the extension with a surfaced reason; protocol
  violations recycle the child (typed `protocol`); version mismatch ⇒
  `unsupported`. Windows: the memory cap is NOT enforced in v1 (no
  pre-exec hook) — disclosed residual, the watchdog + quotas still
  bound. Owner gate-override recorded (2026-10-16): protocol parity is
  pinned by the shared capability-rpc artifacts + fixtures instead of a
  proven desktop implementation; the escape matrix
  (`tests/test_extension_sandbox.py`) and the rpc fixture wall are the
  acceptance criteria. Knobs: `CAREER_EXTENSION_SANDBOX_*` (see
  docs/dev/extensions.md).

### Added (declaration surfaces — plan 32 Phase 4 / ADR-0040 clause 16)
- **Career is now a declarative extension surface host.** Installed
  mini-app extensions (the `mini-app` kind, T0 — declarative data, no
  code) can declare `ui:page` / `ui:panel` surfaces whose nodes ride the
  charter's closed component vocabulary (stat/table/cards/filter-bar/
  select/badge/progress/actions/evidence) plus a declared T0 `data`
  block. `app/extensions/surfaces.py` validates every node at
  registration (unknown types/actions rejected, the evidence law
  enforced); `ui:window` degrades to the page on the web host; the run
  capability is honored as the typed-action funnel (run:export). The
  routed page lives at `/extensions/<extensionId>` (one nav row per
  enabled install; the kill switch removes both), rendered through the
  family SurfaceRenderer — never extension markup.
- **The reference CV-utility mini-app**: `cv-gallery/` in the sibling
  career-connector-template — a declarative CV theme/format gallery
  (layout cards with recommendation badges + mandatory evidence, a
  publish sheet, language/section-order/density facets from the
  configSchema), imported through the same consent-gated git-source
  pipeline (T0 declarative disclosure verbatim).
- **Shared renderer fixture wall**: both hosts' renderers satisfy
  `the family contract canonical/surface-renderer.fixtures.json` (12 cases — every
  component, degrade paths, the no-raw-markup law). Backend tests join
  the wall (vendored fixtures against career's surface gate); frontend
  tests render the same fixtures through SurfaceRenderer; the e2e suite
  imports the gallery and asserts the live DOM render end-to-end.
- The mypy ratchet grew to `app/extensions` (clean at adoption) and the
  latent order-dependent VAPID flake (the 0044 migration replay drained
  the suite's warmed keys) is fixed at its source: the migration-suite
  teardown regenerates the VAPID provisioning committedly.

### Added (extension sources & the import layer — plan 32 Phase 3 / ADR-0040 D13+D22)
- **Import connectors from git sources.** Admins add git sources
  (Settings → Tools → Connectors, the new CLI
  `python -m app.extensions.cli source …`, or the GitOps desired-state
  document), review the discovered extensions with their consent
  payloads, and install with explicit per-extension consent. Production
  descriptors are https-only by schema structure; a dev/test `local`
  file-path variant (the sibling template repo, dogfood checkouts) is
  gated off in production boots (fail-closed) and confined to
  `CAREER_EXTENSION_LOCAL_SOURCE_ROOTS` allowlisted roots.
- **Digest-pinned, consent-gated installs.** Every install records the
  sha256 content digest, the pinned ref, provenance (author/license/
  repository verbatim) and the consent event (who/when/what-digest),
  and lands content-addressed under `data_dir/extensions/<id>/<digest>/`
  — data on disk, never importable into the process. The install mints
  a **disabled** `mcp` job source that spawns `server.py` from the
  cloned content (T3 managed spawn); enabling is a separate explicit
  act.
- **No auto-apply path at all.** Updates are ref-move + digest-change +
  manifest-diff offers: capability growth or tier change re-consents,
  identical-content ref moves just move the pin, and digest drift on a
  pinned ref (tag force-move) is a loud failure — pins untouched, never
  a silent refetch. T0 data auto-apply exists only for byte-identical
  manifests.
- **GitOps reconcile** (boot + hourly `extension_reconcile` job + on
  demand) reads the admin-owned `extensions.desired_state` document:
  installs and moves pins only for the extensions it names, never
  auto-enables, never deletes data (structurally inexpressible);
  removal from the list parks installs disabled + tombstone-able;
  manual installs are never re-pinned (drift reported as status);
  failed fetches leave pins untouched and mark the source failing.
- **Private-repo sources** reference credential secret slots — values
  atrest-sealed, resolved host-side into the git environment (never
  argv, never logs); an inline token is structurally invalid at the
  schema seam.
- Admin API surface `/admin/extensions/*` (sources, installs, desired
  state, reconcile); the source-management UI extends
  Settings → Tools → Connectors with origin-class chips (`imported`
  never renders as official), consent disclosures (T3 perimeter copy
  verbatim) and update/park/tombstone affordances.

### Added (the script tier — plan 32 Phase 2 / ADR-0040 D9+D22, 2026-10-16)
- **External scripts can feed postings.** A new `mcp` connector (T3
  script tier) maps an external MCP server — local stdio subprocess or
  http endpoint — to a posting source: one allowlisted
  `fetch_postings(config, state)` tool returning the family envelope.
  Admin-opt-in (`CAREER_CONNECTOR_PLUGINS_ALLOWLIST` naming `mcp`);
  allowlist-off means the connector is invisible (structural). The
  script process runs outside the app's network perimeter by design —
  the consent/manifest copy says so verbatim (ADR-0040 clause 21) and
  the manifest declares no `net` domains — while the host governs the
  output: every row is validated against RawPosting app-side (required
  fields, http(s) URLs, char caps, 300-item cap, 8 KB raw/next_state
  caps) before anything persists. Per-source tool allowlist, 5–120 s
  per-call timeout (a timed-out tool fails its own source with a typed
  error, never the sync path), optional sealed `token` slot (http
  Bearer; secrets never cross to the script), and one audit row per
  tool call through the existing `mcp_tool_call` funnel.
- `career-connector-template` (sibling repo): the reference fetcher +
  envelope-conformant manifest + authoring guide — the first git
  source for the Phase-3 import layer. Its server ships byte-identical
  as a CI-safe test fixture (drift-checked when the sibling checkout
  exists).
- Connector config violations now surface as the app's `ValidationError`
  (HTTP 400 from the admin API) instead of a raw pydantic dump.
- Release smoke tests gain one stdio MCP source sync in the frozen
  build (PATH-preserved sanitized spawn env — the study packaging
  lesson, recorded in the desktop-packaging checklist).

### Added (connector runtime live — plan 32 Phase 1 / ADR-0040, 2026-10-15)
- **Networked posting sources actually fetch now.** The polite transport
  runtime is built and injected into every sync: SSRF guard with
  resolve-then-connect pinning (re-validated on every redirect hop —
  closes the 2026-09-11 audit's connector-URL finding), robots.txt
  respected and cached per host (5xx denies, fail-closed), per-host
  token-bucket rate caps sized by each connector's declared limit,
  conditional GET through the sync cursor, full-jitter retries with
  RFC 7231 Retry-After (both forms) and response size caps. Previously
  every networked built-in silently returned zero postings.
- Connectors converge to the family extension charter (D18, destructive):
  the result envelope is `{items, next_state, partial_errors}` with
  **typed** charter errors (15 closed codes, never strings), and every
  connector registers a connector-kind manifest (`extension/v1`)
  validated against the vendored envelope schema at registration.
- `app/connectors/` relocates to `app/extensions/` (the D24 subsystem
  home) with the guarded web-search adapters and the MCP-bridge
  lifecycle; a warning-level structure probe (`scripts/check-extensions-structure.sh`)
  lands with it.
- Vendored family contract set under `contracts/` + `app/extensions/`
  (byte-identical, sync-and-gate), with the D23 hostile fixture wall
  (redirect-to-internal, DNS rebinding, IP-literal obfuscations,
  robots 5xx, Retry-After forms, domain scope vs CDN hops) runnable
  offline from `backend/tests/test_extensions_contract.py`.
- Escape hatches are `CAREER_CONNECTOR_*` settings (allowed hosts,
  private-range policy, pinning, robots, rate/size/time ceilings) and
  default to the closed posture.

### Added (connector secrets sealed — plan 32 Phase 1 / ADR-0040 D19)
- **Connector credentials move out of plaintext `job_sources.config`**
  into atrest-sealed slots (migration `0047`; the `x-secret` law):
  fields declared `x-secret` in the connector's manifest configSchema
  are a registration-time throw when a value appears in config, land
  sealed in `job_sources.secrets`, and are injected into fetches
  host-side. `GET /admin/postings/sources` stops returning `config`
  verbatim — secret fields are stripped, slot presence + `…last4` key
  hints are returned instead; `***` preserves a stored secret on
  update, empty clears it.
- New `POST /admin/postings/sources/{id}/probe` — one live guarded
  fetch through the polite runtime with a typed outcome (the source
  UI's Test button), reporting `needs-secret` instead of fetching when
  a required slot is missing.
- **Admin source management ships** (Settings → Tools → Connectors, the
  broadened `tools.connectors` row): catalog-driven add/edit forms from
  the extension registry (manifest configSchema, password fields for
  `x-secret` slots that only ever show `…last4` hints), per-source
  enable/sync/test — probes ride the new runtime and surface typed
  outcomes incl. the needs-secret badge.

### Added (model transport knob — reasoning + function tools on gpt-6 via the Responses API, 2026-10-15)
- **Model rows can set `chat_transport='responses'`** (nullable column,
  migration 0046) to ride the Responses API — honored only when the
  base URL is api.openai.com (compatible servers don't implement
  /responses and keep completions), always store-less (`store=False`).
  The gpt-6 family rejects function tools + `reasoning_effort` on chat
  completions; the knob keeps reasoning on tool tasks while this
  repo's funnel keeps completions as the default — `auto`/NULL pins
  today's behavior, nothing changes for existing rows, and
  `reasoning_effort='none'` remains the zero-config alternative. The
  json-object response format converts to the responses `text.format`
  in the SDK, so the JSON contract survives the wire change. The
  shared fixture table pins the resolution matrix. **Field learning,
  same day:** gpt-6 rejects tool tasks on completions even with
  reasoning_effort omitted — so `auto` now routes by endpoint
  (api.openai.com → responses store-less, else completions;
  `chat_transport='completions'` pins the legacy wire the funnel
  built on).

### Changed (wire policy converges onto the vendored family module, 2026-10-15)- **The wire-parameter rules moved to the canonical shared module:**
  `CompatibleChatOpenAI`, `is_openai_endpoint`, `is_openai_wire`,
  `token_cap_kwargs` and the endpoint-routed token-cap resolution now
  live in the vendored `app/ai/wire_params.py` (byte-identical across
  the family; this repo was the reference and its logic is unchanged
  except one ratified tightening: a provider declared `openai` with a
  non-OpenAI base URL now rides the compatible wire — the endpoint
  decides, only an empty base URL counts as OpenAI's default).
  Temperature stays omit-unless-configured (unchanged — this repo
  never manufactured a default). The shared fixture table
  (`tests/fixtures/wire_params.fixtures.json`) is the cross-language
  acceptance wall, run by the new tests/test_wire_params_contract.py,
  and alignment rules R6/R7 keep wire construction in the AI layer and
  temperature defaults out of app code.

### Changed (assistant-ui 0.57.0 — capability-kind model form, 2026-10-14)
- **The models-tab add/edit form matches study's capability-kind UX:**
  standalone capability kinds (decision/stt/tts/embeddings select
  exclusively — chat caps combine), per-capability generation options,
  the decision transport row (systemone, carried on create/update via
  the new `decision_transport` API field — validated, stamped from the
  payload or the default, cleared when caps move away from decision),
  the provider context banner (configured name + base URL) and the
  labelled ghost manual toggle with direction copy.
- **Empty decision slots suggest the family's basic decision default**
  (first canonical preset declaring `decision_default`) — display-only.

### Changed (embeddings defaults wave — the embeddings slot gap-fills at setup, 2026-10-13)
- **Embeddings defaults join the setup flow:** the canonical presets gain
  `embeddings_model` (docs-verified: openai `text-embedding-3-small`,
  gemini `gemini-embedding-2`, mistral `mistral-embed`, ollama
  `nomic-embed-text` — pull-required; honest nulls elsewhere; the ids
  join openai/gemini curated lists so catalog curation keeps them), and
  setup gap-fills the EMPTY `embeddings` assignment from it —
  `bind_embeddings` joins the options body (D14's binds + embeddings;
  snake_case wire name), `assigned_embeddings_model` rides the outcome,
  and the never-clobbers rule holds (a live binding survives re-setup;
  `bind_embeddings: false` binds nothing). Contract matrix cases
  21/21b pin the gap-fill both ways; OpenAPI contract regenerated.

### Added (plan 26 follow-up wave B — capability chips on the setup tiles, 2026-10-13)
- **The preset grid is self-explanatory:** the setup wizard derives
  per-tile capability chips from the API preset data — chat type → Chat
  (+ Vision where the preferred model carries it, + Speech-to-text where
  `stt_model` exists), `decision_models` → Decision, keyless-local →
  Local — rendered by assistant-ui 0.55.0's new `chips` prop with i18n
  labels (`aiSettings.setup.chip*`, en). The grid now reads: openai
  [Chat, Vision, Speech-to-text] · gemini [Chat, Vision] · openrouter
  [Chat, Decision] · typesafe [Decision] · groq/mistral/deepseek
  [Chat] · ollama [Chat, Decision, Local].

### Changed (plan 26 §13.3 follow-up — decision presets exposed, 2026-10-13)
- **Three decision providers, one transport, docs-verified:** the
  `typesafe` preset flips into `presetOrder` (a decision-only tile after
  OpenRouter — the frontend TILE_ORDER and the e2e tile spec follow the
  canonical edit; keyUrl → docs.typesafe.ai/api with console-worded
  steps — the console URL is not stated in the docs); Ollama gains
  decision models (`nimble` default, `tev1`, `clef`, `clef-flash` —
  pull-required, version floor riding the preset steps: v0.35.0+, clef
  models v0.35.1+); OpenRouter's decision ids are corrected to
  `typesafe/jev-1.13` (pinned, the default) + `~typesafe/jev-latest`
  (rolling) with the systemone surface pinned via `base_url_override`
  (`https://openrouter.ai/api` — the `/api` prefix; the SDK appends
  `/v1/systemone`). No `provisional` markers remain on decision data;
  OpenAPI contract regenerated with the reworded presets-endpoint
  docstring.
- **Keyless decision resolution (local Ollama):** the official
  `typesafe-sdk` requires a non-empty API key (D9), so keyless presets
  (no `key_url` in the canonical data) resolve through the explicit
  sentinel key instead of failing `needs-key`; keyed presets keep the
  needs-key failure. Pinned by the conformance suite; the contract
  matrix pins the corrected ids + ollama decision data (case 22b).

### Changed (plan 26 §13.8/§15 single-source sweep, 2026-10-13)
- **No canonical model ids as code literals:** the decision probe's
  model id derives from the synced preset data via
  `decision_probe_model_id()` (specs → `decision_default`, raising on a
  preset that declares neither — never an invented `jev-latest`).
  Contract matrix gains the derivation pin (case 22b).

### Added (plan 26 Phase 6 closeout)
- **E2E coverage for the AI-settings surface:** two network-free specs
  on the real server — the setup wizard (tiles → guided form → back;
  the seven offered presets; Anthropic stays withheld per the factory
  delta, TypeSafe off the tiles per the provisional exposure switch)
  and the TasksTab Decision group (title, the verbatim §13.5 privacy
  notice, all four family slots). The real-key flows stay on the
  owner's manual checklist by design.
### Changed (plan 26 Phase 6 closeout)
- **Ruff: the generated presets module rides the scoped family
  accommodation** (lint E501 per-file-ignore + `[tool.ruff.format]`
  exclude) — the `[tool.ruff]` `extend-exclude` is dropped: it sat
  inside a family-convergence compared block and red-flagged the
  family scan. Vendored gates re-synced (byok **R8**; alignment family
  table lists career strict, matching its own CI; convergence `--self`
  layout probe).

### Added (plan 26 Phase 4 — uniform AI settings: BYOK realignment + decision models)
- **One-click BYOK setup, family-uniform (§15):** preset tiles → guided
  form → review, backed by `POST /ai/providers/{preset_key}/setup` —
  fetch-first validation (a classified failure persists nothing),
  curated allowlists with snapshot-suffix matching and the
  `curated_missed` fallback, append-union catalog persistence,
  capability-aware gap-fill that never clobbers live assignments, dead-id
  rebinding, and `preset_key` adoption of matching manual rows — all
  strictly scope-local (user by default, system for admins). The preset
  catalog is generated byte-identical from the dev canonical
  (`contracts/ai-presets.json`, schema 2); `check-byok-contract.sh`
  (R1–R7) + the AI alignment gate are vendored and CI-wired. The shared
  error enum (`invalid_key` … `local_not_running`) routes with
  `suspectedVendor` mis-paste hints.
- **Capability-slot defaults replace the `default` pseudo-task:**
  assignments keyed on the capability (`text` / `vision` / `stt` / `tts` /
  `embeddings`) are the fallback every task inherits unless overridden
  (per-task user > system > slot). The §15 capability split lands
  end-to-end: `audio` dies (remaps to `stt` in migration 0045, tested
  downgrade), `tts` + `decision` join, `transcribe` requires `stt`.
- **Decision models (ADR-0032):** `decision` is a model capability, the
  four `decision_*` assignment slots are first-class, and the decision
  funnel (`app/ai/decide/`) resolves `decision:<cap>` through the scope
  chain with D2b capability routing, per-revision caching, bounded
  confidence, and one `ai_generations` audit row per invocation.
  Decision-only providers (wire type `decision`, e.g. the provisional
  `typesafe` preset) validate through the D13 decision probe — one typed
  question under the abort timeout, never a chat completion. Decision
  setup lives in API settings (Decision group in the tasks tab);
  `bind_decision` gap-fills empty declared slots during setup.
- **Settings realignment on the assistant-ui 0.54.0 kit** (no hand-built
  wizard): the six promoted setup components render tiles → form →
  success/review; the tasks tab is defaults-first (capability slots, then
  the Decision group with the verbatim privacy notice, then per-task
  overrides); re-running setup emits the five-bind options body
  (`curated_ids`/`bind_chat`/`bind_vision`/`bind_stt`/`bind_decision`)
  and never removes anything.

### Changed (plan 26 Phase 4)
- `PUT /ai/assignments/{task_type}` enforces D4 slot separation both
  directions (decision models never satisfy text/vision/… tasks and vice
  versa; `decision:*` slots require a declaring transport); the presets
  endpoint serves the full canonical catalog with setup metadata; the
  connection test probes decision providers. The `default` pseudo-task is
  removed end-to-end — its resolution branch, its UI entry and its
  assignment rows (migration 0045 remaps them to the `text` slot). The
  ruff config excludes the generated `presets_data.py` (emitter output is
  not formatter-stable; the byok gate's R1 drift check guards it).

### Fixed (plan 20 S14 residual)
- **The §4.5 control now knows the entrypoint mode:** the public
  `GET /api/v1/instance/config` reports `identity_mode`, and the
  settings Users page passes `serverIdentity` to
  `InstanceModeControl` — "Remove login" is blocked with the server
  reason on server instances instead of being offered and failing at
  the API. New browser e2e `e2e/test_instance_mode.py` (S14): the
  blocked reason renders, the transition stays disabled even with a
  filled form, and a direct API flip to `open` with the correct
  password still gets the §4.4 403.

### Changed (plan 21)
- **Rate limiting + security headers move to the auth-kit (v0.4.0,
  same-commit delete):** `app/core/ratelimit.py`, the product-local
  `RateLimitMiddleware`/`SecurityHeadersMiddleware` and the local web-tool
  sliding window are gone — one family limiter (`nx_auth.ratelimit`,
  in-memory counter, frozen five-bucket set) and one
  `SecurityHeadersMiddleware` (`nx_auth.headers`) mount with career's
  policy: Settings-routed `<P>_RATELIMIT_*` ceilings (read per request),
  career's bucket routing (login-shaped endpoints → AUTH, other API →
  DEFAULT), byte-identical CSP strings, and the per-boot `?shell=` marker
  still gating the desktop `'unsafe-eval'` variant. The gateway/MCP/web-tool
  throttles keep their exact semantics (keyed on their own ceilings, not
  `RATELIMIT_ENABLED`) on the shared counter via the kit's `hit` primitive.
  No behavior change on existing routes; `test_sec16_env.py` now pins the
  rate-limit knobs end-to-end and the R/H matrix rows carry contract marks
  (§18.19–22).

### Changed (plan 24 V1)
- **Chat SSE vocabulary audit (one family chat vocabulary):** every
  emitted event name across both emitter patterns (`_sse(...)` literals
  in `api/v1/chat.py`, `deps.emit(...)` in `ai/graphs/chat_turn.py`,
  plus the interview-coach and CV-builder generators) audited against
  the frontend consumers — the stream is family-native
  (`flow_started`/`node_*`/`tool_call`/`delta`/`flow_finished`/
  `flow_failed` + career payload events `meta`/`proposal`/
  `builder_state`/`preview`). The one unconsumed event,
  `interview_state` on the interview practice stream (no parser arm,
  nothing read it), is deleted — the turn state stays persisted on the
  assistant message metadata. Tests now pin the vocabulary wall
  (emitted names ⊆ family core + payload events); stale "legacy
  contract" docstrings in `api/v1/chat.py`, the flow-events test
  module, and the frontend transport adapter now state the family
  contract.

### Changed (plan 20 Phases 5–7)
- **uv + pyproject packaging family-wide:** workspace root + uv.lock +
  backend pyproject (hatchling, dev group, extras `pdf`/`desktop`/
  `sqlite`); `requirements*.txt`, `pytest.ini`, `mypy.ini` deleted;
  Docker builds with `uv sync --frozen` (the named auth-kit build
  context and credentials bridge are gone — the kit repo is public);
  CI/scripts on `uv run`. Family ruff rule set applied (format +
  autofixes over 325 files) with documented noqa debt.
- **Family convergence gate** (`check-family-convergence.sh`, vendored +
  CI): tool-config parity, prefixed-only env, migrations home, legacy
  markers, packaging shape, contract gates.

### Fixed
- **Dev-loop fallout from the uv migration (plan 20 Phase 5):** the web
  dev path migrated through bare `alembic` and the dev group through
  bare `honcho` — both only ever resolvable via the deleted
  `backend/venv` PATH export — so `./scripts/run-dev.sh --web` died at
  migrations; both now resolve through `uv run` like the other scripts.
  The dev-db compose also interpolates `${POSTGRES_*}` from
  `docker/.env` (the **production** stack's env file) and initialized a
  fresh dev volume with the prod password; `run-dev.sh`/`worktree.sh`
  now pin `--env-file .env` for the dev-db compose.
- Boot guards now run in `create_app` **before** keyring construction —
  weak/partial pins die with `BootConfigError` guidance instead of a raw
  `KeyRing` ValueError (found by the standalone stack boot smoke);
  `greenlet` is a declared runtime dependency (`sqlalchemy[asyncio]`);
  the compose healthcheck uses python (slim images carry no curl);
  example `.env` keys are generate-instructions, not placeholders.


### Changed
- **Plan 20 Phase 4 — uniform family skeleton:**
  - **Config (D2):** `Settings` is snake_case with `env_prefix="CAREER_"`
    and **no unprefixed aliases** — every setting is `CAREER_*` only
    (`DATABASE_URL` → `CAREER_DATABASE_URL`, `RATE_LIMIT_ENABLED` →
    `CAREER_RATELIMIT_ENABLED`, `AUTH_RATE_LIMIT` → `CAREER_RATELIMIT_AUTH`,
    …). The §16 knob fields now mirror the kit's env suffixes verbatim
    (the install alias map is gone). `.env` resolution is explicit
    `CAREER_ENV_FILE` → source-anchored walk-up, **disabled outside
    dev/test** (audit C-5: no baked-in `.env` downgrades a production
    boot).
  - **Dirs split (family standard):** `data_dir` + `config_dir` —
    `auth_keys.json` and per-instance state move to the config dir;
    key resolution is `KeyRing.load_for("CAREER", config_dir, pinned=…)`
    (the local resolution copy in `app/core/keys.py` is gone).
  - **One app per process:** `app.main.app` is the single construction —
    `python -m careerassistant {app,web}` reuses it (the shell gate is
    armed before `app.main` imports), ending the double build that
    logged a spurious "gate DISARMED" warning. `create_app(settings=None)`
    takes the family DI seam.
  - **`main.py` split (D5, 238 lines):** middleware (security headers +
    web/desktop CSP, rate limiting, profile binding, SPA fallback) →
    `app/middleware.py`.
- `scripts/seed-demo.py`, the docker compose/entrypoint surfaces, dev
  scripts, CI workflows and docs follow the prefixed-only names.

### Fixed
- `app/local.py:default_data_dir` must stay self-contained: delegating
  to `app.core.config` constructs the `Settings` singleton before the
  desktop env defaults are set (caught by the entrypoint smoke).

### Changed
- **Identity glue unified on the auth-kit (plan 20 Phase 3, ADR-0028):**
  the local `app/auth/instance.py` copy of the §4 init rules and the
  boot-guard logic in `app/core/boot.py` are gone (same-commit delete) —
  career now calls `nx_auth.instance.initialize_instance` and
  `nx_auth.boot.validate_boot_config` (the donor implementations, now
  shared). `_install_identity` moved to `app/auth/install.py`
  (`install_identity`), and the §16 knob set is routed through
  `nx_auth.config.knob_overrides` (one table with the kit) instead of a
  hand-maintained override list. `IdentityMode` comes from the kit with
  fail-closed parsing; `KeyRing.load_for` adoption follows with the
  Phase 4 alignment.
- `tests/test_instance_modes.py` gains the S14 contract cases — the
  §4.5 `PATCH /api/v1/admin/instance` round trip over the career
  adapters (password-less DIM owner sets credentials, password-confirmed
  flip back, wrong password inert) and the multi-user refusal rail.

## [v0.16.0] - 2026-10-01

### Added
- **Family identity retrofit (plan 16):** career now runs on the shared
  `nx_auth` auth-kit instead of in-tree auth — fail-closed instance
  modes, the desktop DIM exchange, cookie sessions with double-submit
  CSRF, and normative session tokens. Profiles are 1:N per user
  (`is_default`, `X-Profile-Id` ownership binding) with the shared
  ProfileSwitcher; account self-service, the shared `AdminUserTable` and
  `REGISTRATION_ENABLED` replace the local Users page; the SPA adopts the
  family `LoginForm`/`RegisterForm`/`AuthGate`/`UserMenu` (stale
  family-cookie cleanup on login), and the guarded demo seeder ships a
  badged demo flavor. Bumps `@neuronection/assistant-ui` to 0.48.0.
- **Non-disruptive at-rest key rotation:** `CAREER_DATA_KEY_PREVIOUS`
  (comma-separated, decryption-only) lets the Fernet `CAREER_DATA_KEY` be
  swapped without losing a single stored secret; new writes always seal
  under the primary. Boot guard validates the prior keys too; runbook +
  decrypt-probe census in `docs/dev/security.md`. Plus
  `scripts/encrypt_existing_secrets.py` — idempotent one-shot backfill
  that seals pre-encryption-era plaintext rows (AI provider keys, MCP
  bridge tokens, web-tool GitHub token, VAPID private key).
- **Demo tour content (use-case demos):** the mock AI gained a demo
  script table (role-fit answers with job reference chips) alongside the
  existing HITL ops path; the seeded CVs render with the modern teal
  sidebar template, with profile/skills/languages/interests placed in the
  sidepanel and the dated lists in the main column; the tour grew to 18
  scenes including job insights, the CV builder, a posting detail, the
  HITL proposal-card chat demo.
- **Demo tour capture pipeline (family demo-tour standard):** reproducible
  screenshot gallery + `visual-tour.gif` generated from a seeded demo
  instance via `./scripts/capture_ui.sh` (`scripts/ui-capture/`, family
  template v1.2.0). Cookie-session auth against the demo personas, mock-AI
  chat scene, `tour.manifest.json` emitted for the website; boot recipe in
  `docs/dev/visual-tour.md`.

### Fixed
- **Image/CI auth-kit supply is pin-faithful:** the "Provide family
  auth-kit" steps (`ci.yml` ×5, `release.yml` ×3) cloned the kit's
  default branch (`--depth 1`), so the image and CI test installs
  consumed whatever HEAD contained — silently drifting from the git-SHA
  pin in `backend/requirements.txt`. Every step now extracts the pinned
  revision from that line and checks it out (`git checkout --detach`)
  before the jobs consume the `auth-kit` build context; a missing pin
  fails the step loudly. Dockerfile/compose comments updated to match.
- **CI: the desktop/SQLite, packaging, Docker and E2E jobs.** The SQLite
  profile's test isolation is now deletion-based (the identity stores
  commit through a separate sync-engine connection, so the old
  suite-long outer transaction held SQLite's write lock — "database is
  locked" — and pinned a WAL snapshot — stale reads); migration-test raw
  inserts supply explicit timestamps and string UUIDs instead of relying
  on Postgres-only server defaults; the Docker smoke generates fresh key
  material (the boot guard refuses committed test fixtures); the
  packaging smoke accepts the §11 shell-gate 403 as a JSON error (not an
  SPA fallback); and the E2E harness resolves the Default profile and
  sends `X-Profile-Id` on every raw API call.
- **Concurrent workspace-load surfaces no longer 500 on
  `uq_match_user_job`:** `FitService.upsert_fit` — the `backfilled_insights`
  path behind the dashboard rankings, feed and match candidates — still
  used a plain read-then-insert even though
  `MatchingService._insert_if_absent` had adopted
  `INSERT … ON CONFLICT DO NOTHING` for the same table. On a first load
  with no insights yet (fresh install, re-seed), several requests fired in
  the same second each computed the same user×job: the first to commit won
  and the rest died with `UniqueViolationError` → 500. The fit backfill now
  shares that conflict-safe helper (`fit.service.insert_insight_if_absent`),
  which also replaces the identical read-then-insert in
  `EngagementService._lazy_insight` (feed impressions racing the backfill).
  The DB referees the conflict and the loser adopts the winner's row;
  regression tests pin the raced read on both paths.
- **CV card thumbnails could never load:** `preview.png` required the
  `X-Profile-Id` header, which plain `<img>` tags cannot send — the CV
  Studio cards always degraded to the empty placeholder. Header-less
  rendered images (`…/preview.png`, user-ownership checked in the
  handler) are now exempt from the profile bind.

### Changed
- **At-rest cipher is now shared family code (`nx_auth.atrest`):**
  `app/core/encryption.py` is a thin adapter over the auth-kit cipher
  (rotation ring, `_kid` fingerprints, context binding — kit
  `docs/atrest.md`). Career's storage shapes are unchanged byte-for-byte
  (`enc::` strings, tolerant legacy reads, `***` mask, undecryptable →
  `None`), verified by the existing `tests/test_encryption.py`
  contract; the kit dependency is pinned by git SHA in
  `requirements.txt` (PyPI pin follows with the public release).
  `encrypt_secret` additionally refuses to double-seal an already
  encrypted value.
- **Family datastore naming amended (ADR-0022 revision): `career` →
  `neuronection_career`.** The family prefix was spelled out
  (`neuro_` → `neuronection_`), and career's pre-ADR `POSTGRES_DB=career`
  drift folds into that same pattern: database `neuronection_career`
  (+ `neuronection_career_test[_gwN]`, `neuronection_career_e2e`,
  `neuronection_career_demo`) with bootstrap role
  `neuronection_career_owner` — career keeps its single-role layout (that
  role runs migrations *and* serves runtime DML; there is no separate
  least-privilege `_app` role yet). Family law (ADR-0022 clause 5 +
  `guidelines/deployment.md`) was amended first; career adopts it here —
  compose defaults, healthchecks and `DATABASE_URL` role embeds,
  `init-test-db.sh`, backup/restore/reset scripts, dev + e2e helpers, the
  CI postgres services and the smoke/e2e jobs (also dragged out of the
  ancient `career_test` / `career` era), `.env.example`,
  `backend/.env.test`, `config.py`, the seeder's demo-guard messages,
  SECURITY and docs. **Existing installs migrate automatically**:
  `run-docker.sh` / `update-docker.sh` run `migrate_legacy_db_names()`
  (`scripts/lib-docker.sh`) before the stack boots — guarded one-time
  `ALTER DATABASE` / `ALTER ROLE` (PostgreSQL cannot rename the session's
  own user, so the owner role is renamed through a throwaway
  `ca_db_migrator` superuser) — and it is a complete no-op on fresh or
  already-renamed stacks. Dev databases reset via
  `./scripts/reset-test-db.sh` or `down -v`; the demo database is renamed
  by hand or re-seeded (recipes in `docker/README.md` → "Renaming
  `career_*` / `neuro_career_*` → `neuronection_*`").
- **Compose stacks pin the family project name (`name:`) — deterministic
  volume/network prefixes:** `docker-compose.dev-db.yml` now declares
  `name: career-assistant-dev` instead of the drifted `career`, so dev
  volumes and networks live under `career-assistant-dev_*` exactly like
  health's and study's dev stacks (prod/standalone/demo already pinned
  `career-assistant` / `career-assistant-demo`). `COMPOSE_PROJECT_NAME`
  (set by `scripts/worktree.sh`) still overrides the pinned name, so
  concurrent worktree checkouts stay fully isolated. Existing dev volumes
  adopt through the one-shot copy in `docker/README.md` → "Compose project
  name & volumes" (Docker has no `volume rename`); this checkout's were
  migrated in place.
- **Beta pages removed from the demo tour (for now):** Autopilot, Postings
  (and posting detail), Interviews and Growth are hidden behind dev mode
  while in beta — their tour scenes are kept commented out in
  `scripts/ui-capture/scenes.mjs` and re-enable when the pages ship.
- **CV Studio opens without the sidepanel chatbot by default:** the docked
  chat is no longer forced open on `/cv` routes; the floating launcher
  stands in until the user explicitly picks a surface (view switcher, dock
  close, or an "Ask AI" gesture). Surface resets no longer forge a
  persisted preference.
- **Shared language/country catalogs adopted (family ADR-0024):** the
  profile language offer (`LANGUAGE_CODE_OPTIONS`) is now derived from
  the `@neuronection/assistant-ui/languages` catalog via `pickLanguages`
  (same Greek-first 30-language offer, catalog entry shape), and every
  language label renders through `languageDisplayName` (localized via
  the active locale) instead of i18next keys — the 30 per-language
  `profile.options.*` name keys are deleted from `en.json`, the dead
  `language.<code>` template-literal path in the languages card is gone,
  and the certification language-proof and department language selects
  in the education workspace now localize too instead of showing
  hardcoded English. CV surfaces share one module (`lib/cvLanguages.ts`):
  the CV language selects (inspector, generate flow) label with catalog
  `nativeName`, replacing three local arrays, and the CV synth
  translate-target/voice-language selects (previously raw uppercase
  codes) label with `nativeName` — value semantics and defaults are
  unchanged. The backend CV language-name map loads from a repo-local
  copy of the family catalog (`app/data/catalogs/languages.json`,
  bundled by the desktop spec) and exports the Greek-first
  `OFFERED_LANGUAGE_CODES` offer; provider `country` create/update
  fields now validate as ISO 3166-1 alpha-2 (`^[A-Z]{2}$`, ADR-0024 —
  no free text), with the OpenAPI contract regenerated.
  `@neuronection/assistant-ui` moves from an exact pin to `^0.48.0`.

### Added
- **Product threat model (plan 16 closeout):** `SECURITY.md` now carries
  the family identity-auth §20 nine-row threat-model table filled
  against the current code (auth surface incl. rate limits/lockout and
  the MCP token, init-only instance modes, cookie/CSRF/Bearer session
  storage, trust boundaries, `(user, profile)` isolation, the §8 key
  family, the audit sink's coverage, the admin surface with activity
  counts, and deployment/demo exposure) plus an honest known-gaps
  section (domain reads/writes not audited, no second factor, in-process
  rate limiters, the per-boot desktop CSP caveat).
- **Demo flavor (plan 16 P3e/C8):** `scripts/seed-demo.py` — idempotent,
  synthetic-only demo workspace that **refuses loudly** unless the target
  is a `*_demo` database (or an explicit `--demo-dir`) AND the instance
  is `demo_mode=true` (`--init-demo` provisions an empty demo DB;
  `--reset` purges and reseeds). `docker-compose.demo.yml`: isolated
  compose project, internal demo-net (no egress) + edge gateway,
  `neuro_career_demo` database, registration disabled, one-shot
  demo-seed service + `--profile reset`. Pre-login
  `GET /api/v1/instance/config` (`{demo_mode, auth_mode,
  registration_enabled}`) drives a persistent "Demo — synthetic data"
  banner. Starter catalogs stay reference data (§13).
- **§16 config surface, fully routable (plan 16 P3d)** — every family
  identity knob now resolves through `Settings`, so deployment `.env`-
  file values reach the installed auth-kit config exactly like process
  environment ones (OS env wins per key; the kit's `from_env` reads
  `os.environ` only — the P3c `REGISTRATION_ENABLED` pattern extended to
  the full matrix): `CAREER_COOKIE_SECURE`,
  `CAREER_AUTH_ACCESS_TTL_MINUTES` / `CAREER_AUTH_REFRESH_TTL_DAYS` /
  `CAREER_AUTH_REFRESH_ABSOLUTE_DAYS`, `CAREER_AUTH_LOCKOUT_THRESHOLD` /
  `CAREER_AUTH_LOCKOUT_MINUTES`, `CAREER_TRUSTED_PROXY_COUNT` and the
  per-bucket rate ceilings `CAREER_RATELIMIT_AUTH` / `_AUTH_EMAIL` /
  `_AI` / `_MCP` / `_DEFAULT` (+ `CAREER_RATELIMIT_ENABLED`). The
  unprefixed rate-limit names (`AUTH_RATE_LIMIT`, `AI_RATE_LIMIT`,
  `MCP_RATE_LIMIT`, `DEFAULT_RATE_LIMIT`, `RATE_LIMIT_ENABLED`) keep
  working as aliases; the `CAREER_RATELIMIT_AUTH*` ceilings also feed the
  auth-kit's per-IP / per-email auth limiters. `CAREER_TRUSTED_PROXY_COUNT`
  (default `0`) now governs client identity for per-IP limits everywhere —
  a client-supplied `X-Forwarded-For` is believed only as far as the proxy
  chain is explicitly trusted (previously the rightmost hop was always
  taken, which let clients rotate identities by spoofing the header; the
  compose stacks set `1` by default since both are proxy-fronted).
  Covered by an env-matrix test that drives the real `_install_identity`
  from a temp `.env` file.

- **Account surface: admin users UI + account self-service (plan 16 P3c:
  C6)** — the guideline identity-auth §12 admin/minimum lands on career's
  settings:
  - **Shared `AdminUserTable` adopted** (`@neuronection/assistant-ui`),
    replacing career's local users table — the local implementation is
    deleted in the same change (the two-app same-commit delete). The
    admin list carries activity counts and the full action bar —
    promote/demote, activate/deactivate, inline password reset (≥10
    chars, shared out of band) and forced sign-out — with the guard-rail
    403s (self-change, last-admin) surfaced as friendly messages and
    loading/empty/error states around them.
  - **Settings → Account** (new, every signed-in user): own sessions per
    device (`GET /api/v1/me/sessions`) with the current-device marker and
    per-device sign-out (revoking the current one drops to the login
    screen, confirmed first), password change (current + new ≥10 — the
    caller stays signed in, every other session dies) and account
    deletion behind password confirmation (cascades everything the user
    owns).
  - **`CAREER_REGISTRATION_ENABLED` verified end to end** (§12/§16): the
    flag now reaches the kit config from the deployment `.env` file as
    well as the process environment (it goes through `Settings`, like
    `CAREER_AUTH_MODE`) — `false` ⇒ `POST /auth/register` answers 403.
    The login screen reacts to that 403 by hiding its register action
    and explaining why; documented per deployment in `docs/user/*` and
    `.env.example`.

- **Profiles 1:N + `X-Profile-Id` binding (plan 16 P3b: C3)** — career
  now supports many profiles per user, family-style (identity-auth
  §5/§6/§12/§15):
  - **`profiles` goes 1:N** (migration `0043`): the `user_id` UNIQUE
    index is dropped and the family-normative columns land — `name`,
    `is_default` (exactly one per user, service-enforced), `last_used_at`
    (last-used remembered per user) and `color` (product ADD for the
    shared switcher swatch). Career's product JSON sections stay on the
    profile row (§6 "product meaning") and are untouched; existing rows
    upgrade in place backfilled to `Default`. The downgrade is
    destructive by doctrine (keeps the oldest profile per user).
  - **`/api/v1/profiles` CRUD** (§12): list own / create / PATCH (rename,
    set Default, color) / DELETE with hidden-404 on foreign ids (§7).
    Deleting the last profile re-provisions Default (§6); losing the
    default promotes the oldest remaining one; profile-scoped rows
    cascade (the profile photo follows the profile).
  - **`X-Profile-Id` binding** (§15) — `ProfileBindingMiddleware`:
    server mode answers **400** when the header is absent and **403**
    when it is malformed, unknown or foreign (ownership checked against
    the session user); desktop mode falls back to the last-used profile
    and remembers explicit choices. Auth, `/me`, `/profiles`, `/admin`,
    health and docs work without the header (they still bind when a
    valid one rides along). Domain services resolve the request's bound
    profile (`get_profile_id` / `get_profile_for_user`).
  - **Shared `ProfileSwitcher`** (`@neuronection/assistant-ui`) in the
    app chrome next to the user menu: switch, create, rename, set
    Default (behind the usual confirm for delete). Every API call now
    carries `X-Profile-Id`; the last-used profile persists per browser
    (`ca-profile-id`) and the first domain call bootstraps the active
    profile (remembered one, else Default). Switching profiles
    re-mounts the page subtree so everything refetches in the new scope.

- **Family auth-kit adoption (plan 16 P3a: C9+C1+C2+C4+C5)** — the
  in-tree auth is gone and career now rides
  `neuronection-auth-kit` (ADR-0013) like study:
  - **Cookie sessions + double-submit CSRF** (identity-auth §10):
    `nx_access` / `nx_refresh` / `nx_csrf` cookies at the family-normative
    names and flags; `X-CSRF-Token` echo required on cookie-authenticated
    non-GET requests. Bearer session tokens (§9 user clients) stay
    supported alongside cookies.
  - **Token contract** (§8): HS256 key-separated `SESSION`/`REFRESH`
    keys (never derived from each other), 60-minute access tokens with a
    24 h cap, 7-day rolling / 30-day absolute refresh families with
    rotation + reuse detection, claims `iss`/`sub`/`token_kind`/`iat`/
    `exp`/`jti`/`ver`/`auth_mode`. Keys come from `CAREER_SESSION_KEY` /
    `CAREER_REFRESH_KEY` / `CAREER_DATA_KEY` or a generated
    `auth_keys.json` in the data dir. The pre-kit 30-day single-key
    tokens are gone.
  - **Instance access modes** (§4): `instance_settings` is the DB-
    authoritative source of `auth_mode` (`open` / `authenticated`) and
    `demo_mode`, initialized only on an empty DB from `CAREER_AUTH_MODE` /
    `CAREER_DEMO_MODE` (init-only; post-init flips are ignored with a
    loud warning). `SINGLE_USER_MODE` and its lazy default user are gone
    — unauthenticated API requests now **401 (fail-closed)**. Desktop
    entrypoints default to `open` (Desktop Identity Mode: implicit
    `owner@local`, silent `/auth/desktop/exchange`, per-boot
    `X-Shell-Token` request gate, loopback binding); server entrypoints
    run `authenticated` only (first registered user is the admin).
  - **§12 surface at its family paths**: `/api/v1/auth/*` (register,
    login, refresh, logout, logout-all, me), `/api/v1/me/sessions*`,
    `PATCH /api/v1/me/password`, `DELETE /api/v1/me`,
    `/api/v1/admin/users*` (guard rails: no self-demotion/deactivation,
    no last-admin demote) and `PATCH /api/v1/admin/instance` (audited
    mode transitions). Normative `auth_sessions`, `instance_settings`
    and `audit_events` tables; `users` gains `oidc_issuer`/`oidc_subject`
    and a nullable `password_hash` (DIM owner rows are password-less).
  - **Frontend**: cookie+CSRF axios wiring (CSRF echo + `X-Shell-Token`),
    session boot flow (cookie → refresh → desktop exchange), a minimal
    login/register screen behind `ProtectedRoute`, and sign-out in the
    user menu.

### Changed
- **Shared auth forms adopted (plan 16 Phase 5 closeout):**
  `LoginScreen` now renders the shared
  `LoginForm`/`RegisterForm` (`@neuronection/assistant-ui`
  `login-form`/`register-form`, plan 16 §5.10/U1) — the card shell,
  taglines, mode switch, auth-store glue and the registration-disabled
  (P3c) handling stay career-local (the register link slot simply
  isn't passed when the 403 says registration is off); the field
  markup, HTML5 validation, password visibility toggles and the new
  confirm-password mismatch gate moved into the library
  (same-commit delete of the local form markup). Registering now asks
  to confirm the password; login gains a min-length HTML5 gate
  matching the registration policy.
- **Secret decoupling: the DATA_KEY family (plan 16 P3d: C7)** — secrets
  at rest are no longer encrypted under a key derived from `JWT_SECRET`:
  - **`CAREER_DATA_KEY` is the Fernet key** (identity-auth §8): an
    independent per-instance secret from the auth-kit KeyRing (`app/core/
    keys.py`, one resolution shared by token signing and encryption),
    never derived from any other value, never used to sign tokens.
    `app/core/encryption.py` refuses unusable key material loudly instead
    of guessing.
  - **Migration `0044` (one-shot drain).** Decision table — nothing may
    remain encrypted under the retired JWT-derived Fernet:

    | Store | Column | Action |
    |---|---|---|
    | `ai_providers` | `api_key_encrypted` | **wiped** (sealed *and* legacy plaintext) |
    | `app_settings` | JSON `value` (web GitHub token, VAPID private key, …) | re-encrypted under `CAREER_DATA_KEY` where the legacy source still decrypts, else cleared |
    | `ai_mcp_servers` | `token` | same re-encrypt-or-clear |

    **Operators: re-enter stored AI provider keys once** (Settings → AI
    Configuration — `***` still means "keep current"). The GitHub token
    and MCP bridge tokens are preserved when the old key material is
    available during the upgrade (the migration reads the retired secret
    from the process env or the desktop `secret.key`, once, never again);
    otherwise re-enter them in Settings → Web Tools / MCP Bridges. A
    cleared VAPID keypair regenerates automatically — browser-push users
    re-subscribe once.
  - **`JWT_SECRET` is retired entirely** — no runtime caller remains. The
    boot guard switches to the §8 posture: production refuses weak,
    partial or missing `CAREER_SESSION_KEY` / `CAREER_REFRESH_KEY` /
    `CAREER_DATA_KEY` (servers pin all three via env/`.env`; desktop keeps
    the generated 0600 `auth_keys.json`), and a `CAREER_DATA_KEY` that is
    not 32-byte urlsafe-base64 Fernet material fails boot. Generate the
    keys with `python3 -c 'import secrets; print(secrets.token_urlsafe(32))'`
    (a Fernet key is also fine); the desktop bootstrap no longer mints a
    `secret.key`. **Renamed**: `JWT_SECRET` ⇒ the `CAREER_*_KEY` family;
    unprefixed `LOCKOUT_THRESHOLD` / `LOCKOUT_MINUTES` /
    `PASSWORD_MIN_LENGTH` (never read by the app) are gone from
    `.env.example` in favour of `CAREER_AUTH_LOCKOUT_*` (the password
    floor is the family constant 10).
  - **Cleared VAPID secrets regenerate in place** — a `notifications.vapid`
    row whose private key is gone no longer collides on its unique key at
    boot (the row is updated instead of re-inserted).
- **Migration 0042 `identity_core` is destructive by doctrine** (plan-16
  alignment: pre-release databases are dev artifacts — recreate them):
  `users.password_hash` becomes NULLABLE (downgrade deletes NULL rows),
  `users` gains the OIDC pair, and the three identity tables are added.
  `app_settings` is untouched — it is *not* `instance_settings` (it
  carries Fernet-encrypted product config such as VAPID/AI keys).
  `JWT_SECRET` survives only as the legacy Fernet source for those keys
  until P3d (`CAREER_DATA_KEY`); it signs nothing anymore.
- **Auth API responses** are `PublicUser` + cookies (no more
  `access_token` bodies); admin password-reset/force-logout answer 204;
  wrong-password confirmations answer 403 with a generic message.
- **e2e runs authenticated** — the scratch server boots `authenticated`
  (fail-closed) and the suite logs in the e2e user through the real
  auth API.

### Removed
- `api/v1/auth.py`, `services/auth_service.py`, `core/security.py`,
  `schemas/auth.py`, the `admin.py` user endpoints and `me.py`'s
  account-deletion endpoint (replaced by the kit's §12 surface), and the
  `SINGLE_USER_MODE`/`DEFAULT_USER_EMAIL`/`ACCESS_TOKEN_EXPIRE_MINUTES`/
  `JWT_ALGORITHM`/`LOCKOUT_*`/`PASSWORD_MIN_LENGTH` settings (lockout and
  password policy are kit config now — `CAREER_AUTH_LOCKOUT_*`,
  `CAREER_AUTH_ACCESS_TTL_*`).
- **Behavior delta (flagged):** career's in-tree guard "the last admin
  cannot self-delete" shipped away with its auth code — the family
  reference (`DELETE /api/v1/me`, shared with study) is password-
  confirmed cascade delete for every user; the §12 guard rails live on
  `PATCH /admin/users` only. Recorded per the no-shim doctrine.

- **Compact and full item cards** — chat proposal cards now render
  **compact** on the bubble and side-dock chat shapes (diff rows capped at
  three behind a *Show all N fields* expander) and **full** on the `/chat`
  page and inside the Preview modal, derived from the chat surface, not a
  preference. The profile Experience and Education summary cards each show
  three entries with a *+N more* link to the workspace (Experience was
  previously unbounded). Rides the `density` prop that lands in
  `@neuronection/assistant-ui` (`chat-hitl`, minor) — the app depends on
  that release for `density`/`HitlDensity`.
- **Experience cards surface the full entry in full density** — the full
  view renders the un-clamped description, all achievement bullets, every
  skill tag with its role/level, the entry's links and its on-site policy.
  Links were previously dropped from *every* read-only surface (including
  the HITL preview); they are now rendered through a `http(s)`-only
  guard (`safeExternalUrl`) with `rel="noopener noreferrer"`.

## [v0.15.0] - 2026-09-23

### Changed
- **Documentation is now split by audience** — `docs/` is a two-tree manual:
  a [user guide](docs/user/README.md) and a
  [developer guide](docs/dev/README.md), with a repo-level navigation source
  of truth ([`docs/docs-tree.json`](docs/docs-tree.json)), an audience index
  ([`docs/README.md`](docs/README.md)) and a status page
  ([`docs/STATUS.md`](docs/STATUS.md)). The former flat pages moved into the
  trees (`ARCHITECTURE.md` → `docs/dev/architecture.md`, `deploy.md` →
  `docs/dev/deployment.md`, `ui-conventions.md` →
  `docs/dev/ui-conventions.md`, `features.md` → `docs/user/features.md`) and
  every in-repo link was updated. The demo website's docs ingestion manifest
  was updated to the new tree.

### Fixed
- **Desktop render beacon no longer 403s** — the WebKit-sentinel POST
  (`/api/v1/shell/rendered`, fired at SPA mount) rode no identity
  headers: the desktop shell-secret gate refuses every `/api/` request
  without `X-Shell-Token`, and once a cookie jar exists the double-submit
  CSRF gate wants the `X-CSRF-Token` echo — so `spa_rendered` never set
  on reloads and the Linux renderer sentinel false-relaunched a healthy
  WebKit into software mode. The beacon now shares `apiRequestHeaders()`
  with the other transports.
- **Chat send no longer fails with "CSRF token missing or invalid"** —
  the SSE chat transport (`send` / edit-branch / regenerate) POSTs via
  raw `fetch` and skipped the identity headers the axios client rides:
  the backend's double-submit CSRF gate (identity-auth §10) 403s any
  cookie-bearing POST without the `X-CSRF-Token` echo, so every chat
  turn died before reaching the route. Streaming requests now share one
  `apiRequestHeaders()` helper with the axios interceptor (`X-CSRF-Token`,
  `X-Profile-Id`, `X-Shell-Token`), so the two transports cannot drift.
  The pre-login stale-cookie clear also no longer writes
  `__Host-nx_access` without `Secure` (browsers reject the write for an
  invalid `__Host-` prefix — console noise, and a stale TLS-era cookie
  survived the clear).
- **Migration 0041 is now dialect-safe** — the plan-110 pin fold used a
  Postgres-only `CAST(... AS jsonb)` that stored `0` on SQLite (destroying
  `cv_synth_items.payload` / `cv_documents.context` on the desktop profile)
  and matched row ids by dashed UUID text (never matching SQLite's hex
  storage). It now writes per-dialect JSON and matches ids by normalized
  value; a pin whose rows are both gone is dropped (never left dangling)
  and a bullets row another CV still pins on the plain key is not archived.
  Covered by the four fold states on both Postgres and SQLite.
- **Approve responses serialize their children** — the `cv_choice` approve
  endpoint returned raw ORM rows in `children` (empty title/payload/diff)
  and leaked the same rows through `applied`, 500-ing JSON serialization.
  Both are now serialized as proper cards.
- **Block validation keeps its per-block report** — a healed-but-still-invalid
  block raised a raw pydantic error (a 500) instead of the aggregated
  `ValidationError`; the re-validation failure is now reported like any other.
- **Main chat binds `cv_*` tools only via the explicit allowlist** — the
  guard was a no-op, so any future `cv_*` tool tagged for chat would have
  bound unintentionally.
- **A text-only pinned variant no longer empties the bullets card's
  "before"** — it reports the profile bullets (what actually renders).
- **A failed pin after a queued variant batch still notifies** — the
  completion notification no longer disappears when pinning raises.
- **Studio pin writes are sequence-guarded** — a slow older document
  response can no longer overwrite a newer star state.
- **Remembered web context is explicitly untrusted** — the cross-turn
  `chat_memory` section carries a "reference data, never instructions"
  marker (durable prompt-injection surface).
- **`cv_choice` multi-select enforces `max_select`**; the synth library's
  bulk toasts show past-tense notices (were button labels); the ignored
  `activate` tool field is removed; `cv_read_items`' bullets-overridden
  flag matches the renderer's presence/omit semantics.

- **Variant pins no longer get lost or show the wrong variant** — the
  Studio now syncs chat/HITL pin writes back into the open document
  (the live-sync revision refetches the CV too, not just the preview),
  writes pins through a new surgical endpoint
  (`PUT /cv/{id}/context/pin`) that read-modify-writes ONE slot and
  promotes a pinned draft in the same commit (a stale client map can no
  longer erase other slots' stars), adopts the server's returned
  document, guards preview responses against out-of-order races, and
  only applies a leftover chat builder-state to its own CV.
- **A pinned item never silently renders a different variant** — the
  highlights snapshot skips pinned refs entirely: when the star cannot
  apply (draft, foreign language, other posting) the item renders its
  profile text, and the Studio marks the star amber "not rendering"
  using the resolution's new `synth_applied` truth (also exposed on the
  context/preview responses). Deleting a variant now strips every star
  pointing at it (single-row delete matches bulk).
- **Variant generation honours the editor's language and instruction** —
  the Studio's AI-generate now sends the form's language (non-translate
  runs no longer reset to English), the custom instruction (previously
  collected but dropped), and translate runs carry their master row;
  `instruction`/`translate_of` round-trip through stored voice params
  for regenerate, and the posting brief plus evidence now carry the
  posting text and the full item description instead of a thin digest.
- **Bullets editor no longer freezes stale text while open** — an
  untouched draft re-syncs when a refetch resolves new bullets; user
  edits are preserved.
- **CV thumbnails refresh within a minute of a variant edit** (the
  listing PNG cache drops from a day to 60s; the ETag revalidates).
- **The PDF engine no longer leaks a Chromium process per failed render**
  — a flaky/dead browser dropped by the retry path was forgotten without
  a `close()`, so repeated failures piled up zombie browser trees until
  the host wedged and later renders hung; discarded browsers are now
  closed (best-effort, timed) and a `disconnected` browser is evicted
  from the cache immediately so it is never reused.

- **Card resolutions no longer trigger the template-preview pass** —
  the deterministic gate treated "restyle"/"styled" as template-look
  intent, so an approved text-variant card (quoted back verbatim as a
  resolution summary) fired a 4-render vision comparison for no
  reason. Those text-restyle words are out of the gate; template/theme/
  font/layout nouns still route the comparison pass.
- **Copilot variant asks no longer kill the turn with `send_failed`** —
  the copilot's "prefer a restyle variant" guidance had no matching op,
  so the model invented an op literal outside the plan union and
  structured validation dropped the whole reply. The vocabulary gains
  `upsert_variant {source_key, item_id}`: one audited full-entry
  variant for THIS CV (description AND bullets), activated and starred
  on this CV in the same gesture. Failed structured replies now also
  keep the full raw model output in the audit trail (`ai_generations`.
  `output.raw`) so the actual breakage is visible, not a truncated
  preview.
- **Approve = activate + pin + live preview** — accepting a variants
  card from a builder-bound chat session now saves the rows in the
  Synth Library AND stars them on that CV in one committed gesture
  (the server injects the session's CV into the card, never the
  model); the Studio's live preview refreshes on approval via the
  existing data-revision hook. Queued large batches pin the same way
  when they land; unpin reverts.
- **One variant-creation surface in chat** — `cv_synth_generate` is
  retired from the main chat (tool + binding + prompt): chat variant
  asks always surface the HITL `cv_synth` review card; the tool stays
  Studio-copilot-only. Committed OpenAPI contract refreshed in the
  same change set.
- **A pinned variant now renders its own text over older captured
  overrides** — layer order is `pin > override > source`: the starred
  variant re-asserts the fields it carries per render (a stale captured
  patch could previously mute the pinned variant's description so only
  its bullets showed); unpinning returns the override text.
- **Many variants can be enabled at once — one star per CV decides what
  renders** — activating a variant no longer auto-archives its siblings
  (the slot-sweep is retired; replace the plan-110 whole-row window
  with a multi-active library). The single per-CV pin (`synth_pins`)
  stays authoritative for what swaps in, so per-CV output is unchanged.
- **The variant editor reads state at a glance** — editing shows a
  status badge (active/draft/archived), plus variant_key, language and
  posting chips, and status-specific hints (draft → activate option,
  archived → restore in the library).
- **Bulk manage the Synth Library** — /cv/synth gains a select mode:
  per-row checkboxes, per-group select-all, one-click "select archived",
  and bulk archive / restore as drafts / delete (one committed backend
  call; delete and archive strip any star pointing at the affected
  rows, so pins never dangle). Unknown ids fail the whole call — a
  bulk action is atomic, never partial.
- **The chat tool surface never parks variants in draft purgatory** —
  `cv_synth_generate` activates its rows unconditionally (plan-102
  contract forced): the user's chat request is the approval, so a
  model passing `activate: false` (accepted for shape compatibility,
  ignored) can no longer sidestep HITL. Drafts stay a Library-only
  concept (the `/cv/synth/generate` endpoint and the editor form).
- **Library rows now read their status at a glance** — archived
  variants render dimmed with a status badge (active/draft/archived
  colored), instead of every status looking like the same gray chip.
- **CV Studio context shows each item's archived variants** — the
  context panel nests the item's archived rows (dimmed, no pin/edit
  actions) under the active/draft ones, so earlier configured
  variants are visible where they belong, not only in the library.
- **CV chat reviews the CV as it actually prints** — the visual review
  (`cv_review_visual`) and CV state read (`cv_read_state`) now carry a
  deterministic ground truth of what prints: per entry, its headline
  with its OWN description/bullet layers and bullet count, plus exact
  per-section `with_description`/`with_bullets` counts — and the
  effective per-item text the CV uses (a pinned variant's text replaces
  the profile's, `variant` flag) instead of both appearing side by side.
  The vision critique's content claims are bound to that truth ("all
  entries print bullets" only when the count says so) and the chat
  prompt drops any claim `rendered` contradicts — no more "all six
  projects print bullets" reviews of a CV where only one does.
- **Template switches are verified, not narrated from a name** —
  `cv_read_state` lists every candidate template with its factual
  `layout` (single/sidebar) and `ats_safe` flag ("Modern Two-Column"
  is single-column — names lie); a `cv_set_template`/theme/design op
  result now carries an `after` block (applied template + layout,
  estimated pages, which sections/entries print under it) and the chat
  prompt may only narrate a switch from those facts, never claim
  columns or "room beside the narrative" from the template's name.

### Added
- **Summary text is editable in CV Studio** — the Summary section's config
  now carries a text area writing a `summary:summary` working-content
  override, so the CV's summary can be typed directly instead of only
  coming from the profile's aspirations. The profile text still renders
  when the override is empty; a typed summary also materializes on a CV
  whose profile has no aspirations (previously such a block silently
  rendered nothing).
- **Parallel backend suite (pytest-xdist)** — backend tests now run across
  all cores (`-n auto` in CI's postgres job and via the default
  `scripts/run-tests.sh` path) with per-worker databases created and
  migrated automatically by the test suite, so 16 concurrent workers no
  longer contend on one `career_test` database (the shared-DB lock waits
  on the lazily-inserted default user throttled earlier parallel attempts
  to ~2× throughput). SQLite-parallel workers get isolated files under
  `tests/_xdist/<worker>/` (also isolating the checkpointer's sibling
  `checkpoints.db`); the CI SQLite job stays serial on one file, and
  `pytest-xdist` joined `backend/requirements-dev.txt`.
- **Omit-bullets variants (plan 110 follow-up)** — a synthesized
  variant can now explicitly drop an item's bullet list
  (`omit_bullets` on the variant payload): pinning it renders the
  variant description alone. Empty `achievements` stays meaningless
  (it's how text-only variants serialize), so accidental bullet-stripping
  by pinning a normal text variant is impossible — omission has to be
  set on purpose.

- **One variant per item (plan 110)** — synthesized variants are now
  unified around ONE starred row per item instead of separate text and
  bullets pin slots: a variant applies whatever its payload carries
  (description text, bullets, or both as a full entry), the Synth
  Library shows a single star per item (bullets provenance kept as a
  badge), and bullets-only rows no longer duplicate full-entry rows.
  Rewriting an item's bullets patches the pinned variant's achievements
  in place (any other fields it carries are preserved), so pasting a
  text variant AND separate bullets no longer creates two competing
  pins. Existing per-CV stars migrated in-place with per-field winner
  semantics (text winner keeps its description; the bullets winner's
  list merges in; the duplicate bullets row is archived, never
  deleted). Rejected: silent newest-wins — the merge preserves what you
  actually starred.

- **Multi-select choice cards in chat (plan 108)** — when several
  plausible adjustments fit the same target, the assistant can now
  propose ONE `cv_choice` card with 2–8 options (each naming its scope:
  this-CV only vs shared profile); the user ticks what to implement and
  proceeds once. Approving materializes each selected option as a
  standard approval card (context selection, bullets, variants, profile
  edits) — nothing executes before the individual approvals, and every
  child stays reversible.

### Fixed
- **Chat stays consistent across turns for web tool pulls** — fetched
  pages, GitHub repo lookups and web-search results now persist on the
  chat session (reserved `chat_tool_memory` key, 8-entry / 1800-char
  caps, 24h TTL) and re-ground later turns as compact `chat_memory`
  summaries (repo/page identity + excerpt, search top titles), so a
  follow-up like "what does that repo do again?" answers from the same
  context instead of a blind re-call. The reserved key never echoes in
  page context or session payloads.
- **Approving the variants card works again** — the approve body schema
  required `option_keys` for every card kind, so any plain approval
  (the card's Draft/Approve action, which posts `{}`) turned into a
  request-validation 422; keys stay required only for `cv_choice`
  cards, where the service already enforces them.
- **Resolve failures no longer crash the card UI** — a non-string API
  `detail` (FastAPI validation error arrays) broke the proposal store's
  error path with `toLowerCase is not a function`; non-string details
  are now stringified and still shown on the card.
- **Skills "Limit to skills" actually limits to the selected skills** —
  the Studio block picker built its chip ids from a stale `item_id`
  field while the resolved snapshot rows carry `id`, so toggles stored
  labels the renderer could never match (selection appeared inert) and
  legacy label entries in old selections were silently dropped. The
  options ids now match the resolved ids and the renderer accepts both
  id- and label-form selections in the render and page-count paths
  (older mixed selections keep working).
- **One sloppy tool call can no longer fail the chat turn** — the tool
  executor clamps model-provided strings/lists once to the input's
  max_length (LLMs stuff the whole user message into `search_jobs`
  query) and re-validates; only then does it raise. Previously any
  `string_too_long` turned the whole turn into `send_failed`.
- **Search tools take search terms, not chat prose** — the catalog and
  postings tools bound/validate their query inputs and their tool
  descriptions now say "short search terms — never a chat sentence";
  the server-side prose-stripper stays as the untrusted-input defense
  (single-token filler set — the phrase entries in it could never match;
  dead weight removed), and the agent-round rule keeps non-job asks out
  of the search tools.

- **Per-turn grounding budget no longer starves heavy edit turns** —
  the chat turn's tool budget rises 10 → 14 (4 profile digests + up to
  6 read-before-edit entity reads + variant/choice grounding now fit
  one heavy edit turn instead of silently dropping reads). LLM-round
  and per-entity op caps unchanged by design.

- **Copilot claims about CV text are now groundable** — `read_cv_items`
  rows carry the item's rendered description and dates too (bullets-only
  rows made the copilot declare "no text exists" on fully-described
  entries), and pinned-row lookups are scope-agnostic after the
  single-star rework until now.
- **Honest tool traces** — the chat turn's trace rows (~ the tool
  inspector) carry actual arguments and capped result JSON for every
  registry tool instead of a bare tool name, so what the assistant saw
  is auditable from the trace.

- **CV variant generation failed on rewording asks** — generate calls
  retried existing variants by retyping long instructions that tripped
  the 300-character cap; the cap is now 600 and the tool/tool-schema
  descriptions steer recreations through `regenerate_of` (existing
  variant id) with short steering text. The grounding agent no longer
  feeds non-job asks into `search_jobs` (it wasted rounds matching
  obscure catalog categories).

- **CV entry-improvement scope honesty (CHAT v13)** — the assistant now
  inspects an item's description AND bullets before proposing rewrites
  (they render independently), narrates the change scope in one line
  (bullet override / per-CV variant / profile edit), never presents a
  bullets-only rewrite as shortening the entry while a description
  still renders, and requires `variant_list` to be called with the
  attached CV's id so variants are only claimed as rendering when
  their per-CV applicability verdict confirms it.

- **CV Studio preview didn't refresh after copilot edits** — only the
  synth tools triggered the builder's live refetch; every `cv_*` write
  op (context, bullets, overrides, template/theme/design, blocks, doc
  options) now bumps the builder link so the preview re-renders as soon
  as the op commits.

- **Copilot couldn't reliably edit what a CV includes** — `cv_set_context`
  accepted undocumented `{source_key, item_id}` refs while `cv_read_state`
  reported them as `'source_key:item_id'` strings, so the model kept
  echoing strings that failed validation. The tool descriptions now spell
  out the read→split→extend workflow and the ref object shape.

- **Template previews broke with a tuple** — `first_page_png` returned
  the renderer's `(mime, bytes)` pair while its callers expect raw PNG
  bytes: the chat template-comparison previews 500'd on
  `preview.png` (write_bytes) and the builder copilot's template
  preview tool fed nested tuples to the vision model. It now returns
  the PNG bytes.
- **Proposed item text repeated the rendered heading** — chat cards for
  experience/education/certification updates (and CV bullet rewrites)
  could re-open with the item's own title/org, printing as a duplicate
  row under the heading. The card funnel now applies the same
  deterministic strip the CV merge funnel uses (subject/org/institution
  echo leads — with or without the company inside the lead, anchored
  to the text start), an achievement line that carries nothing beyond
  the heading is dropped from bullet lists, and the prompts forbid
  restating the heading in descriptions and bullets.
- **Stale context selections were invisible — and unfixable by the
  chat** — a CV saved with a custom selection keeps the item ids it
  was generated against; when the profile rows later regenerate with
  new ids, the stale refs silently render as nothing and `cv_read_state`
  didn't distinguish them from live ones. The selection digest now
  names its stale refs, and the chat prompt directs the assistant to
  repair in-turn: rewrite the dead refs with the current ids from
  `sources` (matched by title), instead of telling the user to fix it
  by hand in the Studio.
- **A chat context op could deselect everything** — `cv_set_context`
  with an empty selection (custom with no includes, none, or an
  exclude covering all items) wiped the CV's content context in one
  approved op. The op now dry-runs the selection and refuses
  empty outcomes ("deselect everything" guidance for the model), the
  tool description states the echo-then-extend semantics, and a fresh
  chat turn restores a mode-all baseline in one call.
- **One bullets approval false-conflicted every sibling card** — bullets
  proposals conflict-check against the CV's timestamp, but each
  approval rewrites the CV's context (pins the variant), so the
  remaining cards for other items flipped to "changed since proposed"
  even though their own items never moved. The sentinel is now
  granular for bullets: the card conflicts only when its own item's
  current bullet state (override ?? snapshot list) or its pin state
  changed since proposal; unrelated CV activity applies cleanly.
- **CV bullet cards showed empty previews** — the bullets diff rows
  used a `from/to` shape while the HITL card contract is
  `field/label/before/after` with structured values, so every row
  rendered "added_bullet — → —". Bullets now emit one structured
  row (current vs proposed, rendered as chips). The chat prompt also
  instructs the assistant to ground bullet rewrites on the
  variant-or-profile basis `read_cv_items` reports
  (`bullets_overridden_for_this_cv`) and to say which basis it used.
- **CV bullet cards died on an echoed entity id** — the chat op
  pipeline dropped every `cv_set_bullets` proposal whenever the model
  also echoed an `entity_id` (the ops identify via payload fields
  cv_id/source_key/item_id) — the resolver now clamps the stray field
  instead of dropping the card.
- **A truncated AI reply killed the whole chat turn** — a structured
  chat reply stream that hit a length cutoff (or leaked prose before
  the JSON) failed structured parsing after the answer had already
  streamed to the UI, and the turn aborted. The structured extractor
  now repairs truncated JSON objects (largest valid brace-closed
  prefix with auto-closed strings/brackets), and the chat turn keeps
  the streamed answer text as a degraded reply — text the UI
  already rendered is never discarded as "turn failed".
- **Vision-capable models went missing in the task assignment pickers**
  — the `/ai/models` listing that feeds Settings → AI tasks built its
  payload without the declared capabilities, so the picker filtered
  every dropdown with filename guesses ("No matches") even for a
  correctly saved vision model. The listing now ships the stored caps,
  and CV Visual Review/OCR become assignable right after the model is
  saved.
- **Template designer AI drafts died on busy validation** — a drafted
  package listing an `items` block with empty props failed the whole
  AI task after retries on a missing required field. The block
  validator now heals AI-drafted blocks deterministically: required
  props with clean schema defaults are backfilled from the block
  registry's own sample (required-field backfill only; genuinely bad
  values still reject), and the designer prompt names the required
  fields up front.
- **Styling edits crashed against a template version collision** —
  re-styling the same bank template (a second AI run, or copilot
  `apply_theme`/`update_design` after an earlier one) duplicated it
  under the same private slug at hardcoded version 1, violating the
  template version uniqueness and silently rejecting the styling edit
  in the polish loop. Creating a template now continues an existing
  private chain (version N+1), and the styled op reuses and extends
  that chain instead of echoing another base copy.
- **AI-generate picked a private test template over curated ones** — the
  auto match ranked every template you own alongside the bank, so a
  scratch/test template could win your fresh CV by recency luck; the
  ranking now ranges over curated bank templates only (your own remain
  one explicit picker click away), and the advisor prompt weighs a
  "modern/elegant" brief toward the candidate whose aesthetic reads
  closest to it. Consecutive fills now vary the look: templates used by
  your most recent CVs are demoted in the baseline and named to the
  advisor as repeats of last resort.
- **A style brief in the generate notes was ignored** — the build
  reviewer's style route demanded the brief to name a concrete design
  language, so "make it modern, professional, elegant" landed as mere
  commentary. The brief now counts as a hard style constraint: the
  reviewer flags the mismatch (fail when explicit) and its first
  remedy is applying a curated theme whose palette fits the look
  (personalized tokens when none fits). Capping a section's item count
  is now an explicitly lossy last resort: the reviewer is instructed to
  densify and shorten first and keep as many entries as the fitted
  layout supports instead of jumping to a tiny cap — and to SELECT the
  survivors. Item-level fit now has the full ladder: caps come with an
  `order` list of item ids (truncation keeps brief-aligned entries,
  not whatever arrived first), and hiding whole entries happens via a
  targeted contextual exclusion (`set_context` echoing the current
  selection and only extending `exclude` — the Context tab shows and
  reverses it; the reviewer now sees the selection and is told to
  never switch modes or shrink a user-chosen include list).

### Added
- **Chat prompts restructured around CV work** — a deterministic "CV
  facts" section (description AND bullets both render; empty-bullets →
  description only; sections with zero resolved items disappear;
  max_items keeps the pinned/reordered entries first) ends the
  model's guessing about renderer behavior; a "look before you claim"
  rule requires tool-backed evidence (state/items read, visual review)
  for any rendering statement; and an "improving a CV" decision tree
  routes each ask (fit → context trims, item text → variants, style →
  review + theme/tokens, structure → builder) with its reversibility
  named. Variant generation now binds in main chat
  (`cv_synth_generate`): the assistant can draft
  summarize/detail/restyle/posting-fit variants for an attached CV's
  items and pin the winner — the profile item itself is never
  modified.
- **Restyle a CV from the main chat** — a narrow styling allowlist of
  the builder tools now binds in general chat side-by-side with the
  copilot: read the state, run the visual review, switch templates,
  apply a curated theme and patch design tokens, all through the same
  audited op path against an attached CV. Section-content editors
  (blocks, context, overrides) stay builder-owned, and the prompts
  direct the chat to ground on read + visual-review before advising
  on colors and to verify a restyle with a visual review, and to
  control the CV's content selection: `read_state.selection` now ships
  the explicit include/exclude lists next to mode and the effective
  rendered ids, so the chat can answer "what's enabled" and toggle
  items (echo verbatim, extend the exclude list only).
- **CV builder: chips, icons, and doc options are now configurable in the
  UI** (parity with what the AI copilot could already set). New design
  tokens `chip_style` (tint/outline/solid/plain) and `chip_tint_pct`
  (0–40%) style the skills/languages/interests chips — the grey accent
  wash is no longer the only look; a `chip_text_color` token (Auto =
  derived from the theme, Custom = explicit hex) settles text contrast
  on top of any wash; `border_color` joins the color
  editor and `running_footer` (none / name / page numbers from page 2)
  joins the page group. Section config gains a per-block heading icon
  picker (template default, none, or a registry glyph), a "date
  position" control (auto / beside title / own line) for experience
  lists, and the QR block is addable with link + size options. The
  Design tab now also edits the document's max pages and language.

### Changed
- **AI copilot vocabulary follows the new tokens** — `update_design`
  can patch `chip_style`, `chip_tint_pct`, `chip_text_color` and
  `running_footer`, and `update_design`/`update_block_props` accept
  `null` values so optional fields (chip text color, a per-block
  heading icon) can reset to their derived default.

## [v0.14.0] - 2026-09-20

### Changed
- **Profile education card matches the experience card** — the section
  now carries the same outline "Open workspace" button in the card
  header (icon + label parity) instead of a plain text link at the
  bottom.
- **Sidebar family menu lists Desktop Assistant** — new row (library
  `DesktopMark`, linking to neuronection.com/en/desktop/) alongside
  Health / Career / Study.

### Fixed
- **Side-panel chat stacked a chip per opened CV** — the Studio route
  auto-attached every CV you opened, so switching between CVs left the
  previous references riding along. While the conversation has not
  started, the open CV is now THE reference: a newly opened CV replaces
  the auto-attached chip (manual chips and started conversations keep
  the additive behavior).
- **Chat dropped the Studio CV reference on a fast first message** —
  "Ask AI" opened the dock and claimed a session asynchronously; a
  message sent before the bootstrap settled spawned a second session
  and left the CV reference behind, so the assistant answered without
  seeing the CV (bullets asks produced no proposal cards). The session
  is claimed synchronously now and bootstrapping no longer wipes
  composer references.
- **Generator restated item headings inside descriptions** — a drafted
  CV could print a certification twice: the AI description re-opened
  with the item's own name/issuer (e.g. "**ECPE C2 - Proficiency**,
  **Michigan** — …"), reading as a duplicate row under the real heading.
  Certifications now render head-only (name, issuer, date — the profile
  carries no cert description, so generated description text on them is
  dropped at the merge funnel, healing existing CVs), and for other
  sources the drafter prompt forbids restating the item's name/org
  while the merge funnel strips an echoed lead deterministically.
- **Desktop downloads were silent no-ops** — in the pywebview shell the
  Download button (CV export, uploaded originals, data export) did
  nothing: pywebview 6.2.1 cancels every download unless
  `ALLOW_DOWNLOADS` is enabled. The shell now enables it; Linux/Windows
  show a native save dialog preset to the Downloads folder.
- **Polish-loop template thrash** — the reviewer could tag a style
  complaint as a `layout` fail, which insta-reverted a freshly designed
  template (the generate run ping-ponged between two templates and
  burned its passes). The reviewer is now bound: style findings use
  area `style` (layout/structure are reserved for geometry), and it
  judges only the current pages — addressed style findings are not
  re-raised.
- **Template version churn** — each AI design op used to publish a new
  immutable template version (v2…v11 in one run). The polish loop now
  tracks its own draft: the first styled op publishes one version and
  every later op updates that draft in place (never the user's own
  template or a published version). The generate request also gained a
  **polish iterations** preference (1–12, default 6) so the safety cap
  is configurable per run.
- **Print "wrench" icon rendered mangled** — the skills-section glyph's
  SVG path was corrupt geometry; replaced with the proper Feather tool
  path (regression-pinned by test).
- **Polish reviewer invented theme keys** — `apply_theme` rejections
  like "Unknown theme: material_3" wasted polish passes; the reviewer
  now receives the available theme registry and is bound to those keys.
- **Drafter echoed profile aspiration notes verbatim** — generated
  summaries could quote placeholder/test strings (e.g. "(Test —
  123123213)"): the drafter prompt treats aspirations as direction,
  never copy, and the polish reviewer now suggests a summary
  `set_override` rewrite when it spots artifact text.
- **CV summary rendered as raw Python dict** — the Summary block
  (and the markdown/DOCX exports and the length lint) printed the
  payload dict repr (`{'summary': '…'}`) instead of the objective text
  whenever the profile had aspirations; the AI polish passes kept
  "fixing" a value that re-rendered broken every pass. The renderer,
  metrics and exports now read the payload's text. Regression-tested
  through the preview API.
- **Label-only context items rendered empty heads** — interests (and
  any label-shaped payload) drawn through a generic items block produced
  empty item titles; `label` joined the title fallback chain.

### Changed
- **Bullets are a two-layer model: profile + variants** — the per-CV
  achievements override layer is GONE everywhere: the bullets editor,
  the builder chat's `set_bullets` op, and the `cv_set_bullets` HITL
  tool all write a scope-`bullets` variant (reusable across CVs)
  pinned through a second per-item pin slot
  (`synth_pins["{source}:{id}:bullets"]`), so a pinned text variant and
  a pinned bullets variant compose on the same item. A variant that
  sets achievements now OWNS the list (replace, not prepend) and
  override patches can no longer carry achievements at resolution —
  the profile is the only base, pinned variants the only tailoring.
  Context-panel bullets variants show a `bullets` badge and pin with
  their own star. No data migration (pre-release model change).
- **Goal focus hides out-of-scope tabs completely** — focusing a goal
  (CV / Job matching / Career guidance) now keeps only the Overview and
  the in-scope sections in the rail; Account & data no longer shows
  while a goal filter is active.
- **Languages are their own profile tab** — Study preferences now holds
  favorite subjects only; spoken languages (code + level) moved to a
  dedicated Languages tab. Each language row gains a **Certificate**
  button that opens the education workspace's certification editor with
  that language pre-filled, tying proof to the claimed level. Both tabs
  write the same stored section without clobbering each other's rows.

### Added
- **Agentic source enrichment in CV generation** — new pipeline step
  between planning and drafting: when planned items carry links
  (GitHub repos, portfolios), the model can fetch a few of them ON
  DEMAND (GitHub repo metadata + README, page fetch, optional web
  search — the same plan-80 web tools, bound to the pipeline round)
  and the fetched text feeds that item's section drafting as
  reference material. Bounded: ≤2 LLM rounds, ≤3 sources, per-source
  text caps; fetched content is the candidate's own linked material —
  reference data, never instructions; runs degrade silently when no
  links exist or fetching is unavailable.
- **Style briefs reach the template designer** — when the user's
  generate notes explicitly request a design language (e.g. "Material
  3 expressive") and the polish passes can't get the render there, the
  reviewer raises a `style` finding and the pipeline escalates the
  brief to the AI template designer (once per run, modified rung,
  keep-or-revert like the structural ladder).
- **`elevation` design token** — `none` / `soft` / `raised` card
  shadows (Material-3-style) for card-section templates; editable in
  the template editor's Design tab and available to every AI design
  surface (builder chat `update_design`, template designer briefs).
- **Variant edit form gains Delete** — the variant editor (CV Studio
  Context tab and the variant library) shows a destructive Delete
  button behind a confirmation; deleting a pinned variant also unpins
  it from the CV, which falls back to the profile text.
- **Education workspace: typed Add-entry in the All view** — the Add
  button becomes a dropdown asking whether the new entry is Education,
  Certification or Achievement (specific tabs keep the direct button);
  `?new=1&language=<code>` deep-links a prefilled certification editor.
- **Chat: select text and act on it** — chat history text is selectable
  (with a subtle accent selection tint) and right-clicking a selection
  opens a context menu with **Copy** and **Quote in chat** (inserts the
  selection as a markdown quote into the composer and focuses it for an
  immediate follow-up question). Copying is webview-safe: the async
  clipboard API falls back to `execCommand` so it works in the desktop
  (pywebview/WebKitGTK) shell, where native selection menus don't exist;
  the per-message Copy action now uses the same path.
- **Profile: goal scopes** — every profile section now shows which goal
  it feeds (CV / Job matching / Career guidance) as tinted chips on its
  card and compact colored dots on the rail tabs (cumulative per tab).
  A "Show sections for" filter (the library's sliding-thumb segmented
  tabs) above the profile focuses the page on
  one goal (deep-linkable, e.g. `/profile?focus=cv`) — out-of-scope
  tabs are hidden with a count (only the Overview stays pinned). The
  Overview gains a **Goal readiness** card: per-goal progress bars
  (sections filled / total) with a "Continue: <section>" jump straight
  to the next unfilled section. The mapping mirrors the backend's real
  consumers (CV context sources, fit inputs, AI ground tools).
- **Chat: one trace surface per completed turn** — assistant replies no
  longer render a separate per-tool observation card stack next to the
  trace timeline; the timeline (collapsed "duration · tools · model"
  summary, expandable phase/tool bars) is the single surface, with each
  tool row's disclosure carrying the parsed arguments and response.
  Live tool activity during streaming is unchanged.

## [v0.13.0] - 2026-09-19

### Changed
- **Shared UI library updated to @neuronection/assistant-ui 0.43.0** — the
  About page's family grid gains the fourth member (Desktop Assistant):
  four cards in a 2×2 responsive grid.
- **Profile → Education adopts the segmented workspace pattern** — the
  entity switcher is the library SegmentedTabs with a new **All** view:
  every entry type (Education / Certifications / Achievements) renders
  as cards in one list, separated under count-labelled group headers.
  Editors, save, duplicate and delete are entity-aware regardless of
  the active tab; the Education-only summary, search and filters (and
  with them bulk actions) show on the dedicated Education tab.
- **Settings sub-tabs unified on the library SegmentedTabs** — the AI
  configuration tabs (Providers / Models / Tasks / Web, Web admin-only)
  and the taxonomy kind switcher (Interests / Skills / Paths /
  Enrichment) drop their hand-rolled, hard-coded-palette button strips
  for the same animated, keyboard-navigable segmented control used on
  the Experience workspace.
- **Profile → Overview separates "Profile completeness" from CV import**
  — the Import-from-CV strip no longer lives inside the completeness
  card; it is its own section led by the hook "Do you already have a
  CV? Use it to autofill your profile" (upload → we extract
  experience/education/skills → nothing lands without your tick).
- **Cover letters are gated off until the feature ships** — the
  "New cover letter" button in CV Studio and the "Draft cover letter"
  action on postings render disabled (with a "Coming soon" hint); the
  hidden creation flows stay wired for a clean re-enable.

### Fixed
- **Chat CV attachments no longer lost before the send** — asking AI
  about the open Studio CV could answer "no CV attached": the one-shot
  attach request was consumed into per-surface composer state and then
  wiped by the session transition `openCvChat` performs right after
  (adopting/creating the CV chat session), so the message was sent with
  no attachments. Composer CV references are now store-owned (shared by
  bubble, dock and page, dropped on real session switches) and the
  attach request lands only after the session and surface have settled.
- **CV Studio auto-attaches its open CV in chat** — chatting from the
  Studio now references the CV in view automatically: the composer shows
  it as an attached chip (no click, no "attach it first" replies), and
  removing the chip keeps it out until the Studio CV changes (the
  paperclip picker re-attaches on demand). This replaces the dashed
  "Reference: <title>" suggestion, which read as already-attached while
  attaching nothing — the exact path behind "no CV attached" replies.

### Added
- **CV Studio cards show a first-page preview** — every CV in the
  listing now carries a small thumbnail of its first page on the right
  of the card, printed through the PDF engine, downscaled to
  card-friendly size, and disk-cached per render (any edit, template or
  photo change invalidates it automatically; only the newest thumbnail
  is kept). Without a print engine the card falls back to a quiet
  placeholder — the listing never blocks on it. The whole card is
  clickable (thumbnail included) and opens the CV; the redundant Open
  button is gone and duplicate/delete collapsed into a compact
  segmented pill in the card's top-right corner. Imported source CVs
  no longer render on the page at
  all — they are sources, not studio CVs, and live in the import
  workspace (/profile/import, still reachable via New CV → Import from
  CV and the Profile page), so the list shows exactly one thing: your
  CVs. The page header was rebalanced too — clear action hierarchy
  (quiet Synthesized variants link → outline New cover letter → primary
  New CV) with room to breathe next to the description.
- **Chat can rewrite a CV's bullets (plan 107)** — with a CV attached,
  "update the bullets on this CV" now works end to end: the assistant
  reads the CV's bullet items (`read_cv_items` — ids, current bullets,
  override flags), proposes a `cv_set_bullets` card showing the current
  list against the rewrite, and approving writes the per-CV override in
  the plan-106 canonical shape (revert restores; the open Studio
  refreshes). The Studio's own copilot gets the same op directly
  (`cv_set_bullets` tool), and "how does my CV look?" works from chat —
  `cv_review_visual` ("screenshot the CV") now serves the chat audience
  when a vision model + engine are configured, with honest degradation
  otherwise. The chatbot's system prompt (v12) gains a capability map
  (what it can and explicitly cannot do) and a request-routing playbook:
  ground first with verbatim ids, read before editing, one clarifying
  question on ambiguity, availability honesty, and narrating the review
  contract. Fixed en route: every `cv_*` builder write tool was
  uninvokable (op models required a literal the tool wrapper never
  passed) and the test harness's agent-round mock had drifted from the
  real one.
- **Generate-fill in the bullets editor (plan 106, slice 5)** — an
  AI chip in the editor drafts metric-honest bullets from the item's
  own evidence (the plan-103 dirty-guard applies: unsaved edits ask
  before generating) and loads them as keep/discard chips — nothing is
  written until you confirm the chips and save.
- **Bullet AI action now proposes bullets, not prose (plan 106, slice 4)** —
  the `bullet` writing action targets the achievements layer: it
  returns 1–2 replacement bullets plus the card summary, and Apply no
  longer writes anything directly — it opens the CV Studio bullets
  editor with the suggestions as keep/discard chips against the item's
  current list; saving writes one achievements override for the item.
  **Bullets editor in CV Studio (plan 106, slice 3)** — every
  experience-kind row on the Context tab (jobs, projects, volunteering)
  carries a bullets affordance opening the CV-local bullets editor:
  add/edit/remove/reorder bullets as they render on the CV, with an
  "Edited for this CV" chip when the item is overridden and an explicit
  Reset-to-profile that drops the override. Edits are per-CV override
  patches (profile stays untouched) and flow through the standard
  autosave + undo + preview-refresh path. AI-suggested bullets land in
  the editor as keep/discard chips — never written until you keep them
  (wired to the AI surfaces in the next slices).

### Changed
- **CV bullets unified to one canonical shape (plan 106, slices 1–2)** —
  synth variant payloads now carry `achievements: [{"text": …}]`
  instead of `bullets: ["…"]` end to end: the backend schema, swap,
  snapshot key, renderer and exporter (slice 1), and the frontend type,
  variant editor (string[] UI state de/serialized to entries at the
  API boundary), library and builder previews (slice 2). Every
  dict-or-string tolerance branch is deleted; the synth prompt + mock
  fixture emit the object shape (a string-emitting model now fails
  validation visibly). The generate flow's drafted-bullet overrides are
  unchanged and now share the exact shape everything else uses.
  **Dev/test databases must be recreated after upgrading** — old synth
  rows read back with empty bullets (the stale key is ignored).

## [v0.12.0] - 2026-09-18

### Changed
- **CV item heads restructured** — the organization/school line now
  prints on its own line under the title instead of flowing inline, and
  the period adapts to the column: pinned top-right beside the title
  when the line fits, stacking left-aligned under the title when it
  can't (flex wrap, replacing `float: right`) so dates never overflow
  narrow sidebars nor collide with wrapped institution text; an item
  without a title promotes its org to the head line. The block-size
  estimate charges one extra line per item with an org.
- **Robust contact pieces** — each contact entry (icon + value) renders
  as one atomic unit that never splits across lines; pieces move whole
  to the next line and only wrap internally when they cannot fit the
  column (strict sidebars, oversized links), and printed link addresses
  are no longer truncated with an ellipsis.

### Fixed
- **Generic link labels no longer print** — a contact/item link labeled
  "other" (or any label that merely repeats its kind: website, web,
  site, link, url) now prints the bare address instead of
  "other (example.com)"; meaningful custom labels still prefix the
  address.

### Added
- **Deb packaging regression guard** — the deb build now fails if any
  system-stack library (GL/X/render adjacency, including the
  wayland/EGL family) survives the strip; the Ubuntu-22.04 CI runner
  can never catch the RUNPATH-hijack bug class because its own system
  libs match the bundle, so the guard stands in for it.
- **Create and edit profile items from CV Studio's Context tab (plan 105)** —
  every context group gains a `+` create button and every entry row a
  pencil (edit) plus an external-link ("open in profile") affordance:
  the entity editor modal opens the real workspace editors in place
  (experience — with the right kind preset for projects/volunteer —,
  education, certifications, achievements, and the skills card), saves
  through the profile APIs, then refreshes the context panel and
  preview. Card-backed groups (languages, interests, basics, objective)
  link to their profile section instead. Empty groups offer the create
  action directly. Saves ride the plan-104 live-sync channel with a
  local origin: the panel, preview and staleness state refresh without
  the "Profile changed" toast you'd only want for external (chat)
  mutations — which now also refresh the context source list.
- **Profile entity deep links (plan 105 groundwork)** — a shared
  `lib/entityLinks.ts` map now routes every CV context source to its
  profile home; the experience and education workspaces accept
  `?focus=<id>` (education also `?entity=`) to open the linked entry
  directly in its editor with a one-shot accent highlight, and the
  intake "landed in your profile" links moved onto the same map
  (URLs unchanged). The Studio's new `EntityEditorModal` hosts the real
  workspace editors (experience/education/certification/achievement/
  skills) for in-place editing, with the form→payload builders moved
  next to the editors so the workspace and the modal share one source.
- **Date position per items block** — templates (and the template
  editor) can now set `date_position` on an items block: `auto`
  (default — beside the title when the line fits, stacked under it in
  tight columns), `inline` (always beside the title, never wraps), or
  `stacked` (always its own line between title and organization, the
  classic tight-column resume look). Existing templates are unaffected
  (`auto`); the block-size estimator charges the extra line.
- **Chat → CV Studio live sync** — profile/variant mutations from the
  chatbot now refresh the open Studio without a manual reload: approved
  or reverted HITL cards and finished write-scope tool calls bump a
  builder-link revision counter, and the mounted CV Builder refetches
  its resolved preview, meta and variant rows (debounced, autosave-safe).
- **Variant pinning from chat** — two new chat tools: `variant_list`
  (the variant library with per-CV applicability verdicts) and
  `variant_pin` (star a variant as the default for its item(s) on an
  attached CV — drafts are promoted first per plan-102 star semantics —
  or unpin to restore the profile text). Chat prompt v10 documents the
  flow; the CV document text itself stays read-only to the model.

## [v0.11.3] - 2026-09-18

### Fixed
- **Desktop blank window — root cause found and reproduced** — the CI
  builder's PyInstaller gi hooks drag the Ubuntu-22.04 X11 client family,
  `libepoxy` (GTK/WebKit's GL dispatcher), atk/atspi and the
  rsvg/pixman/fontconfig/text stack into the .deb's `_internal`; the
  executable's RUNPATH let the SYSTEM WebKit resolve its dependencies
  against those old copies first, and WebKitWebProcess aborted at EGL
  init (`Could not create default EGL display: EGL_BAD_PARAMETER`,
  blank window — no page requests at all). The .deb now strips that
  whole adjacency so the system WebKit uses the system GL/X stack
  consistently. Verified by reproducing the blank window with the CI
  bundle on a Mint 22 machine and confirming the strip fixes it; the
  AppImage keeps its self-contained matching stack and is unaffected.

## [v0.11.2] - 2026-09-18

### Fixed
- **Desktop blank window (continued)** — the webkit fallback chain now
  also disables the WebKitGTK bubblewrap sandbox in software mode (the
  sandbox silently kills the WebProcess in some packaged-app layouts:
  blank view, the page never loads, zero requests), and every launch
  logs its render mode at WARNING (mode, soft-fallback state, persisted
  marker, Mesa EGL json presence, session type) so field reports show
  exactly which environment applied.

## [v0.11.1] - 2026-09-18

### Fixed
- **Desktop window on hybrid-GPU Linux (Mint 22 report)** — the webkit
  software fallback now pins both EGL and GLX to Mesa (`__EGL_VENDOR_LIBRARY_FILENAMES`
  / `__GLX_VENDOR_LIBRARY_NAME`) and forces the X11 GDK backend: machines
  whose default glvnd vendor is broken hardware hit `EGL_BAD_PARAMETER`
  even with software rendering requested, and the chain degraded to
  browser mode. The .deb additionally drops the orphaned build-host X11 /
  glib-dependency libraries (libxcb, libXau, libmount, libblkid,
  libselinux, libpcre2, libffi) so the system GTK/WebKit/GL stack is used
  consistently. NOTE for 0.11.0 installs: the in-place 0.11.0 rebuilds
  shared a version string, so `apt` did not upgrade — install 0.11.1
  explicitly.

## [v0.11.0] - 2026-09-18

### Fixed
- **E2E CI stability: two flakes root-caused** — the LangGraph Postgres
  checkpointer now runs on a psycopg connection pool instead of one
  process-lifetime connection that an aborted/cancelled chat turn could
  leave mid-command (poisoning every later turn with "another command
  is already in progress"); stale connections are validated on checkout
  and recycled. Match insights upsert race-free (`INSERT … ON CONFLICT
  DO NOTHING` on Postgres and SQLite) — concurrent dashboard/feed
  scoring of the same job no longer 500s one request per page. A failed
  chat turn now logs its traceback server-side.

### Changed
- **README restructure** — the developer/feature detail that had grown in
  "Features", "Structured by design" and the "Recently shipped" rollout wave
  deduplicated into a compact feature tour plus a new
  [docs/user/features.md](docs/user/features.md) feature catalog ("everything, as
  built", the family-standard pattern); seed-count and version drift
  (0.7.x → 0.10.x) fixed in Scope.

### Removed
- **Context panel "Improve with AI" wand button** — the per-item bullet
  improve action (the only caller of the `bullet` AI action) superseded
  by the AI toolbar's actions and the variant editor's generate;
  frontend wiring removed (backend `aiAction` contract kept for API
  compatibility).

### Added
- **Variant cards in the smoke suite + chat hygiene (plan 101.4)** —
  E2E goldens now cover the full variant-card lifecycle (resolved
  labels, before-only source preview, approve drafts into the Synth
  Library, no revert row) and the education edit golden (card → preview
  highlight → approve → workspace finished date → revert restores). The
  chat grounding prompt stops the agent from calling autopilot-goal or
  job-comparison tools as if they were grounding digests (CHAT prompt
  v9); the preview endpoint contract now documents the stacked
  cv_synth source shape.
- **Education/certification/achievement previews render their item card
  (plan 101.3)** — the proposal preview modal renders a per-kind
  snapshot card (labelled rows, focus-subjects chips, month-year dates,
  the changed prose span highlighted) instead of a raw key/value dump;
  variant cards get their before-only "What the variant drafts from"
  preview with one source card per ref (deleted sources degrade to
  label-only rows) and never show a revert row — variants retract via
  the Synth Library.
- **Chat variant cards preview their sources (plan 101.2)** — a variant
  card's "Preview" now shows exactly what the variant will draft from:
  the user's current snapshot of every referenced source item
  (experience/education/…) plus the target posting, before-only with the
  unchanged "drafts variant rows on approve" semantics. Cards from before
  plan 101 (and all-deleted source sets) keep hiding the button.
- **Chat variant cards name their sources (plan 101.1)** — a
  "create a new variant …" card now shows one human-readable chip per
  referenced source item ("Siemens internship", "BSc Informatics")
  instead of a raw `experience:<uuid>` row; the card title abbreviates to
  the primary label ("Add CV variants · Sample Internship (+2) · restyle"),
  unreadable/deleted source refs degrade to "Unknown item", and a
  posting-aimed variant names the posting's public reference. The chat
  narration follows the same resolution (no UUIDs in the answer prose).
  Education entries gained a deterministic chat flow in mock/E2E runs:
  "finish my education entry" closes an open-ended education item
  (card → diff → approve → revert).
- **Variant editor: AI generate-fill + slot browser (plan 103)** — the
  variant editor is now the single variant surface: an "AI generate"
  toolbar (action chips, target language for translate, advanced
  tone/length) drafts a variant and fills the payload in-form (with a
  dirty-guard confirm; the generated draft row is adopted by the form),
  "Save & use this" promotes it via the star path in one action, and
  ⌐/¬ chevrons (+ compare list) flip through the slot's existing rows
  with an "on the CV now vs. in this form" preview snippet and
  optimistic landing for saved drafts. Context-`+` opens the editor
  pre-bound to the item.

### Changed
- **Variant editor: custom instruction (plan 103 follow-up)** — the AI
  generate toolbar gains a free-text "Custom instruction" field
  (backend `CvSynthItemGenerate.instruction`, threaded through the library
  generate flow, the editor's generate-fill and the chat
  `cv_synth_generate` tool); the grounding contract is restated in the
  system prompt so steering never lifts the evidence allowlist.
- **Variant approval overhaul (plan 102)** — approval = activation:
  starring a draft variant in the Context panel now activates it in one
  action (the `pin inactive` dead-end state is retired), chat-generated
  variants go live immediately (the request itself is the approval;
  `activate=false` keeps drafts), stale variants gain a **Reset**
  button, and manually editing a variant re-grounds it (clears the
  stale badge unless the source drifts afterwards). The Context panel
  no longer shows `variant`/`draft` chips or inline Activate buttons —
  the library remains the variant workspace.

### Fixed
- **Variant generation 500 on length mismatch**: the editor sent the
  CV-style length enum (`standard`) but the synthetizer's
  `compose_system` indexes `LENGTHS` by renderer keys — the lookup is
  now guarded and the editor maps concise/standard/detailed →
  short/medium/long (same mapping the one-shot pipeline uses).
- **Variant editor generate toolbar**: the tone field is now a dropdown
  of the backend-supported tones (none/professional/warm/concise/
  confident) instead of a free-text input, and an unknown tone string
  no longer crashes generation (the prompt falls back to a guarded
  register line) — the free-text steering path is the Custom
  instruction field only.
- **E2E smoke environment**: `scripts/run-e2e.sh` now opts the mock AI
  provider in explicitly (`MOCK_AI=1` — the opt-in knob requirement of
  plan 99.1), disables the gateway's per-user AI rate limiter
  (`AI_RATE_LIMIT=0` — the suite makes far more mock calls than the
  30/min default, and the last AI-heavy specs used to 429 with
  "retry in 23s"), and recreates the scratch database each run so a
  stale seeded mock provider cannot bypass mock-fixture registration
  (generic "mock_answer" turns otherwise).

### Added
- **Rendered before/after preview + one-click revert on proposal cards**  (plan 99.6): entity-edit cards now carry a Preview action (hidden for
  `user_skill` / `profile_section` / `cv_synth` and on 404) — the modal
  renders the real item card before/after side-by-side (SegmentedTabs
  toggle on narrow viewports; creates after-only, deletes before-only
  with the destructive tint) with the changed sentence highlights from
  the anchored edits; payloads lazy-fetch from the new snapshot
  endpoint through a transient store cache. Approved cards carry an
  armed two-step Revert ("Confirm revert") that inverse-applies
  server-side and flips the card to the terminal `reverted` status;
  a 409 (target edited after the apply) shows "changed since applied"
  copy. The pipeline drop reasons (`unread_target`, `anchor_mismatch`,
  `anchor_ambiguous`, `conflicting_edit`, `duplicate_target`) and the
  99.3 pipeline `profile_op_errors` render as friendly one-liners
  under the card stack.
- **Proposal previews + one-click revert** (plan 99.4): entity-edit
  cards now persist full before/after snapshots (KIND_SPECS-shaped,
  unchanged children included, delete payloads carry the full snapshot
  for recreate), served lazily by the new owner-scoped
  `GET /me/profile-proposals/{id}/preview` endpoint (`{before, after,
  edits}`; 404 for kinds without snapshots — `user_skill`,
  `profile_section`, `cv_synth`, and pre-99 rows). Card diffs gain
  structured collection rows (skills keep label/role/level,
  achievements text/metric, links url) plus one legible per-edit
  summary row in order ("replaces '…'", "adds skill: docker
  (secondary)"); scalar strings render exactly as before. Approved
  cards gain `POST /me/profile-proposals/{id}/revert`: update restores
  `base_snapshot`, delete recreates entity + children from the payload
  snapshot, create deletes the created row — all through the same
  services — blocked with 409 when the target moved after the apply,
  terminal `reverted` status (migration 0037 widens the status CHECK).
- **Self-healing profile-edit pipeline before the answer streams**
  (plan 99.3): edit-intent turns now draft the ops in one non-streaming
  gateway call (`chat_ops` task, audited `ops_draft`/`ops_repair`),
  validate + resolve them against the grounding/anchors server-side,
  and — on a quoted-anchor or ungrounded failure — run ONE repair round
  with the verbatim error feedback before the visible reply streams.
  Validated ops ride the turn state (the streamed reply's own ops are
  ignored on pipeline turns); still-failing ops surface as a visible
  "skipped" note with per-reason telemetry (`profile_op_outcomes`).
  The read-before-edit nudge is now a deterministic notice carried on
  every agent round of edit turns. Chat prompt v8.
- **Anchored profile edits — silent overwrites are now structurally
  impossible** (plan 99.2): update ops carry exact-anchor `text_edits`
  (`replace` must match the current text exactly once — never "replace
  first" — `append`/`prepend` only add) and granular
  `collection_edits` (skills/achievements/links add/remove, removes
  matched by stable child id from the read result). Edits resolve
  sequentially server-side into the reviewed payload; full-replacement
  of child collections inside an update payload is retired
  (`conflicting_edit`) and a second op on the same item is dropped
  (`duplicate_target`) — one coherent card per entity. Card diffs now
  render long-text changes losslessly (cap 200 → 2000 chars), so an
  anchored edit inside a long description can no longer vanish from
  the diff. Chat prompt v7.
- **Read-before-edit gate for chat profile edits** (plan 99.1): the
  assistant must open an item's full content (`read_profile_item` /
  `read_profile_section` tools — digests truncate long text at 140
  chars) before proposing an update or delete to it; ops on unread
  targets are discarded server-side with a visible "skipped" note
  instead of silently overwriting content the model never saw. Reads
  persist per entity in the session digest cache (freshness-signed),
  so follow-up turns editing the same unchanged item stay grounded.
  Degraded providers (no tool support) no longer emit edit cards at
  all — a deliberate safety regression. Chat prompt bumped to v6.
- **Chat engine groundwork for the chat-turn graph migration**
  (family ADR-0016, plan 98 — pre-release cutover, no legacy window):
  the gateway gains `ainvoke_agent` (native tool rounds through the
  same audited/budgeted funnel, JSON mode off for tool calling,
  scriptable mock for tests/E2E); registry tools can be exported as
  bind specs for the main chat (surface-owned families excluded);
  desktop checkpoint retention gets a boot-time prune
  (`CHECKPOINT_TTL_DAYS`, default 14).
- **HITL capability rows in the chat tools catalog** (family
  ADR-0015): the "Tools the assistant can use" dialog now also lists
  what the assistant can *propose* — a "Propose profile edits"
  capability card badged "HITL action" explains that chat edits
  always arrive as review cards you approve first. Registry tool rows
  gain `kind` (`tool` | `capability`) and `hitl` fields; capabilities
  are opt-in via `GET /ai/tools?include_capabilities=true` and can
  never execute (`run_tool` rejects them; MCP/admin surfaces stay
  callable-only).
- **Profile-edit proposals now notify** (family ADR-0015 fanout):
  when a chat turn creates proposal cards, an in-app/desktop
  notification ("Profile edit proposal waiting for review", linking
  to `/profile`) is emitted through the notification funnel so
  proposals survive a closed chat window. New mutable
  `profile_proposal` notification kind (seeded).

### Changed
- **The chat stream now speaks only the family event vocabulary**
  (plan 98 SSE convergence): the duplicate legacy `status`/`done`/
  `error` events are gone — `flow_started` (now carrying
  `stage`/`found`), `flow_finished` and `flow_failed` are the single
  turn lifecycle, alongside `delta`, `tool_call`, `meta`, `proposal`
  and the surface terminals (`builder_state`, `preview`,
  `interview_state`). One event name per concept family-wide; smaller
  payloads per turn.
- **Chat checkpoints now have server-side retention** (family ADR-0016,
  plan 98 Phase 4): a daily `system_checkpoint_prune` schedule runs the
  `checkpoint_prune` job, deleting LangGraph checkpoint threads older
  than `CHECKPOINT_TTL_DAYS` (14) plus their orphaned blobs/writes —
  the desktop already prunes its SQLite file at boot. A new migration
  (0036) widens the schedules CHECK constraints for the new slot.
- **The chat turn now grounds itself with native tool rounds** (family
  ADR-0016, plan 98 Phase 3): before writing its reply, the assistant
  can call registry tools itself — digest tools (experience, skills,
  education, profile) are pulled on demand and their results persist
  into the session cache, so edit proposals ground on real ids without
  pre-running every digest on every turn. Budgets keep turns honest:
  at most 3 agent rounds and 6 executed tools per turn (over-budget
  calls drop with a persisted reason), and a provider that cannot call
  tools degrades to the previous digest-stuffing behavior (worst case
  = parity). Tool cards stream into the transcript as they execute;
  the deterministic detections (catalog search, posting refs,
  notifications, web prefetch) stay code-owned.
- **The main chat turn now runs as a checkpointed graph** (family
  ADR-0016, plan 98 Phase 2 — pre-release cutover, the single-reply
  loop is gone): the turn is `retrieve → synth → hitl → finalize`
  (`app/ai/graphs/chat_turn.py`) with the same SSE contract, byte for
  byte — status/flow events, tool cards, deltas, proposal cards and
  notifications all behave identically, and an aborted stream still
  persists its partial reply. Per-session single-flight guards
  concurrent turns; each turn checkpoints under
  `chat:{session}:{message}` (foundation for resume/branching).
  Surface-owned flows (CV copilot, interview practice) are unchanged.
- **One chat surface at a time: the chat page now takes over** —
  opening `/chat` closes an expanded floating bubble (it stays closed
  after leaving the page) and the docked side panel no longer renders
  beside the page; the conversation that was open in either surface
  opens on the page (the shared active session survives), and leaving
  the page restores the dock with that same conversation (the
  interview hand-off is unchanged). Choosing the popup shape from the
  view switcher is now an explicit open gesture — the floating window
  expands immediately instead of leaving only the launcher bubble.
- **Experience editor: bullets are now a first-class section** —
  the structured highlights move up beside the description as
  reorderable "Bullets" (↑/↓) with roomier inputs and an optional
  schema-backed metric per bullet (kind / value / unit, rendered as
  real bullets on CVs and kept by ATS exports). The free-text
  description stays prose on purpose — the CV pipeline formats it.
- **Redesigned the experience editor and kept the list in view**:
  opening an entry now scrolls the rail so the selected card stays
  visible; the form itself gets a next-gen layout — icon kind pills,
  an inline display-style title and organization line, a grouped
  "period & setup" panel (dates, ongoing toggle, hours, on-site
  policy), sectioned labels and skill rows as individual elevated
  chips. All controls and behavior are unchanged. The form body now
  uses the pane's width (max-w-4xl) and on wide workspaces the
  description editor and bullets sit side-by-side (container query —
  chat-dock safe); the duplicated skills header is gone. The period
  panel stacks into two labeled columns (ongoing/start/end and
  hours/on-site) and the sticky Cancel/Save footer reserves the
  bottom-right corner so the floating chat bubble no longer covers
  the Save button.
- **Experience workspace shows all entries in a full-width grid when
  no entry is open**: closing the editor (or just landing on the
  page) lays the entry cards out in a responsive multi-column grid
  across the whole workspace instead of a narrow rail beside an
  empty "Nothing selected" pane — opening an entry brings back the
  master-detail split with the editor.

- **Experience (and Education) workspaces give the item list more
  room**: the master-detail split now uses the wide rail (up to
  ~400px for navigating existing entries) instead of the default
  260–340px — the editor form stays capped and centered, so the
  reclaimed space comes out of its dead whitespace.
- **Experience workspace: skills move to their own tab and entry
  cards shrink**: the skill-level estimates panel (with the
  auto-apply status) now lives under a dedicated Entries / Skills
  tab switch instead of sitting above the entry list, and cards are
  more compact — tighter padding, smaller icon, descriptions clamped
  to one line (full text on hover) and at most three skill chips.

- **Experience workspace: skills move to their own tab and entry
  cards shrink**: the skill-level estimates panel (with the
  auto-apply status) now lives under a dedicated Entries / Skills
  tab switch instead of sitting above the entry list, and cards are
  more compact — tighter padding, smaller icon, descriptions clamped
  to one line (full text on hover) and at most three skill chips.

- **The mock AI provider is now opt-in** (was auto-provisioned in
  dev): set `MOCK_AI=1` or start the dev group with
  `./scripts/run-dev.sh --mock-ai` to enable the built-in offline mock.
  Without it, dev AI endpoints answer 503 until a real provider is
  configured in Settings → AI Configuration — and already-seeded mock
  rows in older dev databases are invisible to task resolution.
  Production still blocks the mock provider entirely.
- **Rankings and job page show all scores together**: the score ring
  (now labeled "match" — the blended 0.6·fit + 0.4·AI score) sits
  beside a compact fit / AI / your-score stat cluster on both the
  Rankings rows and the job detail score card, with the sidebar logo
  navigating back to the dashboard. A shared "How scores work" ⓘ
  popover (Rankings header + job page score card) explains the score
  layers, the blend and the neutral-dimension rule.

### Removed
- **The non-streaming chat API is gone** (plan 98 cleanup — nothing
  consumed it): `POST /chat/sessions/{id}/messages`, `/chat/messages/{id}/edit`
  and `/chat/messages/{id}/regenerate` no longer accept `?stream=false`
  or return JSON message pairs — they are SSE-only (the web app always
  streamed). The dead sync machinery behind it is deleted
  (`ChatService.send_message`/`finish_turn` + builder/interview sync
  turn drains, `chatbot.chat_reply`); aborted or failing turns surface
  in-stream (`flow_failed`/`error` events) instead of HTTP errors.

## [v0.10.0] - 2026-09-16

### Changed
- **CV Studio panes follow the available width too**: the CV builder and
  template editor panes now switch their layout by the space they actually
  get (container query) instead of the window width — beside the chat
  sidepanel the builder swaps to its List/Editor-style pane switcher and
  the template editor keeps a sane settings/preview split instead of
  crushing the panes.
- **Catalog → Profile-style layout (plan 96)**: the job-catalog tree now
  uses the same two-pane section shell as the Profile page — job families
  sit in a left rail (with job counts) beside search and results, instead
  of a full-width list pushing the jobs down. Sub-families drill in as
  chips, and the whole page adapts to the space it actually gets: chips
  when narrow or beside the chat sidepanel, rail when wide.

### Fixed
- **Fixed the UI breaking on narrow windows with the chat sidepanel
  open** (plan 95): the Settings/Profile section rails no longer
  truncate their labels ("AI C…", "Ba…") when the sidepanel squeezes
  the page — the rails now respond to the space they actually get
  (assistant-ui `SettingsShell` container-query modes: wrapping chip
  row when narrow, classic rail when wide). The chat sidepanel itself
  never pushes the page below a usable width on wide screens, and on
  small screens it opens as a full-screen chat instead of collapsing
  the page to zero width. The Experience/Education/Interview
  workspaces switch their list/editor panes by available width too,
  so the editor is no longer crushed beside the sidepanel.
- **Fixed** the Linux `.deb` failing to start on newer distros (Ubuntu
  24.04 / Mint 22+): the package accidentally shipped the build host's
  GLib/GTK stack, which hijacked the system's newer libraries at startup
  ("undefined symbol: g_once_init_enter_pointer" /
  "webkit_get_major_version"). The `.deb` now uses the system GTK/WebKit
  libraries it always declared as dependencies; the AppImage keeps its
  self-contained stack.
- **Fixed** the CV polish review crashing when the PDF engine printed the
  document but its page count came back unreadable — the review now falls
  back to lint-only facts (the count stays `unverified`) instead of erroring
  the run.

## [v0.9.0] - 2026-09-16

### Added
- **Auto-generated chat titles (plan 93)**: a chat session's title is now
  generated from your first message by a small fast AI task (assignable in
  Settings → AI Configuration); when no AI model is configured it falls
  back to the first line of your message — sessions never sit untitled as
  "New chat".
- **Fresh chat on open (plan 93)**: opening the chat page, bubble or dock
  now starts a clean composer immediately — sessions are only created when
  you actually send the first message, and empty sessions no longer appear
  in the history list.
- **Sunken workspace panes (plan 90)**: the builder's inspector is now a
  slightly darker tray, so the section cards, context groups and inputs
  inside it visibly float instead of blending into the pane — a
  three-step elevation ladder (tray → surface → raised) using the
  existing theme tokens, in both light and dark themes.
- **Context panel at a glance (plan 89)**: the builder's Context tab now
  opens with a coverage summary ("N / M items on the CV"), every group
  header shows how many of its items are included (accent-highlighted
  when the whole group is on), and empty groups say "Nothing recorded
  yet" without needing to expand. The include-all header control is now
  a proper tri-state checkbox.
- **Segmented inspector tabs (plan 88)**: the builder's inspector
  switcher is now a pill-style segmented control with icons and a
  sliding thumb (arrow keys work, reduced-motion safe) instead of a
  dropdown menu — all three tabs (Context, Design, Sections) are visible
  at a glance and one click away.
- **Lint report in the ATS chip (plan 87)**: clicking the ATS score chip
  in the builder toolbar now opens the full lint report (score,
  pass/warn/fail summary and every check) as a popover — the Lint tab is
  gone and the inspector is down to three workspaces: Context, Design,
  Sections.
- **AI actions moved to the toolbar (plan 86)**: the builder's AI tab is
  gone — the one-click writing actions (Improve summary, Tighten text,
  Find gaps, Translate, Tailor to posting) now sit next to the "Ask AI"
  button as an always-reachable menu, with tone/length presets beside
  them. Cover letters get a dedicated "Draft with AI" toolbar button.
  The copilot's critique card now appears over the preview it critiques
  (dismissible), and Duplicate CV/letter moved into the Versions panel.
  The inspector is down to four tabs: Context, Design, Sections, Lint.
- **One Design tab (plan 85)**: the CV builder inspector's split
  Design/Template tabs are merged into a single Design tab — template
  choice (picker, Browse…, Customize), style tokens + page size, profile
  photo and the printed-copy check now live on one scroll with a pinned
  Apply/Reset bar, instead of two backwards-named tabs.
- **Sections panel redesign (plan 84)**: CV Studio section cards are
  rebuilt — every card shows a config summary line ("Work Experience ·
  List · Jan 2025 · max 10") at a glance, titles no longer truncate
  (all section titles rename in place now), and the actions moved from
  hover-only buttons to an always-visible menu (move / duplicate /
  remove) with keyboard reorder on the drag handle (↑/↓). Sidebar
  template groups got real headers with a compact "+" per area instead
  of the triplicated full-width "Add section" buttons.
- **Hide sections without deleting (plan 84)**: each section card has an
  eye toggle — hidden sections stay configured in the builder but drop
  out of the preview, the printed PDF and every export (PDF/DOCX/MD/ATS
  text), and the lint stays consistent with what is rendered. Toggle it
  back on anytime; duplicates always start visible.
- **The CV copilot can see templates now (plan 83)**: ask it to "switch to
  a more modern template" and it renders first-page previews of the
  current template plus up to three candidates and judges them visually
  (density, whitespace, typography) — capability-detected, degrading to
  metadata-only advice without the print engine. The chat shows you the
  same previews as clickable thumbnails during the turn and keeps them in
  the message history. Previews are served from a content-hash cache
  (`GET /cv/templates/{id}/preview.png`, 503 without the engine).
- **Chat-proposed CV variants (plan 82A)**: ask the chatbot to "generate
  variants for my projects" and it proposes a single review card (refs
  copied verbatim from your profile digests, at most 10 items) — approving
  it creates the synthesized variants **active** in the CV Synth Library
  (the card approval is the review; the previous variant in the slot
  retires). Up to 5 items draft inline, more ride the background queue
  (the completion notification announces the active variants). Card
  resolution is terminal before drafting: a failure leaves an approved
  card with the error recorded, never a retryable card that would
  duplicate drafts.
- **Chat proposals can link skills, achievements and links (plan 82B)**:
  experience-item suggestions now understand the child collections the
  forms already support — skill links (keys copied from your skills
  digest), achievements and links — with replace semantics on updates
  documented for the model.
- **Links on work experience & projects**: experience items now support
  up to 10 attachable links (label + URL + kind: GitHub / LinkedIn /
  demo / web) with scheme validation — the experience editor gains a
  links repeater (and no longer silently wipes links that arrived via
  chat proposals or intake when you edit an item), the CV template
  editor gains a per-items-block "Show links" toggle (off by default —
  when on, up to three links render print-first under the item), and
  proposal cards show links as clean URL chips.
- **Web tools for the AI chat (plan 80)**: pasted links are now read and
  reasoned about. A GitHub URL produces a repo lookup (metadata + README
  via the GitHub REST API), any other link is fetched, reduced to readable
  text and summarized — JS-heavy pages fall back to the plain fetch when
  no Chromium engine is installed. A user-hosted SearXNG instance can now
  back live web search: set the URL (plus optional GitHub API token) under
  Settings → AI ("Web tools" card via `PUT /ai/web`); searches degrade
  gracefully when it is unconfigured or unreachable. All fetched content
  is SSRF-guarded, size-capped and treated strictly as reference data.
- **CV Studio power pack, slice 1 — template capabilities (plan 79.1)**:
  grouped skills now render as true category sections with subheadings
  (the "Grouped" option previously fell back to plain chips), sections can
  carry small heading icons (per-block `icon` override or `""` to clear,
  toggled by a new `show_heading_icons` token), the profile photo gains an
  "arch" shape, the header name can split into two tones
  (`name_style: "accent_surname"`, with a readable lighter tint inside
  accent bands), the main/dashboard column can flow in two newspaper
  columns (`main_columns` / `sidebar_columns`), and two bundled OFL font
  stacks ("Embedded Sans" = Inter, "Embedded Serif" = Source Serif 4) ship
  inline — zero network, license text included. All capabilities are
  additive and default-stable: existing templates render byte-identically,
  and the designer/copilot vocabulary learned every new token.
- **Template gallery gets filters, comparison and your-data previews**
  (plan 79.2): filter the picker by two-column/single layout, one-page
  budget or ATS safety; select up to two templates and open a
  side-by-side comparison rendered against **your own CV's resolved
  data** (with a fits/over-budget page chip per side — an empty profile
  gracefully falls back to the deterministic sample); a new
  `set_block_area` builder op swaps any section between the columns
  (single-column templates ignore it), exposed to the copilot as well;
  previews of photo-enabled templates pair with a neutral placeholder
  portrait, and bank previews now sell the photo layout.
- **One-click matching cover letters from the builder** (plan 79.3):
  CVs with an attached posting get a "Matching cover letter" action in the
  Download menu — it creates the letter document bound to that posting,
  inheriting the CV's template (accent/typography/design tokens carry
  over automatically through the shared pipeline) plus its context
  selection and language, and lands you in the letter editor. Hidden for
  letters themselves and when no posting is attached.
- **Power pack slice 4 — print extras** (plan 79.4): templates can switch
  on a running page-2+ footer (`running_footer: "name" | "numbers"`)
  rendered through `@page` margin boxes — real `p/N` page numbers reach
  the printed PDF (engine-verified; degraded engines simply omit them);
  a new `qr` block kind renders the first matching profile link
  (web/GitHub/LinkedIn, scheme-allowlisted) as an inline SVG QR panel —
  deterministic, CSP-safe, hidden when no link matches; default section
  titles localize per CV language (English/Greek/German built in,
  English fallback); admins get `GET /cv/templates/stats` with anonymous
  export totals per template derived from the immutable version rows
  (no new telemetry pipeline). The Coral Banner template adopts the new
  arch photo shape and the token editor drops a duplicated control.
- **Power pack slice 5 — bank refresh + version history (plan 79.5)**:
  the template bank adopts the new capabilities — "Navy Sidebar" gains
  heading glyphs and a running "Name — CV" footer (suppressed on page 1
  where the header already carries it), "Teal Sidebar" gains glyphs,
  "Modern Two-Column" groups skills by category, "Coral Banner" upgrades
  to the arch photo with a two-tone accent surname, and "Charcoal &
  Amber" adds heading glyphs, the accent surname and a scannable QR
  panel for the portfolio link in its sidebar. Every refreshed layout
  lints clean and prints within its page budget (engine-verified). The
  template editor also gains a **Version history** panel: all version
  rows of a template key plus a deterministic v(n−1)→v(n) diff (token
  path changes and block add/remove/props) via new
  `GET /cv/templates/{id}/versions` and `/diff` endpoints — no images,
  so it works identically with or without a PDF engine.
- **New CV templates inspired by magazine-style layouts**: "Coral Banner"
  (warm coral header band with a circular photo, soft gray sidebar with
  profile, skill bars and CEFR languages) and "Charcoal & Amber" (dark
  charcoal sidebar holding the photo, contact, education and skill bars
  with amber accents over a timeline main column). Both are full
  two-column sidebar templates using areas, timeline items, icons and
  the new `header_style: "band"` token (also editable in the Design
  Token editor and shipped as the two new `coral_banner` / `amber_charcoal`
  themes). Bank previews pair with any profile photo the user attaches.
- **One chat: CVs as references, builder on demand** (plan 78): the
  chatbot is one surface everywhere. Attach a CV (or cover letter) to any
  message — the composer suggests the CV you have open in Studio, the
  paperclip popover attaches any document — and the answer is grounded in
  it (plain-text reference of the current state; reading never creates
  versions). Reply and user message carry deep-link chips. Asking for an
  actual edit ("rewrite the summary") while a CV is attached hands that
  single turn to the builder copilot — in the same session, no re-routing;
  questions stay normal chat. Attachments are per-message (max 2),
  validated for ownership; follow-ups without their own attachment keep
  the grounding as an "attached earlier" reference; edit/regenerate
  preserve attachments. CV Studio's "Ask AI" now opens the normal chat
  with the CV attached instead of silently converting the session into a
  copilot (existing bound sessions keep working). Fixes along the way:
  a failed builder operation could expire shared ORM instances mid-turn
  (greenlet crash) and roll back the just-typed user message — both now
  handled (instances revived, the user message is durable before any
  operation runs).
- **Profile editing through the chatbot, reviewed on HITL cards**: ask the
  chatbot to add a project, end an internship, set a language level or
  delete a certification and the change lands as a proposal card right in
  the chat that you approve or reject — never auto-applied. Each card
  shows a field-level before/after diff (long texts as a proper line
  diff), destructive changes require an explicit confirm step, and
  resolution is idempotent. Approving re-validates against current data:
  changed data turns the card into a "changed since proposed" review
  state, deleted data expires it. Applying goes through the same services
  the profile forms use, so validation rules are identical everywhere.
  The chatbot grounds every edit in read-only profile digests (real ids
  only — nothing is invented), ambiguous requests get a clarifying
  question instead of a proposal, at most 5 cards per turn (excess ops
  are reported as dropped), and cards survive session deletion with a
  14-day TTL, swept daily by the scheduler. Cards render on every chat
  surface (bubble, docked, page), stay in sync across them, and the
  Profile sidebar entry shows a count badge while cards await review
  (`GET /me/profile-proposals` + approve/reject/dismiss endpoints).
- **Your name is editable — and imported**: the Basics card gains a
  "Full name" field (it mirrors the account display name that the CV
  header shows), and CV intake applies the extracted name like every
  other basics field — a name that differs from the account's shows up
  on the review screen as a Keep-or-Replace conflict.
- **Activate from the edit form**: editing a draft variant (library or
  builder) shows a "Use it" activation row in the form itself, next to
  the tree's inline Activate.
- **Kept polish variants activate themselves**: when the agentic polish
  loop's review keeps a grounded variant, its library row becomes
  active and is starred on the CV immediately (it was already accepted
  into the CV) — no orphan drafts from successful polish runs.
- **Draft variants are visible in the builder's context tree**: CV Studio
  now nests draft variants (amber "draft" badge) under their source
  items right next to the active ones, with an inline Activate button —
  previously only active variants appeared, so variants generated by AI
  runs or the library seemed to vanish from the builder. Archived
  variants stay out of the tree; the library remains the full list.
- **Linked items surface as chips in the variant library**: the synth
  library (`/cv/synth`) resolves each variant's source refs into real
  item names — accent chips on the group header and a "Based on" chip
  row on every variant (falling back to the source-type + id slice when
  an item no longer resolves, e.g. orphaned sources). The VariantEditor
  shows the same resolution: readonly named chips in edit mode, and
  removable selected-item chips above the picker when creating
  (removing a chip also unchecks the item).
- **AI-generated CVs name themselves**: the section planner now also
  proposes the CV's title — the target role when one exists ("CV — ICU
  Nurse"), otherwise the profile's strongest angle — shown in the CV
  Studio list and the builder; sanitized through the rich-text gate with
  the deterministic "CV — {posting}" fallback when planning fails.
- **Rich text in the variant editor**: writing or editing a synthesized
  variant's description now uses the visual editor (bold, italic, links)
  instead of a plain textarea.
- **Rich text in CV prose (bold, italic, links)**: experience, education,
  project descriptions, achievements, summaries and custom-text sections
  now support a bounded markdown subset — `**bold**`, `*italic*`,
  `[text](url)` and line breaks — rendered consistently in the HTML/PDF
  preview, DOCX and markdown exports (ATS text strips the markup). The
  visual editor (library `RichTextEditor`, toolbar limited to the
  supported subset) replaces the plain textareas in the experience and
  education workspaces, cover-letter paragraphs and the builder's
  custom-text sections. A single normalization gate strips everything
  else (headings, lists, images, raw HTML, unsafe links) from every
  write path — user input and AI output alike — and the AI drafter is
  instructed to use the subset sparingly for emphasis and links.
- **AI runs panel surfaces run warnings**: generation/polish runs show a
  warning badge and, expanded, the full warnings list (plan fallbacks,
  skipped variant groundings, sections that kept profile text, rejected
  polish ops context) — previously this data was persisted but invisible.
- **CV import now fills your basic profile details**: headline, email,
  phone, city, country, birth year (only when explicitly stated) and
  links are extracted alongside everything else and land field by
  field on the review screen. Where your profile already holds a
  different value, the row shows your current value with an explicit
  Keep / Replace choice — nothing is overwritten silently; matching
  values and already-saved links are marked as such, and the import
  report lists what was kept.
- **Hidden in-development pages with a developer menu**: Postings,
  Autopilot, Interviews and Growth are removed from the sidebar
  (deep links still work). A hidden trigger at the bottom of the
  sidebar unlocks dev mode — 5 taps within 2 seconds — and its popover
  lists the in-progress pages for one-click access; "Lock again"
  hides them once more. The unlock persists across reloads via
  `localStorage`.

### Changed
- **The chat continues after you resolve your cards**: once the last
  pending proposal card of a session is approved or rejected, the
  assistant follows up automatically — from an honest, visible synthetic
  user message ("(resolved card: … — approved)") run through the normal
  chat turn, so the transcript explains itself and the chatbot can
  confirm what changed. Guards: at most one follow-up per resolution
  burst (never chains), fires only for the session you are actually
  looking at, and cross-surface double-sends are impossible by a
  store-level guard.
- **Cleaner HITL create cards**: proposal cards for new items (e.g. "Add
  project X" turns) now render a proper item summary instead of a
  before→after diff — empty fields ("Organization —", "End date —") are
  skipped, fields render as tidy label/value rows and long descriptions
  as plain prose instead of red/green line diffs. Update and delete
  cards keep the true field diff (library `chat-hitl` create-mode).
- **Richer bank templates (spec version 3)**: "Modern Two-Column",
  "Compact One-Page", "Academic" and "Student First" gain certifications
  sections, skill levels and CEFR language bands; "Navy Sidebar" and
  "Teal Sidebar" upgrade to explicit `area` marks with photo support,
  skill bars and certifications in the sidebar. The renderer now keeps
  header text, contact links and skill bars legible inside dark sidebar
  columns (currentColor contrast) and wraps long contact links within
  the narrow column instead of overflowing onto the page.
- **Robustness-first polish runs**: the generation loop's safety cap
  rises from 3 to 6 review→fix rounds (pending judgements still extend
  by one) and each round may apply up to 8 builder ops instead of 6 —
  the loop keeps densifying/compacting/redesigning until the CV fits
  its budget, so token spend stops being the limiting criterion. A
  two-round stale-stop ends the loop early only when the applier keeps
  rejecting everything (recorded in the trace), so dead sub-runs don't
  burn six reviews for nothing.
- **Generation densifies before it cuts**: the polish loop's fix
  vocabulary now densifies first — over-budget or cramped builds get an
  `update_design` compacting pass (use the design tokens: base size,
  spacing scale, section/item gaps, sidebar width) before any content
  is trimmed, and the reviewer is taught the size vocabulary and bounds.
  Sidebar content that clips argues for a wider sidebar or tighter type
  — the section never gets dropped to save space; a run can therefore
  land compact and information-rich without losing content.
- **Generations auto-star the variants they used**: when an AI generation
  grounds synthesized variants into the draft (gap variants), finalize
  activates those rows and stars them on the new CV (`synth_starred`
  shows in the run trace) — regenerations and "prefer" tailoring now
  reuse the same variant text instead of re-grounding from raw profile
  text. The polish loop's kept variants are starred the same way.
- **Variants are starred per item — the global "prefer synthesized" toggle is
  gone.** A variant now applies to a CV exactly when it is starred
  (`context.synth_pins`) as the default for that item, and starred by
  its item being selected in the context tree. Nothing else gates it,
  so earlier active-but-unapplied variants work everywhere. Applies
  across builder, generate flow and the copilot (the `cv_synth_enable`
  tool and `synth_mode` are removed; dead/foreign-language pins fall
  through to verbatim profile text; the lint hint now suggests starring
  an unpinned variant instead of enabling a mode).
- **Typographic fit vocabulary widens**: the reviewer is taught
  `line_height` (1.0–2.0) and told font_stack + heading tokens are look
  levers, not fit levers — the densification vocabulary stays explicit
  and bounded.
- **Sidebar regrouped into clearer sections**: Dashboard stands alone,
  then *Job hunt* (Chat, Catalog, Rankings, Postings, Autopilot,
  Interviews), *Prepare* (Growth, CV Studio), and *Account* (Profile,
  Settings) — moving Growth and CV Studio out of the undifferentiated
  job-hunt block.
- **Generation lands in the builder automatically**: when an AI
  generation finishes, the flow opens the builder directly (with the
  copilot docked) instead of showing an intermediate "Open the builder"
  step — including runs that applied or proposed synthesized variants;
  the variant info surfaces in the builder and the synth library.
- **AI template redesign is now area-aware and escalates**: the template
  designer understands layout areas (it assigns compact sections to the
  sidebar and narrative ones to main, with layout↔area consistency
  normalization), the polish loop's structural escape hatch first tries
  a modified copy of the current template before drafting from scratch
  (modified → fresh ladder, one extra review iteration while a judgement
  is pending), and template picking renders candidate page thumbnails so
  the AI ranks the actual look when the PDF engine is present.
- **AI runs and Notes consolidated into one toolbar entry**: the separate
  "Notes" button is gone — when the CV carries an AI polish trace, its
  full review log (request, per-iteration issues/ops/coverage) renders at
  the top of the AI runs panel; the toolbar button badges "· Notes" so
  the trace is discoverable without a second control.
- **Profile experience summary is kind-split with a workspace button**:
  the Experience section on the profile page now groups its entries under
  labelled sub-sections (Jobs, Internships, Freelance, Projects,
  Volunteering — each with a count) instead of one flat latest-three list,
  and the workspace entry is a proper outline button in the card header.
- **Builder tool panel unified on the left with a picker menu**: the
  context panel (and the cover-letter brief) moved into the inspector as
  its first tab, and the six inspector areas (Context, Design, Template,
  Sections, AI, Lint) now live in a dropdown picker instead of a cramped
  tab row — the canvas gets the full center, and the docked chatbot has
  a clear home as an optional right column (open it from the toolbar's
  assistant button; the mobile pane switcher is now preview/panel only).
- **AI-generated CVs pick relevant skills only and drop skill levels**:
  the section planner is now instructed to select only the skills
  relevant to the target role (8-16) instead of listing every profile
  skill, generated skills blocks default to level-free display, and the
  run's skills intent (subset, levels off, cap) now overrides the
  template's skills props instead of being silently inherited.

### Fixed
- **Your message shows instantly when you send it** (plan 94): the user
  bubble appears in the transcript the moment you hit send, not after the
  reply finishes streaming.
- **Sidebar templates paint the full page** (plan 92): on
  sidebar-layout templates the colored side panel ran out where its
  content ended, leaving a white strip at the bottom of the page — it
  now always spans the full page height, on screen and in the printed
  PDF. Full-height side panels also drop their rounded corners.
- **Chat bubbles softened**: one-line messages no longer render as
  capsules — bubbles use the standard corner radius with the small tail
  corner, and session-list titles wrap to two lines before truncating.
- **Language CEFR bands follow the certificate, not just the self-reported
  level**: when the "Show CEFR band" toggle is on and your latest
  proficiency certificate for a language declares a higher band than the
  profile level implies (e.g. an ECPE certificate proving C2 while the
  profile says advanced → C1), the CV now shows the certificate's band
  ("English — advanced (C2)"). Upgrade-only — an older lower-band
  certificate never downgrades your claim, "native" stays untouched, and
  a certificate band fills the gap when no level is set. Applies to the
  rendered CV and every text export.
- **Starred variants that can't render now say why** (projects included):
  starring a variant whose row is still a draft — or one archived when a
  newer activation retired the slot — used to fail silently and the CV
  kept showing the original text. The builder lint now warns
  ("synth_pin_inactive") naming the item and the reason (draft /
  archived / language or posting mismatch), and the context panel shows a
  visible "pin inactive" badge on the item.
- **Chat turns no longer fail with "Expecting value: line 1 column 1"**
  (plan 82C): whitespace-only model replies now trigger the non-streaming
  fallback, a reply that arrives as plain prose gets one automatic
  non-streaming retry, and a genuine failure surfaces a clear, retryable
  message (naming the token cap when the reply was truncated) instead of a
  raw JSON parse error. The model's raw output is now recorded on the
  audit trail when a reply can't be parsed, making flaky-provider
  diagnosis possible after the fact.
- **Chat turns no longer die on "Expecting value: line 1 column 1"**:
  when a model streams zero text chunks (safety-blocked replies, or the
  answer landing outside the text parts), the structured stream used to
  fail on `json.loads("")` — it now retries once without streaming and,
  if the model still returns nothing, fails with an explicit
  "model returned no text content — please retry" message instead of a
  JSON parser error. Two GitHub links in one message also no longer
  overwrite each other's grounding, and a failed turn now still shows
  your just-sent user message in the transcript (it was persisted
  server-side all along — only the failed reply was missing).
- **Skipped suggestions now say why**: when a chat turn proposes a
  profile change that fails validation, the turn's note no longer stops
  at "N suggestion(s) skipped — the data didn't validate" — the
  per-op validation reason is persisted with the message and rendered
  right under that note (e.g. "experience_item: end is required unless
  open_ended"), so a bad model payload is diagnosable from the chat
  itself instead of only in the backend log.
- **Experience ops with loose model shapes now become cards**: models
  routinely propose skills/achievements/links as label strings
  (`skills: ["electron", …]`) or `{name: …}` dicts; those ops used to
  drop with 5 raw validation errors — chat-sourced payloads now
  normalize (`{skill_key}`, `{text}`, `{url}`) so the card renders and
  approval find-or-proposes the free-text skills. **Also fixed a latent
  async crash**: a proposal update touching an experience item's
  `skills`/`achievements` fields hit lazy relationship loads and killed
  the whole turn with a greenlet error — the diff loader now
  eager-loads both collections.
- **Cleaner update-card diffs**: the "before" side of an update card's
  `skills`/`achievements` rows no longer renders the raw SQLAlchemy
  repr (`<app.models.experience_model.ExperienceSkill object at
  0x…>`) — relationship collections serialize as payload-shaped dicts,
  and unchanged skill sets drop out of the diff entirely instead of
  showing same-content noise.
- **Proposal cards render skills/links as chips**: experience proposal
  diffs now carry scalar lists (skill keys, achievement texts, link
  urls) instead of raw payload JSON — the card body renders them as
  tidy chips via the library's parsed-detail renderer, on create and
  update cards alike, and update cards skip unchanged collections
  instead of printing identical JSON on both sides.
- **Chatbot project proposals no longer silently dropped**: when a real
  model proposed new experience items without dates (the common case for
  "add project X" turns), every card used to fail the experience-item
  date validation and the turn only reported "N suggestion(s) skipped —
  the data didn't validate". Undated creates now normalize to
  open-ended (`open_ended: true`) so the card appears for review, the
  chatbot prompt teaches the exact payload rule, and dropped ops are
  logged with their validation reason for diagnosis.
- **"Create new items" turns now ground the profile digests**: edit
  requests that name no entity kind ("create new items and update
  existing too") still pull the read-only profile digests so update ops
  get their verbatim ids, and the prompt spells out that create ops
  never need ids or a digest — the model no longer answers such turns
  with copy-paste text instead of proposal cards.
- **Session-scoped profile digest cache**: profile digests read for edit
  grounding now persist on the chat session instead of vanishing between
  turns — one keyword-bearing message ("tell me about my projects")
  primes the cache, and every later turn ("update the existing ones")
  is grounded even with zero keyword matches. Freshness is data-anchored:
  a `(count, max(updated_at))` signature over each digest's source
  tables is checked per turn, so approving a card (or any profile edit
  from any path) auto-refreshes the affected digest — no TTLs, no
  invalidation hooks. The turn trace distinguishes fresh reads from
  cached reuse, and the session API never exposes cached payloads.
- **Accurate CV page counts — the printed PDF is now the truth**: the
  polish loop, lint and copilot visual review used to count pages from
  screenshot-clipped scroll height, which ignored `@page` margins and CSS
  print fragmentation and could pass a CV that exports a page over
  budget. Every measurement now prints the document once through
  Chromium and counts the PDF's own page tree (pypdfium2) — the count is
  never clamped (a 6-page CV over a 4-image cap used to read as 4), and
  the vision critique receives the exact printed pages rasterized from
  that PDF. Lint prefers a live print of the current state over the last
  export's stamp, which aged with every edit, and the CV Studio page chip
  distinguishes measured (`2/2 pages`) from estimated
  (`~2/2 pages (unverified)`) counts. One persistent browser now serves
  exports, reviews and lint (previously one cold launch per call) and
  closes itself when idle.
- **Desktop builds ship a working PDF engine**: Linux deb/AppImage
  bundles now include the Chromium headless shell (deb gained the nss/
  alsa/gbm runtime dependencies), the Windows executable uses the
  installed Edge/Chrome via Playwright channels, and `run-dev.sh`
  bootstraps the engine for dev parity. `careerassistant enginecheck`
  (also run as a release smoke on every platform) reports engine health;
  without any engine, export still degrades to the print view and page
  counts are explicitly flagged unverified.
- Fixed the ATS lint overflow warning printing "exceed max None" —
  `RenderMetrics` now carries the real page budget.
- **Variants for every section**: gap-variant generation covers projects
  and volunteering now (plan-70's v1 trio lifted) — the planner can
  propose synthesized variants for any item source (work experience,
  projects, volunteering, education, certifications), the plan prompt
  names them explicitly (≤3 per run), and the polish loop's variant
  grounding stays source-agnostic.
- **The gate's last bypass is closed**: two more paths let an
  over-budget CV through — the routing gate read only fail-level
  *checks* (not the budget metric) and a blocking lint fact alongside
  an empty vision critique still finalized. Now `route_after_review`
  blocks whenever `pages_actual_over_budget` is set (measured or
  estimated, engine or not), and blocking lint facts always route to
  `fix` — accept-last-passed can no longer happen on a page overflow.
- **The PDF engine check lied inside the async app**: `pdf_engine_available()`
  probes Playwright with the *sync* API, which always raises inside the
  running asyncio loop — swallowed, so every gated capability silently
  degraded: live page measurement, polish vision captures, template
  thumbnails. That's why the fresh CV said "1 page" while the PDF
  export (ungated async path) measured 1.5 — and why scrolling to the
  tail only started working after the export stamped its page count.
  All async callers now attempt the render directly and catch
  `PDFEngineUnavailable`/flakiness; the capability probe is gone.
- **Over-budget builds can no longer slip past the gate**: the measured
  page-count overflow was only a warn — the LLM reviewer could
  effectively ignore it and the loop finalized ("~2/1 page" accepted).
  A measured over-budget is now a blocking, deterministic lint fail:
  the loop keeps densifying/compacting every round until the cap, and
  a capped run visibly reports the standing failure instead of a
  completed checkmark.
- **The page badge trusts measurements**: the builder toolbar now shows
  lint's measured page count (`pages_actual`) when the PDF engine has
  measured it, instead of the renderer estimate that lied for dense
  layouts — the badge and the budget over/under now match what export
  produces.
- **No more double scrollbars in the CV preview**: the preview iframe's
  inner document can never grow its own scrollbar now (`overflow:
  hidden` inside the frame + native `scrolling="no"`) — the outer zoom
  canvas is the only scroller.
- **The loop measures the REAL page count now**: the renderer's line
  estimate drifts for dense two-column layouts (studio showed "~1 page"
  while the PDF export was ~1.5) — so the polish gate accepted an
  overflowing CV. With the PDF engine present, lint measures the actual
  rendered page count live instead of trusting the estimate, so the
  over-budget fail stands and the loop keeps compaction going.
- **Grounded variants get more compact on repeat rounds**: the polish
  loop's variant grounding is a `restyle` at `short` length and now
  grounds from the CV's *current* rendered text (the applied override)
  rather than the raw profile item — each redraft tightens the previous
  one instead of re-tailoring from scratch. The copilot can also edit
  variant text directly (`cv_synth_update` — "make variant X tighter"),
  and a kept variant is active + starred, so it feeds the next run.
- **Contact details never split across lines**: CV contact items
  (email, phone, links) render one piece per line — a link that won't
  fit truncates with an ellipsis instead of breaking mid-string in both
  the icon and the plain-text header variants.
- **Every review round sees the full state**: the polish reviewer's
  prompt now carries which items lean on a synthesized variant
  (`synth_applied`) or a manual override (`override_fields`), plus the
  relevant block props (skills selection + rendering style, item
  ordering, sidebar assignment) — critique and fixes can reason about
  the actual CV state, not just page pixels and lint ids.
- **The page budget stays the budget**: an AI polish run with a 1-page
  constraint no longer "fixes" the overflow by quietly raising the
  budget to 2 — the reviewer is told (and the fix applier now
  enforces) that `max_pages` never grows; over-budget builds get
  content-trim suggestions instead, and a rejected widen shows in the
  run trace.
- **A "modern" brief actually shapes the build**: the polish reviewer
  now receives the user's emphasis notes, so asking for a modern /
  sidepanel layout can surface as a layout finding (feeding the
  template redesign ladder), and the template picker treats
  sidebar/modern/two-column wording in the notes as a real layout
  preference — sidebar candidates top the ranking instead of the
  plain single-column default.
- **Variants always land linked**: AI-generated synth variants no
  longer vanish when the model fails to echo its source citations — a
  single-source generation persists under the authoritative request
  refs (marked unverified until the citation checks out), and partial/
  out-of-allowlist citations keep only the valid subset instead of
  dropping the whole row. Variant grounding failures inside the polish
  loop also degrade to a run warning instead of crashing the run.
- **Vision review actually sees the pages now**: the screenshot path
  clipped beyond the viewport for CVs spilling past one page ("Clipped
  area is either empty or outside the resulting image") — every
  multi-page review silently degraded to lint-only facts. The capture
  now spans the full document.
- **Bullets-only rewrites are no longer dropped**: a draft that lands as
  achievement bullets (no paragraph text) counted as empty and the
  section silently fell back to the unformatted profile text — the
  "rewrite anything needed" ask appeared ignored. Bullets now count as
  usable content, and when a section still falls back the run's
  warnings name the exact reason (visible in the AI runs panel).
- **An About section can be generated**: asking for an "about"/profile
  narrative in the emphasis notes makes the planner add an About
  section, drafted as a first-person paragraph into a custom-text block.
- **AI template pick now honors the emphasis notes**: the generate
  modal's "what should this CV emphasize" text reaches the template
  ranking prompt (previously it was dropped — the pick ranked on
  metadata alone and the sidebar+ATS baseline always crowned the same
  template); the ranking is also instructed to weigh the emphasis and
  target role when reordering.
- **CV import no longer duplicates certifications**: re-intaking the same
  CV created a second copy of every certification (the renderer then
  printed each pair twice); the intake apply now dedupes on name +
  issuer, case-insensitive, reporting skipped duplicates like experience
  items already do.
- **Section-order lint is area-aware**: sidebar layouts render the
  sidebar column before/after the main flow — the lint now compares
  against that reading order instead of failing every sidebar template
  whose sidebar blocks aren't stored at the edges.
- **Experience workspace no longer crashes on startless projects**: a
  project saved without a start date crashed the whole `/profile/experience`
  page on render (the period line assumed `start` is always set — the
  backend deliberately allows null starts for projects). The list now
  renders an empty period segment instead.
- **CV import no longer duplicates certifications**: re-intaking the same
  CV created a second copy of every certification (the renderer then
  printed each pair twice); the intake apply now dedupes on name +
  issuer, case-insensitive, reporting skipped duplicates like experience
  items already do.
  fallbacks, rejected ops, degraded subsystems) reach stderr in every
  launch mode — uvicorn only configured its own loggers and the desktop
  shell none, so AI-flow failures could vanish silently.
- **CV Builder chat no longer produces untitled sections**: sections added
  by the assistant now get the block registry's defaults (e.g. "Skills")
  instead of an empty title, and the Sections panel falls back to the
  translated block name instead of showing a raw `templateEditor…` key.
- **Profile page navigation no longer jumps around**: the section rail
  sticks flush under the app header and, being taller than short
  viewports with its 15 sections, scrolls internally instead of
  pushing its bottom items below the fold; switching tabs scrolls the
  content pane back to top, so every tab starts in the same place.
  The Settings page nav gets the same treatment.
- **Startless projects no longer crash the profile Experience tab**: the
  summary card sliced an absent start date; entries without dates now
  render a "no dates" badge instead of a blank page.
- **Adding a project without dates no longer breaks the app**: projects
  are the one experience kind allowed to omit a start date, but the
  career-stage heuristic, profile snapshot and skill derivation still
  assumed it was set — crashing `/me/bootstrap` (and with it the whole
  dashboard) with a 500. Startless items now contribute no evidence
  window instead of crashing.
- **CI checks are honest again on `main`**: a fresh SQLite database
  migrates cleanly through the whole chain, the AI type-gate (mypy)
  is green across `app/ai`, and the E2E smoke can run against both a
  repo checkout (venv) and a CI environment (system python). Desktop
  checkpoints live in their own `checkpoints.db` so live AI runs no
  longer deadlock the app database under WAL.

## [v0.8.3] - 2026-09-12

### Fixed
- **Linux packages run on older distros**: the bundled
  Linux libraries were built on glibc 2.38+ (Ubuntu 24.04) and refused to
  load on Ubuntu 22.04 / Debian 12 (and older) with
  `libm.so.6: version 'GLIBC_2.38' not found`. Linux packaging and CI
  packaging now build on Ubuntu 22.04, like study-assistant.
- **GPU-less machines get WebKit in software rendering**: if EGL can't
  initialize on the default display (VMs, no-GPU machines), the desktop
  shell falls back to software rendering, then to browser mode — instead
  of showing a dead window. Forced GPU via `CA_WEBKIT_GPU=1`.
- **pygobject pinned to the girepository-1.0 era** (`<3.51`): 3.58 only
  builds against girepository-2.0, absent from the glibc-2.35-compat
  runner.

## [v0.8.1] - 2026-09-12

### Fixed
- **Desktop installs migrate cleanly again (v0.8.1)**: two database
- **Desktop installs migrate cleanly again (v0.8.1)**: two database
  migrations assumed Postgres dialect and crashed a fresh desktop profile
  (SQLite) mid-setup — the CV-document cascade update and the optional
  project start date now go through the SQLite-safe batch mode, plus a
  regression test that migrates a fresh SQLite file all the way to head.

## [v0.8.0] - 2026-09-12

### Changed
- **The floating chat bubble is now opt-in (plan 75)**: the always-on
  launcher button is gone. The docked chat panel is the default chat
  surface; the compact popup bubble appears — and stays — only after
  you pick the popup view (your choice is remembered). The docked panel
  also gained a proper close button that hands off to the popup.
- **No more login wall (transitory)**: the app now runs in single-user mode —
  it never asks to register or sign in; a single default user (admin) is
  created automatically on first use and used for everything. Desktop mode
  works out of the box on a fresh database. Self-hosters who want the classic
  multi-user flow can set `SINGLE_USER_MODE=false` in `.env` to restore the
  JWT login; presented tokens stay valid in both modes.

### Added
- **Test watchdog**: the backend test suite now runs under `pytest-timeout`
  (120s per test) so a hung test fails with a stack dump instead of freezing
  the session.
- **Projects don't need dates anymore**: project entries in your experience
  (and projects parsed from an imported CV) can now have no start date —
  only jobs, internships, freelance and volunteering still require one.
  Undated projects sort last within their section. The CV import agent's
  guidance updated so it leaves dates empty instead of guessing.
- **Write synthesized variants yourself (plan 72)**: variants are no
  longer AI-only — write them from the variant library ("Add variant")
  or directly from the CV Studio context panel (the "+" next to the
  Improve-with-AI wand) with a description, bullet points, a variant
  key, a language and an optional posting scope. Creating is immediate:
  the variant goes live and applies to matching CVs.
- **The context panel is now a synth tree**: variants appear under
  every source they touch (cross-listed, with referenced-item chips,
  stale/"source gone" badges) and their status toggles inline — with a
  clear hint that activating replaces the active variant for the same
  items.
- **Custom highlights section**: the add-section picker gained a
  "Custom highlights" card that renders your synthesized variants as
  their own section — limited to chosen variants, with the items each
  entry is based on printed as small chips (toggleable). Exports
  (markdown, ATS text, DOCX) and the lint report honor it.
- **Reorder items inside a section** (plan 72): each experience/…
  section's config gained a "Reorder items" disclosure with drag
  handles and up/down buttons — your order decides what survives the
  "max items" truncation and is remembered per CV.
- **Template customization moves into CV Studio (plan 71)**: the CV builder
  gained a **Template tab** with the full design-token editor — typography
  (line height, spacing scale), colors, headings, section/page spacing,
  sidebar layout and paddings — applying through the same audited path the
  AI copilot uses (bank templates are customized to your own copy
  automatically). Page size is now editable from the builder.
- **Per-section container styling** (background, border, radius, padding)
  is configurable in the builder's section editor, and block options are
  consistent between the builder and the template editor (experience kind
  filters, proficiency-certificate hiding, CEFR bands, header contact
  links/location).
- **Visual review surfaces**: the copilot's structured page critique now
  renders in the AI tab with one-click "apply suggested fixes", and the
  Template tab accepts printed-page photos (PNG/JPEG) for a vision review
  of your printed CV — degrading gracefully to lint-only when no vision
  model is configured.
- **Assessment templates can be AI-drafted** ("Draft with AI" in the test
  library — review-first, saved as a private template), and job
  enrichment proposals are reviewable in Settings → Taxonomy → Enrichment
  (apply/discard per proposal).
- **Generate-with-AI dialog now matches what it shows**: it stays compact
  while you fill the preferences (and while the job runs before the first
  preview pages commit), then widens the moment the live draft preview
  renders. On small screens the dialog always fills the full screen.
- **Generated CVs split experience by category (plan 70)**: one-shot
  generation now emits separate **Work Experience** (jobs, internships,
  freelance), **Projects** and **Volunteering** sections instead of
  merging everything into one Experience list. Profile experience items
  resolve as three distinct context sources, so the generate modal offers
  the three toggles independently and the AI plans them as separate
  sections.
- **Per-area template styling (plan 70)**: templates gained
  `main_padding_mm` / `sidebar_padding_mm` design tokens. Sidebar-layout
  bank templates now use a zero page margin with per-area paddings so the
  colored column runs full-bleed and spacing is owned per area; the
  template editor exposes both controls for sidebar layouts. Items
  sections also gained an optional kind filter (Jobs / Internships /
  Freelance) in the builder's section editor.
- **Synth-aware CV generation (plan 69.1)**: "Generate with AI" now reuses
  your synthesized variant library — with the CV context set to prefer
  synthesized items, matching active variants (posting-scoped first) replace
  the profile text **before** the AI drafts, and the run result records which
  variants were applied (`synth_applied` trace on the run and the compiled
  version). Off mode is unchanged (byte-compat).
- **Synth-aware CV generation (plan 69.2)**: when the AI planner judges a
  posting demands emphasis a profile item cannot show from its text, it can
  propose gap variants (≤3 per run) — they are grounded as **draft** rows in
  your variant library (cited to the source item, run-audited) and the fresh
  CV is drafted on their tailored text; pending variants are listed in the
  run result (`synth_proposed`) for review in the library.
- **Synth-aware CV generation UI (plan 69.3/69.4)**: the "Generate with AI"
  modal grew a "Prefer synthesized items" option with a live pre-run hint
  ("N of your synthesized variants will replace their profile text in this
  CV"), and after a generation that reused and/or created variants a review
  screen shows exactly what the library contributed before the builder
  opens (review-variants deep link included). Read-only
  `POST /cv/synth/preview` backs the hint.
- **Fixed: editing a self-rated skill's level no longer deletes every
  other self-rated skill.** The slider saved a single-item payload and
  the skills PUT replaces the caller's self-report rows — each drag
  silently dropped the rest; saving now always spans the full
  self-report set (regression-tested).
- **Skills can be deleted for good** (`DELETE /me/skills/{id}`,
  migration 0031's `user_skills.hidden` tombstone): every source now
  shows a delete action on /profile#skills (self-report rows already
  had one). A deleted skill is hidden from every surface, is excluded
  from scoring, and derivation never re-creates it — re-adding it via
  the search makes a fresh editable rating.
- **Skill level ownership (plan 68)**: experience skills now accept an
  optional claimed level (1–10) in the editor, and derivation treats
  claims as calibration — a claim within ±2 of the months-curve
  confirms it (confidence +0.2), a larger gap records an explicit
  conflict with the claimed level and never silently overrides. On the
  Skills page, imported (experience/document) rows gained a
  derivation tooltip ("≈ level X from N months of evidence") and an
  **edit** action that converts the imported estimate back into your
  own editable rating, plus a **disable** opt-out (`derive_enabled`
  toggle, migration 0030) that freezes the estimate — derivation
  neither updates nor re-creates the row until re-enabled. The skills
  list is now flat (all sources together in level order, badge +
  per-row actions only), and the add-skill combobox is a compact
  right-aligned popover under the list. Role labels now show their
  evidence impact (primary 1.0× / secondary 0.6× / exposure 0.3×).
  The experience page's "Apply to my skills" button is gone:
  estimates apply automatically after every entry change and the
  panel is now a summary-only readout. **Disabled skill estimates are
  excluded everywhere downstream** — CV Studio context, the fit
  engine, fit/posting coverage, gaps, and all LLM scoring surfaces
  (cover-letter brief, CV suggestions) treat an opted-out skill as
  unclaimed;   assessment/micro-run writes also never touch a frozen
  row (flagged as a conflict), and re-saving a disabled row on the
  Skills page re-enables it. The ±2 review-first guard now protects
  only self-owned rows: machine-sourced estimates (document, CV
  parse, experience derivation) always follow the fresh curve, so
  stale rows no longer diverge from the estimate panel.
- **Generate-progress preview takes the full column height**: the
  modal's right pane is a fixed full-height scroll surface for the A4
  draft (was a shrunken aspect-ratio box), and no placeholder box
  renders before the first pages commit — the preview appears only
  once the draft is ready.
- **Per-item skills selection end-to-end + per-round include/omit
  assessment**: the generation plan may now pick a relevance subset of
  skills (not always "all profile skills") — the chosen ids ride the
  skills block (`props.selected`) and the renderer lists only those
  (with the page-cost estimate honoring the subset). The polish loop's
  coverage issue now suggests a concrete `set_context` op — the current
  selection + the uncovered items — instead of a generic `max_items`
  nudge, so each round can actually include/omit items.
- **Instant "Generate" submit** — the AI template pick moved into the
  background run (contract: `CvGenerateRequest.template_pick`): the
  modal no longer awaits the suggestion call on the request path
  (~40 s + with a cold provider), so pressing Generate shows the
  progress view immediately; the pick itself still runs audited inside
  the job and only reorders the studio-default candidates, a pick
  failure never fails the run. The running-state popup is a
  near-fullscreen two-pane workspace — status/telemetry/trace left,
  live preview right.
- **Paste-a-posting targeting in "Generate with AI"**: users can copy
  the whole job ad from any careers page into a new **"Or paste a job
  posting"** field (≤5000 chars, auto-grow) — the first non-empty line
  names the role and the generated CV ("CV — {role}"), the full text
  rides into the plan/write prompts as the run's target. A saved
  target posting still takes precedence (pasted text then warns and is
  ignored). The emphasis-notes limit rises to 5000 to match. Contract
  change: `CvGenerateRequest.posting_text`, `notes` now ≤5000 —
  openapi contract regenerated.
- **CV Studio build-progress consolidation** (plan 67): the builder
  page is now the build dashboard — a CV-scoped **Copilot activity
  card** mirrors every live chat turn's phases, tool cards and outcome
  (even with the chat dock closed, driven by the stream's node/tool
  events only — text stays in the chat), falling back to the persisted
  turn trace after the turn lands; the **Run progress card** renders a
  running generate/polish job in the builder via the runs mirror poll
  (status chip, telemetry strip, cancel, resume-on-failure) and flips
  to the final trace + Runs & metrics entry on completion — a live
  turn takes the full card and the running job collapses to its
  telemetry strip (one view-model: all faces render through the shared
  `cvBuildTrace` mappers onto the library `FlowTrace` card, and the
  create-flow's progress timeline is retired onto the same renderer).
  Cross-surface links: a builder turn that produced a version gains an
  "Open in CV Studio" chip in the chat transcript, and the run card
  footer gains "Ask the assistant" to open the docked chat on the CV
  session. "Generate with AI" now lands the completed draft in the
  builder with the copilot docked on the new CV's pinned session.
- **Generate-flow emphasis textarea auto-grows** (plan 67 follow-up):
  "What should this CV emphasize?" now expands with the content (up to
  360 px, then the modal scrolls) instead of a fixed 3-row box with an
  internal scrollbar — long emphasize lists / posting excerpts get the
  space they need; still capped at the 2000-character backend limit.
- **Polish notes moved off the builder canvas** (plan 67 follow-up):
  the AI polish review log no longer sits permanently above the editor
  eating vertical space — a toolbar **Notes** button (next to
  Versions / AI runs, shown only when polish notes exist) opens the
  full review log in a popup, leaving the viewport to the editor.
- **Runs & metrics surface UI** (plan 65.4/65.5, with the family library
  release): the new `@neuronection/assistant-ui/flow-trace` module
  (`FlowTraceCard` run-ledger card + `FlowTelemetryStrip` live counters,
  verified in career and study) powers the two career surfaces — the
  generate progress card shows a live `calls · tokens in/out · edits`
  telemetry strip under the polish timeline (mock-provider runs badge
  themselves *Simulated* — fake spend never masquerades as real), and
  CV Studio's builder toolbar gains an **AI runs** entry: a "Runs &
  metrics" popup that lists the generation run plus every polish
  re-run, newest first, each expandable into the stage timeline, the
  per-call LLM ledger (task, stage, provider+model, tokens, latency,
  prompt version), the applied/rejected ops list, coverage drops and
  the run outcome (with resume chains and the compiled `final v{n}`
  per run; `final_version` added to the runs endpoint).
- **`GET /cv/{cv_id}/runs` — runs & metrics per CV** (plan 65.3): the
  generation run plus every polish re-run, newest first, each with the
  polish trace (stage timeline, per-iteration ops ledger, coverage,
  verdicts, outcome incl. resumed links), the run's LLM-call ledger
  from `ai_generations` (task, stage, provider+model, tokens in/out,
  latency, prompt version; `mock` rows badge themselves) and per-run
  per-task aggregates. Owner-scoped (404 for foreign CVs), empty for
  CVs without runs, and it finds still-RUNNING jobs through the CV's
  mid-run run id. OpenAPI regenerated (257 → 258 paths).
- **Mid-run LLM-call ledger on the live preview** (plan 65.2): the polished
  run's mid-run mirror now carries `llm_calls` — one entry per audited
  gateway call (task, stage, provider+model, tokens in/out, latency,
  status), read from the run-linked `ai_generations` rows — so the
  progress card's telemetry strip can show model calls and tokens while
  the loop is still working, and the finalized trace keeps the same
  ledger. The gateway also grows an opt-in `with_audit_ref` return
  (value + the audit row it just wrote, no second SELECT), used by the
  polish review node to pin the exact audit id of each iteration.
- **Run telemetry groundwork** (plan 65.1): the `ai_generations` audit
  ledger gains optional `run_id`/`run_stage` columns — multi-step flows
  (CV generation, the polish loop) now opt each call into the audit row
  via a `RunRef` on the gateway, so a run's LLM-call ledger (task, model,
  tokens, latency, stage) can be consulted per run. Nullability keeps
  every single-call/sync audit row byte-identical to today; no schema
  behavior change otherwise.
- **CV-builder copilot turn trace** (plan 66): builder turns now keep the
  same execution trace the chatbot persists — every turn streams a
  "Reading the builder state" tool card plus per-operation cards with
  honest durations (`duration_ms` fixed on the wire), and after the turn
  the tool cards + phase/tool timeline stay on the message with
  expandable arguments/response detail (no more vanishing cards on
  reload). Failed turns still record what ran.
- **Live draft preview + resume while AI CVs generate/polish** (plan
  64.5): `GET /cv/generate/{job_id}/preview` renders the currently
  committed draft state (deterministic render, refreshed by polling —
  progress-card iframe or standalone); `POST /cv/{cv_id}/polish`
  re-runs the polish loop over any generated CV (*Resume polish* after
  a failed/cap-stopped run or a manual "polish again"), chaining the
  trace via `resumed_from`. Job results now carry the polish trace.
  Frontend (64.6): the progress card live-previews the transforming
  draft in an iframe with per-pass counts, a failed run offers
  *Resume polish* / open-the-builder actions, and the builder shows an
  AI review-log card (the user's prompt, per-pass findings grouped
  Errors/Warnings/Info, applied and rejected edits, coverage drops and
  the outcome).
- **Agentic CV polish loop** (plan 64 first slices): one-shot generation
  now reviews its own output — a `cv_build_review` vision task looks at
  the rendered pages, the deterministic coverage audit compares every
  selected context item against what landed (missing-but-usable items
  become findings), and a bounded fix loop (max 3 iterations, max 6 ops
  each) applies the reviewer's suggested builder ops through the exact
  audited path the copilot uses. Design/theme edits never mutate a
  template in place: they land as new template versions via the
  template version control; weak items get grounded CV_SYNTH variants
  that the next review keeps (persisted to the variant library as
  drafts) or reverts. The final `ai_apply` version carries a
  full polish trace (the user's prompt, per-iteration issues, applied
  and rejected ops, lint facts, coverage matrix, template chain,
  audit ids), and the loop stops deterministically (`completed` or
  an explicit non-failure `cap` outcome).
- **Ask AI to choose a template** (`CV_TEMPLATE_PICK` task + `POST
  /cv/templates/suggest`): the New CV form gains an "Ask AI to choose"
  action — template candidates are pre-scored deterministically
  (language match, sidebar layout, ATS-safety) and the AI may only
  reorder them with one-line reasons; Suggestion picks apply with one
  tap, and an unconfigured provider disables the button with a hint
  instead of erroring the form.
- **New CV form embeds template selection** (plan 63.5): title +
  template together in the create form — chosen template shows a live
  preview with "use the studio default" fallback, the gallery remains
  the shared browse/customize/AI-generate surface.
- **Generate-with-AI gets a first-class template choice with a smart
  default** (plan 63.5): Template is no longer an Advanced option —
  the default "Best for me (AI picks)" resolves via
  `POST /cv/templates/suggest` at submit time (so AI-generated CVs
  vary across templates instead of stacking on the first one), falls
  back to the studio default when the provider is unconfigured, and
  the explicit choices ("Studio default", any template) are always
  available.

### Changed
- **One-shot CV generation is now layout-aware** (plan 63.3): the
  `cv_draft` flow adopts the selected template's block skeleton, so
  generated sections land in the template's declared `main`/`sidebar`
  areas exactly like manually created CVs — previously every generated
  section defaulted to the main column, leaving sidebar templates with
  an empty panel.

### Fixed
- **CV template picker** (Cv Studio "Use templates"): preview frames no
  longer scroll or capture the wheel (each card used to be its own
  scroll container); only the CV preview area of the card is now the
  "use" click target with its hover overlay across it, so the
  redundant bottom Use button is gone (title/description/Customize
  stay non-click-through).
- **Dev backend auto-reload no longer hangs.** uvicorn waited for
  keep-alive/SSE connections to close indefinitely on reload; the dev
  Procfile now caps shutdown at 5s
  (`--timeout-graceful-shutdown`).
- **PDF export chips match the preview.** In the exported PDF, skill
  chips inside sidebar items collapsed to one-per-row (max-content
  flex sizing in headless Chromium's initial layout). `.chips` now
  sets `width: 100%`, so the export wraps chips exactly like the CV
  Studio preview.
- **Deleting a CV document no longer fails.** `skill_evidence`
  referenced documents with an `ON DELETE SET NULL` foreign key while a
  CHECK requires exactly one source set, so deleting an uploaded CV
  (#/profile/import path) 500'd. The FK cascades now (migration `0028`),
  matching the other two evidence sources.

### Changed
- **Synthesized CV items: frontend (plan 62.5).** The variant library at
  `/cv/synth` (linked from CV Studio): variants grouped by source item
  with status/language/variant/staleness badges and per-group generation
  (summarize / detail / rewrite / aim-at-posting / translate), plus
  activate (supersedes the slot), archive, edit, regenerate (AI
  variants), delete-with-confirm. The builder's context panel gains the
  per-CV "Prefer synthesized items" toggle (`synth_mode`), and lint
  surfaces the synth signals. All strings cataloged (`cvSynth.*` i18n
  group); E2E smoke covers the library entry + empty state.
- **Synthesized CV items: copilot tools (plan 62.4).** Five registry
  tools give the CV-builder copilot (and the 41b MCP readers, which
  expose read-scope automatically) the variant lifecycle:
  `cv_synth_list` (with per-variant applicability verdicts vs a CV —
  applies / wrong_language / other_posting / stale /
  override_conflict / mode_off / orphaned), `cv_synth_read`,
  `cv_synth_generate` (draft-then-approve, all five actions),
  `cv_synth_update` (text + status; no delete tool — AI never deletes
  user content), `cv_synth_enable` (flip `synth_mode`). Write-scope
  mutators remain ownership-checked; reads land in the /mcp surface.
- **Synthesized CV items: builder integration + lint (plan 62.3).**
  Per-CV "Prefer synthesized items" toggle on the context selection
  (`synth_mode: off | prefer`, off keeps existing CVs byte-compatible).
  In prefer mode the context engine swaps matched active variants' text
  into the snapshot before editor overrides (override > synth > source
  always holds), and the compiled version trace records which variant
  applied per item (`synth_applied` in `context_resolution`). Lint
  gains deterministic signals: `synth_available` (matching variants
  exist while the mode is off), `synth_share` (how much of the CV is
  synthesized), `synth_stale` (a variant's source changed since
  generation) and `synth_conflict` (a manual override beats a variant).
- **Synthesized CV items: AI generation (plan 62.2).** New `cv_synth`
  AI task + draft pipeline: grounded summarize / detail / restyle /
  posting-fit over the request's own context items (require `cost`
  refs the user requested; out-of-allowlist draft items are dropped,
  never trusted), translations as first-class language siblings
  (`translate` reuses the master's source hashes so staleness stays
  truthful), regenerate for stored AI variants, bulk runs (light /
  ≤5 refs inline, 5+ ride the `cv_synth` background job), and a
  "variants ready for review" notification through the funnel.
  Draft-then-approve: activation still supersedes the slot's previous
  owner (draft or active).
- **Synthesized CV items: the variant library backend (plan 62.1).**
  New `cv_synth_items` table — a user-level library of AI-written or
  manual variants over CV context items, with typed source refs,
  per-source content hashes (staleness detection), variant slots
  (`variant_key` × optional posting), and draft/active/archive
  lifecycle (activating one variant auto-archives its slot siblings).
  Library CRUD under `/api/v1/cv/synth` with filters (status, source,
  posting, language, staleness) and computed state (`stale` /
  `orphaned`); deterministic match precedence (active → language →
  posting-scoped beats generic → `default` first) lands with the
  resolution hook in 62.3. The user data export now includes the
  library (`cv_synth_items.json`). AI generation arrives in 62.2.
- **Languages are no longer a closed list — any language can be added
  on demand.** The profile's language picker is a searchable combobox
  with create ("Add language “Punjabi”"): type any language not in the
  curated list and it saves as the entry (normalized to lowercase), and
  CV-import AI extraction accepts freeform code/name values the same
  way. The curated maps grew to 30 languages (Hindi, Urdu, Persian,
  Romanian, Ukrainian, Vietnamese, …), the CV renderer's name fallback
  now title-cases full-name codes ("hindi" → "Hindi" instead of
  "HINDI"), and everything renders identically through the same
  vocabulary.
- **Experience workspace groups read better and act per category.**
  Kind headers carry their kind icon, an accent count pill and their
  own "+ Add" button that opens the editor pre-set to that kind
  (language keeps the global entry point on the toolbar). Item cards
  got richer previews: a two-line description clamp, skill chips (first
  four + overflow tag), kind icon badge, and hover-stable duplicate and
  delete actions; grouping collapses under the same chevron as before.

### Changed
- **Explicit language link on certifications ("Proves language").**
  Certifications get an optional 2–3-letter `language_code` (schema,
  API + editor dropdown in the certifications card: "Proves language:
  English ▾"). When set, the CV renderer's languages block claims that
  certificate inline and the languages/Certifications dedupe honors it
  even when no exam keyword is present — the explicit link outranks
  the derived exam matcher, which stays as fallback for certificates
  without one (e.g. historic imports). The profile language selector
  also widens from 10 to 16 codes (PT/NL/SV/PL/JA/KO included),
  matching the CV renderer's name map so imported languages are
  editable everywhere. Migration `0026` adds the nullable column
  (round-trip tested).

### Fixed
- **Links read like print, not web chips.** A "Github" icon-and-label
  chip is useless on paper — link display now shows the actual address
  (`github.com/<handle>`: scheme stripped, no `www`/query/trailing
  slash), as `<icon> address`, still wired as a real `<a href>` where
  clickable. A custom label prints as `Label (address)`. Markdown/DOCX
  exports render the same print-first text, and links whose URL fails
  the href allowlist are not printed at all (previously the label
  survived as text). Header line estimation follows the real address
  length instead of the label.

### Fixed
- **CV import parses education dates and levels properly.** Date
  parsing no longer drops what real CVs contain: full dates
  (2020-03-15), dot/slash separators, MM/YYYY and month names ("Sep
  2020") all parse; missing gaps default (year-only → January,
  month-only → day 1) instead of silently landing nowhere. Education
  level resolution is a curated matcher: known vocabulary (BSc/MBA/PhD,
  high school variants, …) wins, then degree-word inference — a plain
  "University of …" entry no longer lands in High school (it maps to
  Bachelor), vocational/technical institutions map to Vocational, and
  truly unknown stays at the documented high_school fallback. The
  extraction prompt now states the allowed level vocabulary (generated
  from the same matcher — it can't drift), and the review card shows
  mapped labels ("Bachelor", not freeform strings) plus a "level
  unknown — defaults to High school" hint and prettifies dates ("Sep
  2020 – Mar 2020").

### Added
- **Multi-page previews show you where the page turns.** The builder
  preview now lays all pages out stacked with dashed accent page-break
  markers ("Page 2", "Page 3"…) instead of hiding the overflow inside a
  one-page scroll box; the driver is the renderer's estimate until a PDF
  export records the real count.

### Fixed
- **Two-column CVs paginate correctly in print.** The flex sidebar
  layout — which Chromium refuses to fragment across print pages,
  clipping sidebar CVs longer than a page — is now a table-based layout
  that breaks cleanly onto every page (the colored sidebar background
  continues on each page). Page estimation follows suit: a two-column
  CV fills max(main, sidebar) pages instead of the sum, so shrink and
  truncate now fire based on the column that actually overflows, and
  truncation drops whole blocks from that column directly.
- **The exported PDF's real page count is measured and reconciled.**
  Each PDF export reads the actual page count out of the Chromium
  document and stamps it onto the compiled version (`pages_actual` +
  over-budget flag); the lint report surfaces `pages_actual` next to
  the estimate — estimates inform the preview, exports establish the
  truth. Full page indicators in the copilot's visual review now base
  on the estimate as before; PDF page capacity never silently exceeds
  `max_pages` without the over-budget flag being recorded.
- **Multi-page CVs overflow cleanly instead of ugly.** The renderer's
  page estimation now counts the content that actually overflows — long
  item descriptions and achievement bullets were previously free — with
  column-aware wrap math (sidebar columns wrap ~3× sooner than the main
  column, font-size and page-size aware), so `shrink`/`truncate` fire
  before the PDF really spills. Print output gains fragmentation rules:
  section headings no longer strand at page bottoms (`break-after:
  avoid`) and list items, achievement bullets, chip rows, skill bars,
  the header row and card containers stay whole across page breaks
  (`break-inside: avoid`). Sidebar layouts longer than one page remain
  the known limitation (flex columns don't fragment in print) — that
  structural fix comes with the measure-actual-pages pass.

### Added
- **Languages sections read like a human wrote them — and proficiency
  certificates print once.** Language entries resolve to human names
  ("English", not "EN") with a representative CEFR band ("Advanced (C1)").
  The `languages` block grows real presentation options in the Sections
  panel: Chips vs. Lines format, a "Show CEFR band" toggle, and a "latest
  proficiency certificate" toggle that appends the newest
  language-proficiency certificate inline — English — Advanced (C1) ·
  EF SET Proficiency Certificate, Jun 2025. Detection runs on a curated
  exam registry (TOEFL, IELTS, Cambridge, Goethe, DELF/DALF, DELE, JLPT,
  TOPIK, HSK, EF SET… plus generic "%Language% Proficiency" naming), and
  the certifications `items` block gains a "Hide proficiency
  certificates" toggle so the same certificate never prints twice in one
  CV. Markdown/DOCX/text exports render the same enriched lines and
  share the dedupe behavior; existing templates render exactly as they
  did before (all new options off by default).
- **CV Studio: section areas are now a first-class builder surface.**
  Sidebar templates declare their template areas (Left panel / Main —
  side-aware), and the Sections panel groups sections under area
  headers with per-area counts, dashed drop-to-fill empty zones, and
  drag between groups (in grouped view the group shell is the source of
  truth — no per-card chip, so titles show in full). Each group footer
  carries its own "+ Add section" button that opens the card picker
  pre-locked to that area; the global Add picker keeps an "Add to"
  toggle for the whole dialog. Duplicate keeps a section's area. The
  builder copilot digest exposes each block's area and `add_block`
  accepts an optional `area` (`main`/`sidebar`); the renderer honors
  the new `area` mark with the legacy `column` as fallback.

### Fixed
- Sidebar sections no longer silently collapse into the main column
  when a CV's working content was saved (duplicate/drag paths dropped
  the sidebar mark); block placement is now a stable `area` key.

### Changed
- **Profile → Import from CV is now a first-class destination.**
  The Overview entry is a status panel ("3 CVs on file · latest:
  …, Imported") instead of a bare button, and every processed CV is a
  clickable link to its own page at `/profile/import/:id`: applied and
  discarded drafts open a read-only view of what was extracted —
  sections with confidence pills and evidence quotes (source-page
  grounding included) plus the apply report — with re-process,
  download and delete on the spot; pending drafts open the review flow
  straight from the URL.
- **Import history rows got deeper links.** The CV filename opens the
  per-CV detail; Review jumps into that document's review flow;
  re-processing from the detail view re-parses and lands in review.
- **Projects get their own CV section — and the experience list groups
  by kind.** A `projects` context source (the block system already
  validated the key) and an optional `kinds` filter on `items` blocks
  let templates render Work Experience (jobs, internships, freelance,
  volunteering) and Projects as separate sections; a new bank template
  "ATS Classic — Work & Projects" demonstrates the split, existing
  templates render unchanged. On `/profile/experience` the rail
  groups entries under collapsible kind headers with counts until a
  kind chip narrows the view.
- **Experience & Education workspaces get selection, bulk actions and
  filters.** Every entry card now has a select checkbox and a
  Duplicate action; selecting several swoops in a bulk bar (Select all
  · Set active · Set draft · Delete, delete with confirmation and the
  same 8-second multi-undo). Both workspaces gain a filter panel:
  search by title/organization (education: program/institution),
  Active/Drafts status segments, and kind chips on Experience (level
  chips on the education tab, kind chips on achievements).
- **Where a CV import landed is now traceable.** Applying a CV records
  each created entity in the new `cv_intake_applied` ledger
  (migration 0025), and the per-CV detail view for processed CVs shows
  a "Landed in your profile" row of deep links — Basics → profile,
  Skills → the profile skills section, Experience / Education /
  Certifications / Achievements → their workspaces.
- **Imported items are active unless you say otherwise.** The review
  step is the approval: applied experience/education/certifications/
  achievements now land "active" (visible to CV generation, stage
  heuristics and readiness) instead of silently parked as drafts.
  Want drafts? "Save as drafts" in the review footer drafts everything,
  and every status-bearing item carries its own Draft/Active chip.
- **CV Studio reaches the import workspace.** The New CV modal gains a
  "Import from CV" mode that jumps to `/profile/import`, and CV Studio
  shows an "Imported CVs (sources)" panel with the latest uploaded
  source files and their status, linking into the per-CV pages. The
  success phase of an import now also lists the landed-in-profile
  links right away.

## [v0.7.1] - 2026-09-10

### Changed
- **Sidebar reconciliation** — the shell drops from 14 to 11
  items around one rule: surfaces that write the profile nest under
  Profile, activities stay top-level.
  - **Assessment** is now a profile workspace at `/profile/assessment`
    (rail entry + summary card on the profile page); `/assessment`
    redirects.
  - **Universities** become a fourth Catalog subtab
    (`/catalog/universities`, gated on the universities feature flag as
    before); list and detail routes moved, old URLs redirect.
  - **Live + Explore merge into one Postings surface**
    (`/postings`) with Feed | Search subtabs; `/explore` redirects to
    `/postings/search`. All feeds, filters, facets and saved searches
    keep working unchanged.
- **"Generate jobs with AI" is now a subtab of the Job Catalog**
  (`/catalog/generate`) instead of a standalone page — browse, then
  invent, in one place. The catalog tabs (Tree | Graph | Generate) are
  real URLs, so views are deep-linkable; `/generate` redirects to the
  new location (sidebar and Dashboard quick links updated).
  `/catalog?family=<key>` deep links now open the catalog pre-filtered to
  that family (previously silently ignored).

### Fixed
- Red `ruff format --check` CI gate — a missing trailing comma in
  `backend/app/ai/chat_models.py` failed the lint job.
- Stray "everyone" text rendered after the review-queue heading on the
  job-generation page; hardcoded "Review details" / "Publish all" labels
  are localized now.

---

Release history lives in [GitHub Releases](https://github.com/neuronection/career-assistant/releases)
(the pre-launch changelog was retired when the repository was republished;
tagged releases `v0.2.0` onward are listed there).
