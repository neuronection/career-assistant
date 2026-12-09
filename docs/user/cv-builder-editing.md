# Editing a CV

This page is the hands-on guide to the builder (`/cv/:id`): how to add and
arrange sections, edit any item in one drawer, choose and order skills, and
keep saves, undo and conflicts honest. For *what prints and why* — inclusion,
profile-versus-CV and saved versions — read
[Context and precedence](cv-context-and-precedence.md). For the look, read
[Templates and design](cv-design-and-templates.md).

## The section list is the editor

Open the **Sections** tab. Each section card is a compact strip: drag handle,
type icon, section title, a hide/show eye, and a **⋯** menu with move up/down,
duplicate and remove. The disclosure action on the right shows a **sliders**
icon when the card is collapsed and a **chevron** when it is open. Collapsed
cards keep a one-line summary with a tooltip. Visual action buttons are 32 px
but keep a 44 px hit area.

- **Hide** a section to keep it out of the printed CV — it stays in the list
  marked "Hidden — not printed" and every export omits it. **Show** brings it
  back.
- **Remove** a section and an **Undo** notice appears; the removal is not a
  silent drop.
- **Add a section** from the sticky **Add section** control at the top of the
  list. It groups the block kinds (summary, items by source, skills, languages,
  achievements, interests, custom text, highlights, spacer) and, when the
  template has two columns, lets you pick the column.
- **Suggested for you** appears under Add section. It offers a one-click add
  for the profile-backed sections you do not have yet — Projects,
  Volunteering, Education, Achievements and Interests — with a count of the
  profile items behind each. It only appears when those sources actually have
  data.

> A brand-new CV starts from its template's own sections. A default starter
> skeleton is deferred; until it ships, **Suggested for you** is the quickest
> way to pull in the profile-backed sections you want.

## Item rows

Every items section lists the items it prints — for example each job under
Work Experience. A row carries the item label and detail, a drag handle,
**↑/↓** buttons, an **Edit** pencil, and a **✕** remove action.

- **Reorder** by dragging the handle, with **↑/↓**, or from the keyboard when
  the handle is focused: **ArrowUp/ArrowDown** move one step, **Home/End** jump
  to the top or bottom. Order is remembered even after items are removed.
- **Remove from this CV** (✕) excludes the item from this CV only; your
  profile is untouched. A toast says "Removed … from this CV" with **Undo**.
- **Edit** opens the item drawer (below). The **Context** tab opens the same
  drawer from its item rows.
- There is no per-section include in this wave: inclusion lives in **Context**,
  while the section list controls which included items print and in what
  order. On narrow widths (the inspector rail or a 390 px phone) a row wraps
  its actions below the two-line label so nothing is clipped.

## The item drawer

The drawer is a `PanelModal`: centred on desktop, full-screen below the small
breakpoint, with a fixed opaque footer (Cancel / Save) and a body that scrolls
under it. Its title reads **Edit {{name}} for this CV**.

The fields depend on the item's source and are only the ones the renderer can
actually print:

| Source | Fields in the drawer |
|---|---|
| Work experience, Projects, Volunteering | Title, Organisation, Start, End, Description, Bullets |
| Education | Programme/title, Institution, Start, End, Description |
| Certifications | Title, Issuer, Start, End (head-only — a certification has no printed description) |
| Achievements | Title, Issuer, Date |

Dates are `YYYY-MM` style month fields. The description is rich text. Bullets
are an ordered list you can add to, edit, reorder or delete.

### Owner badges and resetting a field

Every field carries an owner badge:

- **Profile** — the value comes from your profile.
- **This CV only** — the value is a CV-local edit.
- **Saved version** — a pinned saved version owns this field.

A field that is not owned by the profile shows **Use profile text**, which
resets **that one field** to your profile value (the rest of the item is
untouched). A field owned by a saved version shows **Reset — detaches saved
version** and asks for confirmation: resetting copies the saved text into this
CV and unpins it, leaving the saved version itself unchanged.

### A summary owned by a saved version

When a saved version is pinned to the summary, the section card says **A saved
version controls this summary**, the textarea is disabled, and **Detach**
materializes the pinned text into this CV and unpins it. Per-CV basics (name,
contact details) are deferred to your profile — edit them there; there is no
half-basics drawer.

### Editing your profile from here

Items on the CV are references to profile data. **Edit in profile (changes
every CV)** asks for confirmation before opening the profile entry, because
editing there changes every CV that uses it. To change only this CV, edit the
drawer fields instead.

### Bullets

The bullets editor stores up to the opening section's **max_bullets** (default
**8**), and the copy tells you exactly how many print: **Up to N bullets print
on this CV**. **Add bullet** stops at that cap, so a line you add is a line
that prints. **Generate bullets** drafts additional lines with AI; they land as
editable text you still save yourself, and nothing is applied without your
Save. Saving writes a CV-local `achievements` override — the profile item's
bullets never change.

### Saving for reuse

