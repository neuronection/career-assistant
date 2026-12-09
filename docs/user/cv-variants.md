# Variant library

The variant library (`/cv/synth`) holds **saved versions** of an item — text
you can reuse across CVs without editing your profile. Variants are AI-written
or manual, and they stay in the library; a CV only uses one when you pin it to
an item.

For how a pinned version interacts with CV-local edits, see
[Context and precedence](cv-context-and-precedence.md); for the drawer that
pins and edits them, see [Editing a CV](cv-builder-editing.md).

## What a variant is

A variant rewrites or reshapes one profile item:

| Kind | What it does |
|---|---|
| Summarized | A shorter version |
| Expanded | A richer version |
| Restyled | The same content in a different voice |
| Aimed at a posting | Tailored to a specific role |
| Translated | In another language |
| Custom instruction | Steered by your own instruction |
| **Bullets-only** | Replaces just the item's achievement list |

A variant cites its **typed source refs** and source content hashes, so the
app can detect when the underlying item changes.

## Staleness and orphans

When the source item changes, the variant is flagged **stale**. When the
source is deleted, it becomes an **orphan**. Neither is silently applied — the
badges tell you the variant no longer reflects its source.

## Pinning and precedence

- **Use on this CV.** Pinning a variant applies it to one item on one CV.
- **One pin per item.** Pins are surgical: setting a pin on one item never
  disturbs another item's pin.
- A variant can apply **per field** — text layer, bullets, or both — and a
  **scope badge** shows its provenance.
- **A pinned ref is exclusive:** if the pin cannot apply (for example a draft
  or a different language), the item renders its profile text and **no other
  variant jumps in**. The UI marks it amber "not rendering".

Precedence on a CV is always **saved version > this CV's edit > profile
source**, per field. A pinned version owns the fields it carries, so the item
drawer refuses to edit them until you detach or edit the version. Detaching
copies the pinned text into this CV and leaves the saved version unchanged.
Bullets are normally a CV-local layer; a pinned bullets variant owns that layer
until detached.

## The saved-version editor

The dedicated editor drafts a fill-in form with a **slot comparison** against
what is on the CV now, and an **in-editor AI generate-fill**. Manual variants
are first-class: language and posting scope are recorded at creation and are
not editable afterwards. Editing a saved version **affects every CV using it**,
which is why the item drawer warns before opening it.

## Where to find it

- The **Synth Library** page (`/cv/synth`) manages the whole library.
- Each item's drawer lists its **Saved versions** with **Use on this CV** and
  the shared-version editor.
- The builder's **Context** tab shows variants as a read-only version row
  under their sources, with stale/orphan badges and the explicit Use/unpin
  star — never inline text editing.
- The main chat can also list variants and set or unset per-item pins on an
  attached CV (see [Chat and proposals](assistant-chat.md)).

## Related

- [CV Studio overview](cv-studio.md)
- [Editing a CV](cv-builder-editing.md) — the drawer's saved-version actions
- [Context and precedence](cv-context-and-precedence.md) — pin > edit > profile
- [Feature catalog](features.md#cv-studio) — the full variant surface
