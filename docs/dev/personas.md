# Personas

Personas are scoped, versioned behavior presets layered over the existing chat
prompt. Career implements `user` and `system` scopes only: personal rows live
under `/settings/personas`, instance rows under `/settings/personas-admin`
(admin-only), and both are declared as the single `tools.personas` domain in
`contracts/settings-map.json`. The admin API is mapped to `tools.personas` in
`contracts/admin-routes.source.json` and the generated
`contracts/admin-routes.json`.

## Surface split

| Surface | Route | Rows | Actions |
|---|---|---|---|
| Personal | `/settings/personas` | visible user, system and built-in rows | create, edit/delete own, duplicate copyable, make default |
| Admin | `/settings/personas-admin` | system rows only | create, edit, publish, archive/delete, duplicate, default, lock |

The personal list is read-only for system rows; duplicating one creates a user
copy (`POST /personas/{id}/duplicate`) and names any tools the caller no
longer has. The admin editor sends one `PATCH /admin/personas/{id}` with the
nested `tool_rules`, `skill_defaults` and `locales`, so the server keeps the
version/audit transaction intact.

The canonical API paths are resource-first: user rows at
`/api/v1/personas` (+ `/bootstrap`, `/default`), admin rows at
`/api/v1/admin/personas` (+ `/default`, `/default/lock`). The old
`/api/v1/ai/personas`, `/api/v1/ai/admin/personas` and the noun
`/api/v1/persona-defaults` paths stay mounted as deprecated aliases until the
registered `2027-06-30` window closes; they return the same handler and
dependencies plus `Deprecation`/`Sunset` headers.

## Avatar and tag media validation

Personas may carry an optional `avatar` (`{data_url}`) and up to eight authored
`tags` (`{label, icon?, image_url?}`), stored on the identity row (migration
`0030`) and returned by list/bootstrap/detail. The server validates the shared
`data:image/(png|jpeg|webp);base64,...` shape, decodes with base64 strictness,
checks magic bytes against the declared type and enforces decoded caps: 96 KiB
for the avatar and 32 KiB for a tag logo. Labels are trimmed to 1–32 chars and
must be unique case-insensitively per persona; optional icons are trimmed to at
most 16 chars, and empty optional icon/image values are dropped. Invalid
payloads fail with typed 422 errors; icon/accent behaviour is unchanged.

## Editor contract

`components/settings/personas/PersonaEditor.tsx` is the single editor for both
scopes. It uses the shared `AdminResourceEditor` save bar and
`SettingsSectionCard`s, and composes:

- `TemplatePromptField` with `PERSONA_VARIABLES` (mirrors
  `backend/app/ai/personas/variables.py`). The library already blocks unknown
  tokens, unsupported syntax, substitutions over 100 and the 8 KB cap; the
  editor repeats the checks before saving so a stale library cannot bypass them.
- `PersonaToolMatrix`, an adapter over the library `ToolAccessMatrix`. The
  catalogue comes from `GET /personas/bootstrap`; `available && entitled`
  becomes selectable, unavailable rows keep their reason, and a synthetic
  `load_skill` row is always-on because the main-chat registry excludes internal
  infrastructure.
- Locale variants restricted to `en, de, el, es, fr, zh-Hans`; the picker uses
  the library endonyms and the editor labels authored/machine and needs-review.
- A skill-pack picker that groups the published versions per key. A default may
  follow the latest published version (null pin) or pin one immutable version
  UUID; the option and badge show the number and whether it is the current
  version. A pin that is no longer listed is flagged and blocks saving with the
  typed `skillsStale` error (the server independently answers `skill_unavailable`).
- A sample-value preview: the user surface renders locally, while the admin
  surface calls `POST /admin/personas/{id}/preview` so an unsaved draft is
  rendered by the same restricted renderer + allowlist as production. The
  endpoint never persists and rejects unknown/malicious tokens.

The editor is a full page (`/settings/personas/:id`, `.../new`), not a modal.
Dirty state drives `beforeunload` and `Cmd`/`Ctrl`+`S`; a failed save leaves the
draft untouched. Publish fetches the latest version diff, requires a change note
and sends its `diff_hash`; a changed hash surfaces as a retryable server error.

## Accessibility and i18n

Tool groups are library `fieldset`/`legend`s, error summaries and field errors
use `role=alert`, counters use `aria-live=polite`, and rows expose the native
switch role. Persona names and descriptions are data, never `t()`; every new UI
key exists in all six locale dictionaries and the editor labels a missing
translation rather than showing a raw key.

## Tests

- `frontend/src/tests/personaEditor.test.tsx` — load, matrix groups/risks,
  always-on rows, validation, Ctrl+S/beforeunload, save-error draft retention,
  create, axe.
- `frontend/src/tests/personasPage.test.tsx` — list badges/search, error/retry,
  duplicate/dropped tools, typed-echo delete, admin publish diff/note, default
  lock and the non-admin redirect.
- `frontend/src/tests/adminSurface.test.ts` — `tools.personas` canonical
  user/admin rows, the `/ai` + noun deprecated aliases, permission, audit and
  destructive/step-up declaration.
- `backend/tests/test_api_surface.py` — canonical paths, deprecated aliases,
  unique operation ids and extracted/source route agreement.
- `frontend/src/tests/settingsMap.test.ts` — the two tabs and the domain home.