**Save as reusable version** stores the current description and bullets as a
named saved version in the variant library, so another CV can pin it later.
This is an explicit action; a normal drawer save does **not** create a saved
version.

## CV-local edits versus a saved version

Ordinary drawer edits are **CV-local** — they live only in this document. If
a saved version is pinned to the item, the drawer explains that **editing
detaches a copy — the saved version stays unchanged**. On the first save the
app copies the pinned description and bullets into this CV's own override and
then unpins, in that order; a failed unpin leaves the copied text stored, so a
retry loses nothing and the saved version itself is never mutated.

The drawer's **Saved versions** list shows every saved version that covers the
item. From there you can:

- **Use on this CV** — pin that saved version to this item.
- **Edit saved version (affects every CV using it)** — open the shared editor;
  the warning is deliberate.
- **New saved version** — open the saved-version editor for a fresh one.

Only one saved version can be pinned per item. See
[Variant library](cv-variants.md) for the library view, staleness and orphans.

## The skills manager

The Skills section card is the **single place** to choose and order skills.
It lists every profile skill, grouped by category, with a checkbox per skill:

- **Check** a skill to include it on this CV; **uncheck** to exclude it. The
  change is written surgically and keeps working after you toggle other items
  in Context.
- **Order** by dragging, with **↑/↓**, or keyboard **Home/End**; the order is
  what the preview, PDF, DOCX, Markdown and ATS exports print.
- If the section was generated with an **AI-selected subset**, a banner says
  so and **Manage all skills** clears that subset so the full list is yours to
  arrange.
- The section holds at most **40** skills. At the ceiling a hint says "40 is
  the maximum per section — split into two sections", pointing you to add a
  second Skills section rather than silently dropping skills.

The skills truth is the per-CV context selection plus the section's order;
see [Context and precedence](cv-context-and-precedence.md) for the per-mode
rules.

## Undo, saving and conflicts

- **Undo/Redo** in the toolbar walk back and forward through editing steps
  (reorders, inclusions, block changes). Removing an item or section also
  shows an **Undo** notice.
- **Autosave** persists block and context changes. The drawer's Save commits
  the field patch; the footer shows **Saving…** then **Saved**.
- If a save fails, the drawer shows **Not saved — Retry**, which recomputes the
  pending edit from the fields on screen and re-fires the write without
  discarding your edited text.
- If the CV changed in another tab, the save answers a **conflict**: the
  banner says **This CV changed in another tab — Reload**, names the server
  version's title and time, and offers **Reload** (adopt the server's state) or
  **Keep editing**. The drawer shows the same alert and both choices. Keep
  editing adopts the server's `updated_at` as the new save base while leaving
  your local edits on screen, so the next save succeeds instead of conflicting
  again. The footer **Not saved — Retry** stays available after Keep editing,
  and the retried save is recomputed — never a stale payload.

## Versions and restore

Each saved version is immutable. Open **Versions** to compare a saved version
with the current document in two frames and restore it in one click. A restore
reproduces that version's text, section order, context selection and pins —
for items that are still in your profile. Items deleted from the profile since
then are skipped rather than resurrected.

## Templates, design and visual selects

The **Design** tab opens with a compact template trigger: a first-page
thumbnail, the template name, whether it is a bank template or your own copy,
and whether it is ATS-safe, plus a chevron. It opens the gallery, which
previews templates **with your own data**; each gallery card keeps a
**Customize** action that opens the template editor. Two templates can be
compared side by side.

Design controls that are easier to recognise visually use a **visual select**
instead of a plain dropdown: section-heading icons, date formats, skills
display styles, and item source/experience/achievement kinds show a glyph or a
sample in the trigger and the list. Plain-text choices keep the native select.
Ranges in the editor match the backend's validation bounds, and config changes
autosave and stay undoable. The printed-page visual review shows the actual
rendered pages.

## The copy you will see

| Concept | Label in the UI |
|---|---|
| profile data | **Profile** |
| this document | **This CV** |
| a per-CV edit | **This CV only** / **Edited for this CV** (only when true) |
| reusable saved text | **Saved version** |
| apply saved text | **Use on this CV** |
| reset a field | **Use profile text** |
| reset a field owned by a saved version | **Reset — detaches saved version** |
| remove an item | **Remove from this CV** |
| hide a section | **Hide section** |
| save failure | **Not saved — Retry** |
| the drawer | **Edit {{name}} for this CV** |
| detach a pinned item | **Edit this copy** |
| edit the shared version | **Edit saved version (affects every CV using it)** |
| save for reuse | **Save as reusable version** |
| edit the profile | **Edit in profile (changes every CV)** |
| conflict | **This CV changed in another tab — Reload** |
| a pinned summary | **A saved version controls this summary** |

## Related

- [CV Studio overview](cv-studio.md)
- [Context and precedence](cv-context-and-precedence.md) — what prints and why
- [Templates and design](cv-design-and-templates.md)
- [Variant library](cv-variants.md) — saved versions and pins
- [Feature catalog](features.md#cv-studio)
