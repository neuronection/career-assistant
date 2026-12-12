# Personas

A persona is a saved behavior preset for the chat: it can add a short
instruction overlay, set a reply language and choose which of your existing
tools the assistant may offer. A persona never unlocks a tool you do not
already have.

## Choose a persona

The persona trigger sits in the chat header (and in the docked panel and
bubble). Opening it lists **Yours**, **Organization** and **Built-in** rows,
with the default, current, pending and archived states. The choice applies from
your next message: history, drafts, attachments and the active branch are kept,
and past turns keep the persona they were recorded with.

While a reply is streaming the switch is queued ("Switches to … when this
reply finishes"), and a pending approval card blocks switching until it is
resolved. The **persona** command opens the same picker from the composer.

## Your personas

Open **Settings → Personas** to see the full inventory. **New persona** opens
the full-page editor:

- **Identity** — name (1–40, unique among your own personas), one-line
  description and a curated icon/accent.
- **Instructions** — plain text with the career variable chips. Unknown
  variables and the 8 KB hard cap block saving; the preview uses sample values
  only.
- **Tools** — inherit the product defaults, or switch to a closed set. The
  matrix shows risk badges, tools you have not been granted, and the always-on
  `load_skill` row. It only narrows what you already have.
- **Skills** — when the instance has published skill packs, choose the
  activation, an optional pinned version (otherwise the latest published one)
  and default variables.
- **Localized versions** — name, description and language notes per locale;
  instructions stay in the source language in v1.
- **Default** — make this persona the one new conversations start with.

Save with the button or `Cmd`/`Ctrl`+`S`. Unsaved changes guard navigation and
a reload; a failed save keeps your draft. Duplicate turns any visible persona
into your own copy and names any tools that had to be dropped.

## For administrators

**Settings → Instance personas** is the system-scope surface (the settings
entry is hidden for non-admins, and the direct URL redirects). It lists only
system rows. Publishing requires reviewing the diff and writing a change note;
new replies use the new version from the next message while past turns keep
their version. The editor's preview renders the unsaved draft through the
server's restricted renderer, so it matches what will ship once published.
Archive removes a persona from the picker for new conversations without
breaking existing ones. Delete is an archive/tombstone. Default and lock
control the instance-wide default; while locked, users cannot choose a
different personal default.

## API paths

The app serves personal personas at `/api/v1/personas` and the instance admin
surface at `/api/v1/admin/personas`; persona defaults are
`/api/v1/personas/default` and `/api/v1/admin/personas/default`, with the
admin lock at `/api/v1/admin/personas/default/lock`. The old `/api/v1/ai/personas`,
`/api/v1/ai/admin/personas` and `/api/v1/persona-defaults` paths still work as
deprecated aliases during the compatibility window (until 2027-06-30) and
return `Deprecation`/`Sunset` response headers.
