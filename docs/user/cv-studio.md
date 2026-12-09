# CV Studio overview

CV Studio is Career Assistant's most mature surface: a complete CV workspace
where every AI action is grounded in your structured profile. Open it at
`/cv`; the builder for one CV lives at `/cv/:id`.

> Career Assistant is more than a CV builder, but if you are here for the CV,
> you are in the right place.

## Three ways to a CV

1. **From templates.** Start with a template from the versioned bank and edit
   it in the builder. See
   [Templates and design](cv-design-and-templates.md). Before the
   reference-banks pack is applied, the gallery shows a template-bank notice
   with a Data providers action.
2. **From an existing CV.** Upload your CV (PDF, text or photo). The original
   is preserved byte-for-byte and an OCR text layer is added; the AI intake
   pipeline turns it into a **review-first draft** you confirm item by item
   (see [Onboarding and your profile](onboarding-and-profile.md#import-an-existing-cv)).
3. **On-demand AI generation.** Generate a whole CV from your profile in one
   shot: pick context sources and preferences in a modal, and a LangGraph
   draft flow plans and writes the CV with per-section fallbacks. It lands in
   the builder with an automatic restorable version.

### The polish loop

On-demand generation includes a **polish loop** that critiques the *rendered*
pages — vision review plus ATS lint plus a deterministic coverage matrix — and
applies fixes through the same audited path as the copilot. You choose how
many rounds to run (1–12). If a style brief keeps failing, the loop can
**escalate it to the AI template designer**. An **enrich step** fetches a few
of your own linked pages (GitHub repos, portfolios) on demand to ground the
descriptions.

## How a CV is assembled

A CV is never one copy of your profile. Five layers meet in the rendered page:

1. **Your profile** — the typed source of truth for every CV.
2. **This CV's context** — which profile items may print, and in what order.
3. **Saved versions** — reusable item text you pin onto this CV.
4. **This CV's edits** — text and bullets that exist only in this document.
5. **The template and its block settings** — sections, design tokens, layout.

Precedence is always, **per field**: saved version → this CV's edit → profile
source. The [Context and precedence](cv-context-and-precedence.md) page works
through this with examples; [Editing a CV](cv-builder-editing.md) covers the
workspace itself.

## The builder workspace

The builder (`/cv/:id`) is a full-bleed workspace with a toolbar, the live
canvas and an inspector. The inspector has three tabs, ordered
**Sections → Context → Design** (cover letters default to Context, where the
brief lives). One-off AI actions live in the toolbar next to **Ask AI**, and
read-only reports open from their toolbar chips — they are not tabs.

- **Sections** is where you edit. Each section card lists the items it prints;
  each row has drag/keyboard ordering, **Remove from this CV** and one **Edit**
  action that opens the item drawer. The Skills card is the single place to
  include, uncheck and order skills. Add a section from the sticky **Add
  section** control, or one-click a **Suggested for you** source.
- **Context** is the profile library: what exists, and which of it may appear
  on this CV. Its item rows open the same drawer and link to the profile entry.
- **Design** is one place for the template, style tokens, photo and printed
  review. The compact template trigger shows a first-page thumbnail, the
  template name and whether it is your copy and ATS-safe; it opens the gallery,
  whose cards keep **Customize**.
- **The canvas is a preview.** It is print-exact but sandboxed and read-only:
  clicking it does nothing, and there is no row-to-canvas highlight. The line
  "Preview is print-exact; edit in the list" sits above it. Editing happens in
  the section list and the drawer.

The **copilot** operates the builder for you (see
[Chat and proposals](assistant-chat.md#the-builder-copilot)).

## See also

- [Editing a CV](cv-builder-editing.md) — section rows, the item drawer, the
  skills manager, undo/save/conflicts, versions and the copy you will see.
- [Context and precedence](cv-context-and-precedence.md) — inclusion,
  profile-vs-CV, saved versions and worked examples.
- [Templates and design](cv-design-and-templates.md) — the template bank and
  the design-token editor.
- [Variant library](cv-variants.md) — reusable saved versions and pinning.

## Honest limits

- **The canvas is preview-only.** It cannot be edited in place and does not
  highlight the list row you are editing; the list is the editor.
- **A new CV starts from the template's own sections.** A default "starter
  skeleton" for a brand-new CV is deferred; until it ships, use **Suggested
  for you** to add the profile-backed sections you want. (The generated
  on-demand path still assembles a full draft.)
- **A saved version is content-read-only in Context.** Its row exposes the
  explicit **Use on this CV** star and unpin, but text editing happens in the
  item drawer or the saved-version editor — never inline.

## Honesty tools

- **ATS lint** with a one-click score report, opened from the toolbar's ATS
  score chip.
- **Parser view** ("What a parser sees", beside the ATS chip) — prints your
  current CV through the same engine as the PDF export and shows, verbatim,
  **what our own extractor reads back**: each printed page's text with its
  line count, plus deterministic findings — a missing text layer
  (image-only export), contact details that did not survive extraction,
  welded (joined) lines, a section order that deviates from the reading
  order, pages over budget and empty pages. It is read-only, creates no
  version and runs no AI; the panel says explicitly that this is **our
  extractor reading our printed PDF — not a simulation of any ATS
  product**. There is no score on this surface. Without the optional print
  engine the read answers 503 and the panel shows the same "not installed"
  message as the PDF export.
- **Page-count meter** with over-budget warnings. The **printed PDF is the
  page-count truth** (measured by a real print engine), not an estimate.
- **Versions** compare the saved version with the current document in two
  frames and restore in one click; restore reproduces the text, order,
  context and pins of that version for items still in your profile.
- **Exports** to PDF, DOCX, Markdown, JSON and ATS text.

Drafts announce "review before exporting" — the app never pretends an
unfinished CV is ready.

## Listing at a glance

Every CV card in the studio carries a **first-page thumbnail** printed by the
same engine as the PDF (downscaled and cached per edit), and the whole card
opens the CV. The list shows exactly your CVs — imported source files live in
the import workspace, not here.

## Tailoring from a posting: the kit

The tailor action ("Tailor to posting" with its must-have coverage) also
has a posting-side entry point: the [application kit](application-kit.md)
(`Tailor & apply` on a posting) shows the same evidence-first requirement
report and runs the **deterministic** comparison — missing sections and
covered/missing levels as review cards that open the right CV here. The
kit never writes into your CV and never drafts with AI; the writing
proposals stay in the builder, where every one is a draft you approve.

## Related

- [Application kit](application-kit.md)
- [Cover letters](cover-letters.md)
- [Feature catalog](features.md#cv-studio) — the exhaustive list
