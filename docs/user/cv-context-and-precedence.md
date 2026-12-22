# Context and precedence

Every CV is drawn from your profile, but you decide what this CV may use and
how it differs. This page explains that contract: the **Context** tab, the
inclusion rules, profile-versus-CV ownership, saved versions, and the
precedence that decides which text prints. For the mechanics of editing, see
[Editing a CV](cv-builder-editing.md).

## What Context is (and is not)

The **Context** tab is the profile library for this CV. It answers **what
exists** — every resolvable profile item across contact header, objective,
work experience, projects, volunteering, education, certifications,
achievements, skills, languages and interests — and which of it may appear on
this CV.

The **Sections** tab answers **what this CV prints and in what order**. It
lists only the items that are already included. The two views are deliberately
not two copies of the same tree:

- Context rows open the item drawer and link to the profile entry; they are
  navigation and ownership.
- Section rows reorder and remove included items; they are the print list.

The Context tab shows a coverage summary ("N / M items on the CV") and group
pills with an `included/total` count. A group header is a tri-state checkbox:
include all still-available items, clear them, or a mixed state.

## Inclusion: three modes

A CV stores one selection with a **mode** plus `include` and `exclude` lists.
The mode decides how the lists are read:

| Mode | An item prints when… |
|---|---|
| `all` | it is not excluded (everything else is on) |
| `none` | it is explicitly included |
| `custom` | it is included and not excluded |

**Exclusions always win** — an excluded item never renders, even if it is also
included. This is why a single context writer keeps the truth consistent: a
toggle never rewrites the whole selection, and pins and the other dimension
survive.

Per-mode transitions when you check or uncheck an item:

- **`all`** — check removes an exclusion; uncheck adds one.
- **`none`** — check adds an inclusion; uncheck removes it.
- **`custom`** — check adds to `include` and removes from `exclude`; uncheck
  removes from `include` and adds to `exclude`.

The Skills manager and the Context row both write through the same per-item
transition, so editing skills on the section card is the same truth as
toggling in Context.

## Skills: inclusion, subset and order

Skills have a single inclusion truth (the per-CV context selection) plus an
optional AI relevance subset and an order:

- The **Skills section card** lists every profile skill, grouped by category,
  with an include checkbox. Checking and unchecking use the per-mode rules
  above.
- **Order** is the section's own list and is what every export prints.
- Some generated drafts use an **AI-selected subset** (`selected`). A banner
  says "This section uses an AI-selected subset" and **Manage all skills**
  clears it, so you can arrange the full list instead of a hidden subset.
- A Skills section holds at most **40** skills. At the ceiling the editor says
  "40 is the maximum per section — split into two sections", so you add a
  second Skills section instead of the app dropping skills silently.

## Profile vs this CV

The profile is the source of truth. Each CV may differ from it without editing
it:

- **Profile** — your structured data. Editing it changes every CV that is not
  overridden.
- **This CV's edit** — a per-document patch for one item's fields or bullets.
  It never changes the profile and never affects another CV.
- **Saved version** — reusable item text you pin onto a specific item on a
  specific CV. It is shared across CVs, so editing a saved version affects
  every CV that uses it.

Precedence is always, **per field**:

```text
saved version  >  this CV's edit  >  profile source
```

- A pinned saved version owns its fields even when an older CV-local edit
  exists.
- A CV-local edit wins over the profile until you reset it with **Use profile
  text**.
- Bullets are their own CV-local layer (the typed `achievements` override), so
  editing bullets does not change the description and vice versa.
- A write to a field owned by a pinned saved version is refused in the drawer;
  edit the saved version or detach the pin first. Detaching copies the pinned
  text into this CV and leaves the saved version unchanged.

## Worked examples

**Change the employer name or dates for one application.** Open the item from
the section or Context row, edit Title/Organisation/Start/End in the drawer
and Save. The preview, PDF and other exports show the new values; the profile
workspace is unchanged; the field now shows **This CV only**, and **Use
profile text** on that field restores the profile value.

**Rewrite only the description.** Edit the Description field in the drawer.
The bullets still print underneath; changing one layer does not touch the
other. Reset the description without touching the bullets.

**Replace the bullets.** Edit or add lines in the Bullets list and Save. This
writes a CV-local `achievements` override. The drawer edits up to the section's
printed cap (default 8) and says **Up to N bullets print on this CV**, so every
line you can add is a line that prints. Choose **Save as reusable version** only
if you want other CVs to reuse them.

**Pin a saved version, then tweak it.** In Context or the drawer, **Use on
this CV** pins the saved version. The drawer shows its fields as **Saved
version**. The first edit detaches a copy into this CV (description and bullets
included) and unpins; the saved version is untouched. To change the shared
text itself, use **Edit saved version (affects every CV using it)**.

**Uncheck a skill in a generated CV.** The CV was generated with mode `all`,
so unchecking adds an exclusion. Later Context toggles do not erase it because
they write surgically. If the CV starts in mode `none`, checking adds an
inclusion; in `custom`, checking adds to `include` and removes any exclusion.

**Restructure a CV.** Add a second items section (or duplicate one) and give it
a different source or kind filter. The two sections keep their own items,
order and `max_items`; the page meter updates. Removing an item from one
section excludes it from the CV, because inclusion is CV-wide.

**Set the section order and caps.** Each section has its own `max_items`
(items sections up to 30, a Skills section up to 40) and prints its own
bullets cap. Order lists hold up to 200 ids, tolerate ids of deleted profile
items, and mean "these first, then the remainder" — so a deletion never breaks
the list.

## Saved versions and staleness

Saved versions live in the [variant library](cv-variants.md) (`/cv/synth`).
Each cites the profile item it was built from and a content hash:

- When the source item changes, the saved version is flagged **stale**.
- When the source is deleted, it becomes an **orphan**.
- A stale or non-applicable pin is marked amber ("not rendering") rather than
  silently falling through to another variant.

## Limits worth knowing

- **40** is the maximum skills per section; split into two sections beyond it.
  Items sections cap at **30** items; both order lists cap at **200** ids.
- Bullets are edited up to the section's own `max_bullets` (default **8**); the
  drawer copy says **Up to N bullets print on this CV**.
- **Per-CV basics are deferred to your profile.** Name, contact details and
  links are profile-owned; edit them in the profile, not in a CV drawer.
- A pinned saved version also owns the summary: the section card says **A saved
  version controls this summary** and **Detach** returns the text to this CV.
- Switching a whole Context group on or off is one selection replacement, not
  one write per item; pinned variants survive it.
- Restoring a version brings back its text, order, context and pins for items
  still in your profile; items deleted since are skipped.
- The generated on-demand CV is fully assembled; a brand-new **blank** CV has
  no default starter skeleton yet — use **Suggested for you** to add
  profile-backed sections.

## Related

- [CV Studio overview](cv-studio.md)
- [Editing a CV](cv-builder-editing.md) — the drawer, rows and skills manager
- [Variant library](cv-variants.md) — saved versions and pins
- [Feature catalog](features.md#cv-studio)
