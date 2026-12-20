# Personas

A persona is a saved behavior preset for the chat: it can add a short
instruction overlay, set a reply language and choose which of your existing
tools the assistant may offer. A persona never unlocks a tool you do not
already have.

## Choose a persona

The persona trigger sits in the chat header (and in the docked panel and
bubble). Opening it lists **Yours**, **Organization** and **Built-in** rows
with avatars, tag chips, tag filters and search, plus the default, current,
pending and archived states. Pending state is shown on the trigger identity and
the picker row with a **Pending** badge — there is no separate redundant
message strip; blocked changes (a pending approval card, an unavailable
persona, offline) show an inline notice with a dismiss action. The choice
applies from your next message: history, drafts, attachments and the active
branch are kept, and past turns keep the persona they were recorded with. The
picker's **Manage personas** action opens your personas list, where creating
and duplicating a persona lives (the picker does not carry New persona or a
per-row duplicate icon).

## Your personas

Open **Settings → Personas** to see the card grid: avatars, tag chips,
search, status/scope/tag filters and pagination. **New persona** opens the
full-page editor; selecting a card opens the same page (the URL is directly
shareable and your browser Back works). Cards carry only the actions you may
take: edit/view (read-only for system rows you do not own), duplicate, make
default, version history, and delete for your own rows.

The editor covers:

- **Identity** — avatar upload (PNG/JPEG/WebP, cropped square; drag/drop, paste
  and mobile picker/camera input; icon/initials/accent fallback), name (1–40,
  unique across your personas and published shared personas after Unicode
  normalization/case folding), a read-only **Key · ID** subtitle once saved, a
  one-line description with a live character counter and Source/Custom reset
  control, the full contract icon and accent vocabulary, and up to eight tags
  with an optional short icon/emoji or small uploaded logo. Uploaded images are
  stored as authenticated content-addressed assets with thumbnails; only when
  the upload endpoint is unavailable/offline or disabled (the
  `ai.personas_media_upload_enabled` rollback flag) does the editor fall back to
  the portable inline image format. Validation, permission and rate-limit
  errors are shown instead of silently bypassing the server, and existing
  inline images keep working.
- **Model & runtime** — read-only info explaining that the persona uses your
  configured chat model and task assignment (a persona never chooses an LLM),
  with a link to AI settings.
- **Instructions** — plain text with the career variable chips. Unknown
  variables and the 8 KB hard cap block saving; the preview uses sample values
  only. Reply language is a searchable Auto/Combobox control. **Compare
  revision** opens a diff between your unsaved draft and the current published
  version, and **Unsaved changes** is shown clearly while editing.
- **Tools / Tool rules** — inherit the product defaults, or set each tool's
  rule to **Inherit**, **Allow** or **Deny**. The matrix shows risk badges,
  tools you have not been granted, and the always-on `load_skill` row. It only
  narrows what you already have, and every stored rule state is preserved.
- **Skills** — when the instance has published skill packs, choose the
  activation, an optional pinned version (otherwise the latest published one)
  and default variables; both selections are Comboboxes. Manual activation is
  not supported yet and is disabled with an explanation.
- **Generation** — read-only bounds applied to replies, or the configured
  defaults.
- **Languages & locales** — a locale dropdown with source/authored/machine/
  needs-review/not-localized badges and per-locale name, description and
  language notes; the **Source language** select lives here. Any valid BCP-47
  tag (including tags outside the six product locales, e.g. `pt-BR`) is
  preserved and can be added with the custom locale field. Instructions stay
  in the source language in v1. Locale names, descriptions and notes are
  length-checked with inline errors. When the instance enables AI localization
  and assigns the `persona_localize` task, **Generate from `<source
  language>`** opens a target-locale dialog (up to 5 targets, source excluded,
  existing content requires explicit overwrite confirmation, provider consent
  notice). Generation creates unsaved machine drafts with an “AI-generated —
  review” badge; you can edit, discard, remove or retry failed locales, and
  nothing is saved or published until you explicitly Save/Publish. When the
  flag is off or the task is unassigned the action is disabled with a localized
  explanation.
- **Preview JSON** — Show/Hide and Copy for the read-only schema version 1
  `persona-pack` contract preview of the current draft (persona + version
  with deterministic draft key/placeholders for server-assigned fields and a
  canonical content hash; server validation still applies on save). It uses
  only contract fields — no secrets or internal data.
- **Version history** — compare any version in a side-by-side diff (personal
  versions use your own diff route); the version list/labels remain available
  while comparing. Restoring is an admin action; `#history` links open and
  scroll directly to this section.
- **Default** — make this persona the one new conversations start with.

Tools, tool rules, skills, generation and locales are compact expandable rows
with a current-value summary (`+N` when long) that expand inline from the
keyboard, expose stable section anchors (`#tools`, `#skills`, `#locales`,
`#history`, …), scroll to hash targets and keep the URL hash in sync when
toggled. Save with the sticky footer button (`Save &
Create` on new personas, `Save` on edits) or `Cmd`/`Ctrl`+`S`. The save button
is disabled with an explanation while the form is invalid, saving or in
conflict; the footer also carries admin Publish. Unsaved changes guard
navigation and a reload, Cancel/discard and archive ask for confirmation, and a
failed save keeps your draft and offers Retry. Duplicate turns any visible
persona into your own copy and names any tools that had to be dropped.
When opened from a card or settings route, the focused settings shell shows a
single settings menu and a history-aware **Back to app** control instead of the
primary app sidebar; the persona editor keeps **Back to personas** in its own
header.

## For administrators

**Settings → Instance personas** is the system-scope surface (the settings
entry is hidden for non-admins, and the direct URL redirects). It is a
web-only multi-user admin surface: on the single-owner desktop app it is
hidden from the settings rail and `/settings/personas-admin` deep links
redirect to Account. It lists only
system rows in the same card grid, with a **Draft pending** badge when an
unpublished draft exists, and publish (for drafts), archive, duplicate,
default/lock and version-history actions. Duplicate is hidden for draft-backed
rows until the draft is published or discarded. Publishing opens a dialog with
the reviewed diff (instructions, identity/media, locales, tools and skills
sections), a required change note and a disabled button when the draft is
dirty; a stale diff hash refreshes the diff and revision and asks you to
publish again. If the draft contains unreviewed machine-generated locales a
needs-review warning lists them and requires an explicit acknowledgement
checkbox before Publish enables (it is not a hard block, and publishing does
not mark them reviewed). The editor's preview renders the unsaved draft through the
server's restricted renderer, so it matches what will ship once published.
Archive removes a persona from the picker for new conversations without
breaking existing ones; archiving asks you to type the name. **Discard draft**
returns the persona to its published version. Restoring an older version asks
for confirmation because it immediately publishes that version as a new
current version and discards any pending unpublished draft. The admin locale
editor shows authored/machine/needs review provenance and lets admins mark or
unmark the active locale reviewed; review is server-controlled and audited and
refreshes the draft revision without dropping unsaved edits. Default and lock
control the instance-wide default; while locked, users cannot choose a
different personal default.

## API paths

The app serves personal personas at `/api/v1/personas` and the instance admin
surface at `/api/v1/admin/personas`; persona metadata localization is
`POST /api/v1/personas/localize` and `POST /api/v1/admin/personas/localize`;
persona defaults are
`/api/v1/personas/default` and `/api/v1/admin/personas/default`, with the
admin lock at `/api/v1/admin/personas/default/lock`. The old `/api/v1/ai/personas`,
`/api/v1/ai/admin/personas` and `/api/v1/persona-defaults` paths still work as
deprecated aliases during the compatibility window (until 2027-06-30) and
return `Deprecation`/`Sunset` response headers.
