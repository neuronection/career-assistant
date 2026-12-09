# UI conventions

The app's product surfaces follow one modern design language, introduced
with the CV Studio workspace (2026-09). **Read this before
building or restyling any page** — the goal is that every new surface
looks like it belongs to the same product.

## 1. The workspace pattern (app-like pages)

Pages that are "tools" (CV builder `/cv/:id`, template style editor
`/cv/templates/:id`) render **full-bleed workspaces** instead of the
centered `max-w-7xl` column:

- `Layout.tsx` keeps a route allow-list (`useMatch`) of full-bleed
  paths; those render `flex min-h-0 flex-col … lg:h-full` so panes
  scroll independently and the page owns the full viewport height.
- **Analytics workspaces** are the second full-bleed class:
  `/postings/stats` (Market intelligence) owns the viewport width the
  same way, because a dashboard's value is density — KPI rows, wide
  tables and a 24-column heatmap. Content pages stay centered. The
  page root carries `ca-workspace`/`ca-mi` (`container-type:
  inline-size`) and the layout flips on the **page's own width**, never
  on viewport `lg:` (the chat dock steals width without moving the
  viewport):
  - **Compact (`< 40rem`)** — filter segments live behind a **Filters**
    button (modal sheet with the active-count badge); tabs scroll
    horizontally with an edge fade; KPIs are 2 columns; cards stack;
    charts keep a reserved 180 px; data tables render their top rows as
    cards with a "view all" expansion; the heatmap is Data-first with a
    sticky weekday column.
  - **Medium (`40–64rem`)** — the same sheet via the Filters button;
    KPIs 3 columns; cards 2 columns; tables scroll with a sticky first
    column.
  - **Wide (`≥ 64rem`)** — the full inline filter bar; KPIs 6 columns;
    cards 2–3 columns; full tables; the full heatmap grid.
  Touch targets are ≥ 44×44 px, no hover-only affordance, and every
  chart keeps its Chart⇄Data twin. The pywebview desktop minimum is
  640×480, so the compact band is a real product size, not a phone
  afterthought.
- Structure: **toolbar row → pane grid** (context | canvas hero |
  inspector; two panes for the template editor). Rail widths are
  per-page via the `ca-ws-grid` CSS var: default
  `minmax(260px,340px)`, `ca-ws-grid-narrow` `minmax(230px,280px)`
  (CvBuilder inspector), `ca-ws-grid-wide` `minmax(330px,400px)`
  (template editor side).
- Panes are rounded
  `border border-[var(--as-border)]` cards; the canvas pane is the hero
  (largest, live preview). **Elevation is a three-step ladder**: workspace
  panes are *sunken trays* (`bg-[var(--as-muted)]`),
  cards/inputs inside them float on `--as-surface`, popover-grade
  elements use `--as-surface-raised` — never give a tray and its
  contents the same background. The token ladder
  (`muted` tone-100 → `surface` tone-50 → `surface-raised` tone-0)
  already encodes this.
- Below the container breakpoint, a **pane switcher** (segmented
  buttons, `data-testid="pane-switcher"`) toggles one pane at a time —
  every feature stays reachable on tablet/mobile. Panes render with
  `` `${active ? "flex" : "hidden"}` `` plus the `ca-ws-pane` class so
  CSS decides. **Responsiveness is container-based, not viewport-based:**
  the workspace root carries `ca-workspace`
  (`container-type: inline-size`); `ca-ws-grid` / `ca-ws-switcher` /
  `ca-ws-pane` flip their layout in an `@container (min-width: 48rem)`
  block in `index.css` (after the utilities — cascade wins). Viewport
  `lg:` classes cannot see the chat dock stealing width from the page
  column, container queries can. Experience/Education/Interviews are
  the reference pages. The same rule drives the library
  `SettingsShell` (Profile/Settings rails): its chip-row ↔ rail modes
  key off the shell's own width.
- The inspector has **three tabs**, ordered Sections →
  Context → Design with **Sections as the default** (cover letters
  default to Context, where the brief lives) — each a real workspace;
  one-off AI actions are NOT a tab
  (they live in the toolbar's `AiToolbarCluster` next to "Ask AI") and
  read-only reports are NOT tabs either: the lint report opens from the
  toolbar's ATS score chip (`ats-chip` → popover with score, pass/warn/
  fail summary and the checks list). The switcher is a **segmented
  control with a sliding thumb** (`.cv-tab-thumb` in
  motion.css, proper `role="tablist"` + roving-focus arrows) — never a
  dropdown: tab state must be visible at a glance. The Context panel
  follows the same rule: a coverage summary strip
  (`context-summary`, "N / M items on the CV"), group pills showing
  `included/total` (accent-tinted when fully included), the library
  `CheckIndicator` for the tri-state group header (role=checkbox with
  `aria-checked="mixed"` — never a switch), and empty groups surface
  their hint without expansion. The checkbox is a real SIBLING of the row
  (never an `input` inside a label that wraps buttons). **Context is now
  navigation + ownership, not a second content editor:** a focusable item
  row opens the item drawer (`context-open-drawer-{source}:{id}`), and an
  external-link opens the profile entry with `?focus=`
  (`context-open-item-…`). The old inline pencil and bullets editor are
  gone. `VariantsForItem` stays as a content-read-only version sub-row
  with the explicit **Use on this CV** / unpin star and stale/orphan
  badges — no inline text editing.
- **Sections is the editor.** Each section card is a compact strip:
  drag handle, type icon, inline title, hide/show eye and a **⋯** menu
  (move/duplicate/remove). Visual actions are **32px** (`h-8 w-8`) with a
  **44px** hit area (`after:-inset-1.5`); the disclosure shows
  **`Settings2`** when collapsed and **`ChevronDown`** when open, and a
  collapsed card keeps a one-line summary with a tooltip. A sticky
  **Add section** (`BlockTypePicker`) and a **Suggested for you** row
  (one-click profile-backed sections with counts) sit at the top of the
  list. An items section renders its included items as rows —
  drag/↑↓/Home/End, **Edit** (opens the drawer), **Remove from this CV**
  (context exclude) — and a Skills section renders the skills manager
  (include checkbox per skill, order, category grouping, AI-subset banner,
  40-per-section hint). Item rows wrap their actions below a two-line label
  at narrow widths (`.ca-list-row`; the 258px rail and 390px mobile);
  skills rows stay one line with a shrinkable label.
- **The item drawer is the one content editor.** A single `PanelModal`
  (`item-drawer`): title, org, start/end, rich description, bullets, with
  per-field Profile / This CV only / Saved version badges, per-field
  **Use profile text**, saved-version actions and an explicit
  "Edit in profile (changes every CV)" confirmation. Its footer is a fixed
  opaque `--as-surface-raised` bar (`item-drawer-footer`) while the body
  scrolls under it. The drawer is full-screen below `sm`.
- "How my CV looks" lives in ONE Design tab — a compact template trigger
  (40px `CvThumbnail`, title, bank/owned + ATS meta, chevron) that opens
  the gallery, Style section (tokens + page size), profile photo (resume
  only), printed review — over a pinned Apply/Reset footer
  (`design-scroll` scrolls, `design-footer` stays). Design controls that
  are easier to recognise visually use `VisualSelectField` (heading icons,
  date samples, skills display, item source/kind) with a glyph/sample in
  the trigger and list; plain text keeps the native select. Never split a
  single mental task across tabs; never give ephemeral actions or passive
  reports a persistent pane — toolbar chip/button + popover or modal,
  matched to content weight.
- Content pages (lists, dashboards) stay in the centered column.

## 2. Shared primitives — never re-roll controls

`components/cv/formPrimitives.tsx` is the control vocabulary (extracted
so the builder and the template editor share one source):

- `ToggleRow` (animated `as-switch`), `StepperRow` (clamped −/+ with
  `aria-label`s), `SegmentedRow` (pill radio group), `ChipTogglesRow`,
  `SelectField`, `RangeField`, `FieldLabel`.
- Ranges in steppers **must match the backend pydantic `ge/le` bounds**
  client-side; config changes autosave through the standard debounced
  patch and remain undoable.

Pickers/cards that follow the same recipe:

- `BlockTypePicker` — "Add X" opens a popover grid of **cards with mini
  schematic previews** (`TypePreview`), icon + name + one-line
  description; extend with `extraTypes` instead of adding raw selects.
- `SectionsPanel` — the card pattern for ordered lists: a
  two-zone card — header row (drag handle with ArrowUp/Down keyboard move,
  accent icon tile, rename-in-place title for every kind that supports a
  `title` prop, always-visible eye → overflow `⋯` menu (move/duplicate/
  remove) → chevron) over a muted **config summary strip** (`summaryFor`,
  e.g. "Work Experience · List · Jan 2025 · max 10"); hover-reveal actions
  are banned here — discoverability over hover. The chevron (or the custom
  text "Edit" toggle) expands a `cv-collapse` config region grouped with
  small field-set labels ("Content" / "Display" / "Container"). A
  block-level `hidden` flag (the `area` precedent, renderer + exports +
  lint honor it) drives the eye toggle; hidden cards render dimmed with a
  "Hidden" summary. When the active template is sidebar-layout, the panel
  switches to an **area-grouped** variant: solid group shells
  with a header row (icon, label, count pill, compact "+" opening the
  picker with `presetArea`), dashed accent border only while a drag hovers,
  and drop-target styling — sections drag across groups to reassign; the
  top Add-section picker keeps the "Add to" area toggle.
- Cards use tokens everywhere; hover = accent border + surface-raised.

When a second family app needs the primitives, promote
`formPrimitives.tsx` / `BlockTypePicker` into `@neuronection/assistant-ui`
(two-app rule) — they are on the promotion-candidates list.

### 2b. The intake review pattern

CV import (`components/intake/`) renders extraction drafts as grouped
review cards: section header with a tri-state select-all, per-item
`CheckIndicator`, confidence pill (`cv-intake-pill-{high,medium,low}`),
and the verbatim evidence quote — review-first, nothing applies without
a tick. Selections are controlled (`section → true | indices`); reuse
this recipe for any future extraction-review surface (posting extract,
university parse). Status-bearing sections (education, experience,
certifications, awards — `STATUS_SECTIONS` in `CvStatus.tsx`) carry a
per-item Draft/Active chip next to the confidence pill, plus the
review footer's global "Active items / Save as drafts" segmented
(`cv-intake-apply-mode`); the backend payloads are `selections` +
`drafts` (section → true | indices), **applied items are ACTIVE by
default — the review ticks are the user's approval**. The basics
section is field-granular (`BasicsReview` in
`SuggestionReviewList.tsx`): each contact field renders its own row,
and where the profile already holds a different value the row turns
amber with "Now: …" and an explicit Keep/Replace segmented control
(`basics-decision-{field}`; default Keep, sent as `basics_overwrite`
on apply) — never silently overwrite existing profile data, and reuse
this field-level conflict recipe for any future merge surface. The
same list renders in `readOnly` mode (no
checkboxes/counts, pills + evidence kept) — the browse view of what a
processed CV contained on the per-CV detail route
(`/profile/import/:id`, clickable from the history rows), together
with the apply report and a "Landed in your profile" row of deep
links (`cv-applied-link-*`) driven by the `cv_intake_applied`
ledger surfaced on the draft endpoint's `applied` field; the link
map lives in `CvDraftViewer.APPLIED_ENTITY_LINKS`. Shared CV
status vocabulary (`StatusChip`, `statusLabelKey`, `reportSummary`,
`ReportLines`) lives in `components/intake/CvStatus.tsx`; the Profile
overview's import panel (`import-cv-panel` with a live
`import-cv-status` line) consumes the same label keys.

### 2c. The item-card density pattern (2026-09)

Any surface that renders a *list* of items (a HITL proposal's diff rows,
an experience/education card, a profile summary card) is either
**compact** or **full** — one vocabulary, never a per-surface ad-hoc cap:

- **`density: "compact" | "full"`** is a presentational prop, no state.
  The library `chat-hitl` card (`HitlProposalCard`, `FieldDiff`,
  `FieldSummary`) takes it; app cards (`ExperienceItemCard`) mirror it.
  Default is always `full`, so a consumer that never passes it renders
  exactly as before.
- **The caller derives density from context, never from a user
  preference.** Chat: `variant === "page" ? "full" : "compact"`
  (`ChatWidget.tsx` → `MessageList` → `ProposalCards`), because the
  bubble/docked panes are space-constrained; the Preview modal is always
  `full`.
- **Compact truncates but never silently.** The library's `CappedRows`
  caps at 3 rows behind a "Show all N fields" expander
  (`data-hitl-action="toggle-rows"`); summary cards use a `+N more`
  link to the full workspace (experience group + education). A count
  badge tells the user how many exist.
- **Full shows everything the item carries.** For experience that means
  the un-clamped description, all achievements, every skill tag with its
  role/level, links, hours and on-site policy; for education, grade
  band, focus subjects, description and in-progress.
- **Links are user input.** Route every rendered URL through
  `safeExternalUrl` (`lib/url.ts` — absolute `http(s)` only, drops
  `javascript:`/`data:`/relative) and render
  `target="_blank" rel="noopener noreferrer"`. Anchors live *outside*
  the card's `<button>` — never nest an `<a>` inside a button.

### 2e. The item-card system (2026-10-28)

Every list surface that renders an item card (`/postings`, `/catalog`,
`/rankings`, `/companies`) uses the module in `components/cards/` — same
grammar, different content. The shell (`ItemCardShell`) owns the surface,
hover (accent border + `--as-surface-raised`), the single root `onClick`
(the title is a `<button>` **without** its own handler — its click bubbles;
action slots stop propagation), `density`/`data-state`, and the
`ca-item-card` container (the action column stacks by **container** width,
never a viewport breakpoint — the chat dock narrows the column).

**Metrics follow the card's own width**: one node
(`.ca-job-metrics`) renders the open-roles number + caption + salary as a
full-width inline strip on a narrow card and as the posting-anatomy rail on
the leading edge at a card container ≥ 26rem — CSS-flipped in
`index.css`, never a duplicated DOM, a `compact`-only branch or a viewport
breakpoint. **The catalog type floor is 11px**: kickers are 11px uppercase
(0.06em tracking), meta/footer 12px, the family line 12.5px, descriptions
14px clamped to three lines, and titles wrap to two lines instead of
single-line truncating. Chips never wrap internally — `SkillTag` and badge
chips are `whitespace-nowrap` with a `max-w-[12rem]` truncate guard, so
`fitChips` measurement stays honest.

Information is **three tiers**, never one chip soup:

1. **Spec slots** (`CardSpec`, `SPEC_ORDER`) — closed vocabularies in a
   canonical order, rendered as faint uppercase label + value, **no pill**:
   mode · level · contract · hours · salary · education · closes. A slot
   renders only when the value exists.
   - **Nominal values** (mode, contract, education) are plain text in one
     neutral tone with a small glyph that carries the mapping where the
     vocabulary has one (mode: globe / house / building — `MODE_ICON`) —
     never a per-value hue.
   - **Ordinal values** (level) use the intensity cue: a 1–5 dot scale in
     the accent (`seniorityScale`: intern 1 → senior 4, lead/principal 5),
     rendered by `CardSpec` as `spec-scale-{key}` with `data-filled`.
   - Hue is reserved for **state** (fit band, warning, closed) and for the
     skill **heat ramp**: "amber" must never mean both "hybrid" and
     "closing soon".
2. **Tags** (`ChipRow`) — open vocabularies only (skills, interests,
   industry tags). Skills render **all** of them, server-ordered
   must-have → nice-to-have → bonus → level → label; the row clamps to
   **two rows** and the **last chip of row two is `+N`** — the count of
   the rest, which is also the expander. Measurement is width-based
   (`fitChips` + `ResizeObserver`); hidden chips stay in the DOM (sr-only)
   for search, print and screen readers. **No fade/mask** on the clipped
   row: a faded second row reads as disabled.
3. **State markers** (`CardState`) — binary facts as a compact icon (+
   optional label), never a pill: **seen** = one muted double-check in the
   kicker plus a 3 px neutral rail on the card's leading edge
   (`[data-seen="true"]::before` in `index.css` — a read marker, not a
   state hue: accent stays hover/interactive and fit bands stay the only
   colour language; unseen renders nothing, the normal state is silent,
   and cards are never dimmed). While unseen, the *same kicker slot*
   carries the `posting-mark-seen` action (a quiet text action with an
   accent check) — state and action share one slot, so clicking it turns
   the slot into the seen mark in place; seen is one-way (no un-see
   endpoint), which is why it is not a toggle. **closed** =
   neutral lock + close date tooltip,
   with the whole card desaturated via `data-state="closed"` (tokens, not
   `filter: grayscale`, so contrast holds) and Apply disabled; saved /
   applied ride the kicker; **partial details** = info dot (extraction
   confidence, never "unread"); "closes in n d" is a spec slot while the
   posting is still open.

**Scores** are one component family: `ScoreBubble` (SVG ring, banded by
`scoreTone`; numeric sizes — 40/44/52/72 in use) and `ScoreBreakdown`
(dimension bars, banded or neutral; `defaultWeight` hides the neutral
weight, `alwaysShowWeight` keeps every weight) — never a naked number.
**Org identity** is `OrgAvatar` (deterministic initials tile, no external
favicons — CSP) + a `/companies/:key` link; its tint pairs are inline
data-driven swatches, the documented exception to the token-only rule.

**Skill chips** (`SkillTag`) carry one number as heat and nothing else:
the 1–10 requirement (or, where supplied, the per-skill match) as a 6 px
bullet — **cold** 1–3 (`--as-muted-fg`), **warm** 4–6 (`--as-warning`),
**hot** 7–10 (`--ca-heat-hot`) — plus the number. Priority is **not**
rendered on the chip: it lives in the order and in the detail page's
group headings. Unmapped skills get a dashed border (data quality, not
ranking).

Testids are contracts: `posting-card`/`posting-details`/`posting-title`/
`posting-apply`/`posting-save`/`posting-hide`/`posting-mark-seen`/
`posting-provenance`/
`posting-coverage`/`posting-seen`/`posting-closed`/`posting-partial`/
`posting-details-pending`, `job-card`/`job-title`/`education-chip`,
`scores-{code}`/`breakdown-toggle-{code}`/`compare-add-{code}`,
`score-ring` (the bubble), `fit-breakdown`, `match-card`/`match-score`,
`skill-tag`/`skill-heat`. Assert `data-tone`/`data-heat`/`data-score` —
never colour classes.

## 2a. The profile section-card pattern (2026-09)

Profile data entry (profile page `/profile`, onboarding wizard
`/onboarding`, assessment reuse) renders **one shared set of section
components** — `components/profile/sections/*Card.tsx`. A card owns its
draft; no page keeps a parallel form state. Never reintroduce a
page-local form for a profile section.

- **`ProfileSectionCard`** — the card shell: title, description,
  completeness dot (`complete`), save-state indicator
  (`Saved ✓ / Saving… / Unsaved changes / Couldn't save`), and
  `variant="page" | "onboarding"` (onboarding drops the border and adds
  guiding copy). `data-testid="profile-section-{name}"`.
- **`useSectionDraft`** — draft + dirty tracking + debounced autosave
  (500ms, timer cleared on unmount — the builder's pattern).
  `mode="autosave"` on the profile page; `mode="manual"` in the wizard,
  where "Save & continue" flushes via the card ref
  (`SectionCardHandle.save()` returns `false` when invalid so the
  wizard can block). Payloads are **structured section objects** —
  never JSON strings.
- **Save semantics**: profile sections autosave (per-section PUT
  partials); discrete records (experience entries, skills) use explicit
  saves. Untouched drafts never PUT (payload-JSON comparison).
- **Validation**: tiny plain-function rules (`requiredRule`,
  `emailRule`, `rangeRule`) exported from `formPrimitives.tsx`; errors
  render in `FormRow`/field `error` slots and gate autosave. Bounds
  mirror the backend pydantic `ge/le`.
- **Option vocabularies** (stages, education, GPA bands, languages,
  conditions, work scales) live once in
  `components/profile/sections/options.ts` — the wizard, profile and
  any future surface must import from there, not re-declare labels.
- **Skills are open vocabulary**: skill pickers use the library
  `allowCreate` combobox rows (`Add skill "…"`), slug free text with
  `lib/slug.ts`, and rely on the backend find-or-propose contract
  (unknown keys become `proposed` rows — `PUT /me/skills` and
  experience items alike). Selecting from the picker adds immediately
  (profile: level 5, no extra button); picking an already-listed skill
  never resets its level.
- **Profile page layout**: the library `SettingsShell` two-pane with a
  sticky rail (`data-testid="section-rail"`), completeness dots per
  entry (nav `trailing` nodes), and `#/hash` deep links per section.
  Experience appears as a summary card linking to
  `/profile/experience` — editing lives only in the experience
  workspace, which has no top-level sidebar entry.
- **Catalog tree layout**: the `/postings` page template. The
  page body carries `ca-stats-page`; `.ca-stats-cols` renders filter rail |
  results | recent searches — one column below 64rem of page width, where the
  filter card stacks above the results and the recent panel follows them
  (container query; never a `lg:` switch). The left
  `ca-stats-rail` is the **one family surface**: its `Job family` section
  carries the facet counts and a select/clear cycle (families are
  include-only — the subtree parameter has no exclude), and the `family` URL
  parameter keeps its meaning so old links still filter. The rail uses the
  shared filter template (§2k) — its header owns the active count and
  `Clear all`, and its always-visible search field owns the catalog query.
  The middle column carries `ca-card-page`, drill chips for the active
  family's children (`catalog-subfamilies`), the result-count/active-chips/
  sort strip and
  `.ca-card-grid` (1 → 2 at 32rem → 3 at 54rem of the RESULTS column, not
  the viewport; on `/catalog` that is 2 cards of ≈340px in the three-column
  mode at 1440px and 3 of ≈320px when the page stacks at 1280px). The right
  rail is the shared `RecentSearches` panel: at
  most four real records, `filters only · 0 results` rows pruned, nothing
  rendered when empty. No viewport column classes (`sm:`/`lg:`/`xl:`) on the
  page; the type floor and chip rules live in §2e.
- **Experience workspace** (`/profile/experience`, full-bleed, nested
  under Profile): master-detail
  rail + editor pane, `pane-switcher` below `lg` with focus moved into
  the target pane, optimistic save/delete with an `UndoNotice` (8s;
  undo re-POSTs the held snapshot → new id), dirty-guard
  `ConfirmationModal` on switches, collapsible derivation panel with an
  explicit Apply. Testids: `experience-list`, `experience-editor`,
  `experience-item-{id}`, `add-experience`, `save-experience`,
  `delete-experience-{id}`, `undo-experience`, `derivation-panel`,
  `apply-derivation`.
- **Workspace list mechanics (both workspaces)** — the §2l selection
  contract: `SelectionEntry` in the filter toolbar, `SelectionToolbar`
  above the list (Set active · Set draft · Delete, delete via a confirm
  modal + the multi-entry `UndoNotice`, undo re-POSTs each snapshot), and
  a per-card `CheckIndicator` outside the card's open-button (rendered
  only in selection mode). Card `Duplicate` re-creates from the same
  toIn/form snapshot with a "(copy)" suffix. Client-side `filters` (search
  / status segmented / kind or level `FacetChip` (library, `variant="inline"`,
  include-only) `{page}-search`,
  `-filter-{all|active|draft}`, `-kind-{value}`; empty state: "No entries
  match these filters.").
- **Experience kind groups** — with no kind chip selected, the
  experience rail renders collapsible per-kind group headers (counts,
  `experience-group-{kind}` + `-toggle-{kind}`); the kind chips switch
  to a narrow flat view. On the template side, the CV context engine
  registers a `projects` source and `items` blocks accept a `kinds`
  filter, so templates can split Work Experience / Projects sections
  without touching the data model.
- **Education workspace** (`/profile/education`, full-bleed, nested
  under Profile: the same master-detail recipe over the
  education/certification entities, with an entity toggle
  (Education | Certifications) in the toolbar. Editors follow the
  experience-editor shape: constrained `max-w-2xl` column, sticky
  header (title + status) and sticky save bar. Institution picker
  searches the universities catalog with `allowCreate` free-text
  fallback (selected ids persist as optional FKs); departments list
  only for the chosen catalog university. Testids: `education-page`,
  `education-toolbar`, `education-back`, `education-derived`,
  `education-entity-{education|certifications}`, `education-list`,
  `education-item-{id}`, `education-editor`,
  `certification-editor`, `save-education`, `save-certification`,
  `undo-education`, `add-education`.
- **Achievements tab**: the education workspace grows a
  third entity (`education-entity-achievements`) — same rail cards
  (kind icons, draft/source chips), same editor skeleton
  (`achievement-editor`, `save-achievement`), undo + dirty-guard
  shared.
- **Studio-adjacent editing**: `lib/entityLinks.ts` is the
  ONE map from CV context sources (and intake entity types) to profile
  homes, editor kinds and deep links — never build a second
  source→route table. The experience workspace accepts `?focus=<id>`
  and education `?entity=…&focus=<id>`: the entry opens in its editor
  with a one-shot accent ring (`experience-focus-highlight` /
  `education-focus-highlight`), params stripped on apply. The
  Studio's `EntityEditorModal` composes the extracted editors with
  their `EMPTY_*` forms/validators and kind presets per source
  (experience→job, projects→project, volunteer→volunteer); payload
  builders (`experienceToIn`/`experienceItemToIn` and the education
  triple) live next to the editors so page and modal cannot drift.
  Skills are card-backed (context item ids are taxonomy UUIDs, not
  user-skill row ids) — the modal hosts `SkillsCard` whole.
- **Interviews workspace** (`/interviews`, — top-level sidebar
  entry, not nested under Profile): master-detail over practice
  sessions. Rail cards carry status chips (library `Badge` variants:
  planned/active/completed/abandoned) and rubric aggregates; the detail
  pane is a constrained `max-w-2xl` column with the question-plan
  editor (reorder/remove with `plan-{up|down|remove}-{id}`, answered
  questions locked, `save-plan`) and the debrief panel
  (`debrief-aggregate`, `debrief-resources`, `retry-weak`). Practice
  hands off to the shared chatbot (`openInterviewChat` → docked mode) —
  the page never embeds its own transcript. Creation rides a modal
  (`add-interview`, `interview-kind`, `interview-job`,
  `create-interview`); the posting-detail CTA
  (`practice-interview-posting`) creates + starts + jumps straight to
  chat.

## 2f. Settings surfaces

Every settings page composes from the app kit in `components/settings/`
(never re-roll page-local cards):

- **`SettingsPage`** — icon + title + description + status chips, then an
  optional **in-page section rail** (sticky anchor nav; exists only ≥62rem
  of PAGE-column width — `ca-settings` container queries) and
  the content column (reading measure caps at 52rem ≥68rem so wide
  displays stay readable). `/settings` renders full-bleed (Layout
  allow-list) so those breakpoints engage on real displays; the shell
  is a flex child — width is explicit (auto margins would disable
  stretch), capped and centered at 100rem on ultrawide.
- **`SettingsSectionCard`** — icon tile, title, description, badge slots
  (incl. `adminOnly`), `summary` chip strip, `footer` actions, optional
  `collapsible` body (`cv-collapse`), `variant="danger"` for destructive
  zones. Testids `settings-section-{name}` (+`-toggle`/`-body`).
- **Hybrid save contract**: switches/toggles save instantly (optimistic
  via `useOptimisticToggle` — rollback + failure flag), forms save
  explicitly; every card carries a `SaveStateIndicator`
  (`Saved ✓ / Saving… / Unsaved changes / Couldn't save — Retry`,
  `aria-live`); drafts flow through `useSettingsDraft` (the profile
  `useSectionDraft` contract generalized — dirty tracking, payload-JSON
  compare so untouched drafts never PUT, unmount-safe debounce).
  Notices render IN the card that caused them; toasts only for
  cross-card events.
- **Navigation** (`config/settingsNav.ts`): rail display sections derive
  from the settings-map contract groups (app+user → Personal,
  ai/tools → AI & tools, automations → Automation, app+admin →
  Administration) via each item's `sectionKey`; `settingsMap.test.ts`
  pins both the derivation and the contiguous runs. The library
  `SettingsShell` renders the labels (chip mode hides them).
- **Scoped AI settings** (family decision record): `/settings/ai` is My
  AI Configuration (user scope) and `/settings/ai-admin` is Instance AI
  Configuration (`adminOnly`, system scope). Each page filters providers to its scope,
  pins provider setup and the Tasks scope, and the personal Tasks tab
  shows an inherited instance assignment rather than an "unassigned" row.

## 2f-bis. Assistant surface + composer slots

- Assistant surfaces are **user-invoked**: the assistant opens as the
  floating launcher by default. The docked side panel is an explicit,
  remembered choice; never make it the ambient default. The view switcher
  (bubble ↔ dock ↔ page) keeps the session.
- `ChatComposer.toolbarStart` / `toolbarEnd` are icon-scale slots. Prose
  notices (the dictation-unavailable gate, errors) render full-width above
  the input row (`suggestions` or the panel `banner`), never in a toolbar.
  The textarea's library `min-w-32` floor is the last line of defence.

## 2g. The taxonomy listing pattern

Admin catalog listings (`/settings/taxonomy`, six URL-synced segments)
share one shape — reuse it for any review surface instead of re-rolling
raw tables (`TaxonomyList`, `TranslationsBoard`, `TaxonomyPathCards`,
`TaxonomyEnrichmentCards`):

- **Toolbar first**: debounced library `SearchInput` (no internal
  debounce — debounce app-side, 200 ms, reset the render window with
  each settled query), single-select filter pills **with counts**
  (rounded-full, `aria-pressed`, count in `tabular-nums`), and the
  primary action as the toolbar slot.
- **Groups are the review axis**: collapsible sections with a per-group
  lucide icon + count pill (`taxonomy-*-group-*` testids); empty groups
  hide. Interests group by category, skills by status (proposed first —
  triage order), translations by entity kind. Rows/cards carry their own
  category/kind icon.
- **Rows and cards are the click target** (Enter works; row testids key
  on the stable key). Destructive or rare actions live in the details
  drawer or on the review card — never inline on the row, and hover
  reveals nothing destructive.
- **Details drawer**: ONE generalized `EntityDetailsDrawer` (PanelModal —
  a centered modal that width-caps on desktop and goes full-screen below
  `sm`; never a side sheet) with per-kind adapters;
  the skills adapter keeps the richer stats/history surface. The CV
  **item drawer** is the reference content drawer: a fixed, opaque footer
  (`--as-surface-raised`, Cancel/Save) with the body scrolling under it
  (never a transparent footer over moving text).
- **Bulk**: one selection contract — see §2l. The checkbox stays a SIBLING
  of the row button (a button never nests a button).
- **Growth**: an incremental render window + *Load more* (50/step) — a
  full fetched page never mounts as cards at once; a truncation hint
  states the page cap. Counts derive from ONE bounded fetch where the
  endpoint allows it (requests stay flat as filters grow).
- **States**: `EmptyState(icon, compact)` for empty AND no-match; the
  icon says what lives here (`Tags`, `Wrench`, `Route`, `Sparkles`,
  `Languages`, `Network`). Tab strips carry icons (`SegmentedTabs`
  icon prop). Short strips (≤6 labels) keep a phone-floor width inside an
  `overflow-x-auto` wrapper — the labels scroll instead of squeezing
  (taxonomy is the reference). A strip long enough to overflow DESKTOP
  widths (audit's page tabs and its retrieval sections, eight entries
  each) must not hide entries behind a scroll: pass the library
  `SegmentedTabs` `wrap` prop and drop the scroll wrapper — entries
  flow onto further rows and the sliding thumb follows across rows, so
  the active entry and the range filter stay visible at every width. Loading
  stays the app's Spinner + label row (previews are the shimmer
  exception, §6).

## 2i. Filter chips — one cycle, one clear

Every filter chip is the family `FacetChip` from
`@neuronection/assistant-ui/filters` (`variant="inline"` inside a rail,
`FilterPills` for the removable summary row), on every rail (`/postings`,
`/companies`, `/catalog`, `/autopilot`) and in the two workspace toolbars
(`/profile/experience`, `/profile/education`). Career renders no chip of its
own: `lib/filterFacets.ts` only translates its URL state into the shared
view model.

- **off → include → exclude → off**: one activation includes, the second
  excludes, the third clears. Enter includes, Shift+Enter excludes, Delete
  clears, and Shift+F10 (or the per-row menu button) opens the same actions
  for touch. Values are mutually exclusive across the pair of lists, and
  every mode drops the value from the other list.
- **ARIA is the library's**: both applied states are `role="checkbox"` with
  `aria-checked="true"`, the excluded row's accessible name ends
  `"(excluded)"`, and a count rides the name (`≥N` when the bucket was
  truncated, `0` when the facet really says zero, plus the no-matches
  phrase — `labels.noneMatch` — a real zero carries). Never `aria-pressed`:
  it cannot express three states, and a name of "label + count" alone leaves
  an excluded chip announced as merely pressed.
- **Clearing is one action**: the third activation, Delete, or the row
  menu's clear item. A user never has to cycle back out of a state, and the
  control is never hover-revealed. There is no separate × button on a facet
  value — the `−`/check is visual only, the state lives in the name.
- **Never nest a button in a button**: the chip's value control
  (`role="checkbox"`) and its per-row menu button are siblings, and a
  `FilterPills` pill is a single button. A nested button is invalid markup
  and swallows the inner click — keep host-composed controls (the catalog
  skill chip's ×) siblings too.
- **An include-only axis** (`allowExclude={false}`: the posted and closing
  windows, the job axis, the profile kind/level rows) hides the exclude
  affordance and the library's plain click cycles include → clear
  (`@neuronection/assistant-ui` 0.93.0), so such an axis can never report an
  exclusion. Career passes the reported action straight to
  `triStateToggle` — no local intent rewrite.
- **A zero-count value stays focusable and selectable** — 0 is information,
  not a reason to disable a control.
- **A selected value missing from the option list still renders**: career
  unions the applied `include`/`exclude` values into the options with **no
  count** (`facetOptions`), so a stale or hand-edited URL value is visible
  and removable instead of silently narrowing the list.
- **44px at phone widths** is the library's inline contract
  (`max-sm:min-h-11` on every option and menu trigger); never shrink it with
  page-local classes. Host-rendered remove controls (the catalog skill
  chip's ×) meet the 24×24 px target, or 24 px in one dimension with 24 px
  of spacing around it (WCAG 2.2 AA 2.5.8, spacing exception) — that is a
  floor, not a blessing of anything smaller.
- Binary state toggles (saved only, hide seen, deep-extracted) are
  checkboxes, not chips: their uncheck *is* the clear.
- **Exclude pickers are excluded chips too**: the skills /
  organizations exclude lists keep the library `MultiSelectPicker`, but
  their selected chips carry `ca-picker-exclude` (rose bg + text, `−`
  prefix via `renderChipExtra`) so the same value reads the same whether
  it was excluded by a chip or by a picker. The wrapper class is the
  only lever — the library chip styling is internal, so scope the CSS to
  `[data-as="picker-chips"] > li` under that wrapper; never restyle the
  include pickers.

## 2j. The preset bar — saved views

A list page whose filter set is URL state gets a **preset bar** above the
results (`PresetBar`, `/postings` today):

- presets are **chips**, never a dropdown: apply on click, active state
  highlighted, a `⋯` menu per chip carrying the filter summary plus
  update/rename/delete (delete confirmed). Saving offers **Update
  {active}** instead of duplicating; names are unique per user.
- the preset is a **saved search** (`search_history.name`, `PATCH
  /me/searches/{id}`), not a second store — digests, RSS feeds and the
  scheduler already resolve saved searches by id.
- the save dialog shows the same human-readable summary the menu does, so
  what you are about to save is visible before it lands.

## 2h. Shareable list state — the URL is the state

A list page whose filters/order a user would want to reload, go back to
or send to someone else keeps that state **in the URL, not in
`useState`**:

- derive the page state from `useSearchParams` during render through an
  exported pure helper — `/postings` uses one vocabulary module
  (`features/catalog/exploreParams.ts`: `parseFilters` / `toParams` /
  `toSearchParams` / `countActive`, the same shape the API and saved
  searches use);
- handlers write the **canonical** search string with `replace: true`
  (no history spam, no dual state → no sync effect);
- one guarded mount effect drops unknown/malformed params and falls back
  to defaults — never error on a hand-edited link;
- omit defaults (`sort=fit` never appears), keep names that may contain
  commas as repeated params (`org=Acme%2C+Inc.`), and validate every
  closed vocabulary on parse.
- `/companies` is the second adopter (`features/companies/companiesParams.ts`):
  the directory rail, the search text, the status chips, the sort and the
  open-roles floor all ride the URL (`?status=new&work_mode=remote&min_open=5`),
  with the same parse → write → canonicalize contract.

### 2h+. Returning to a list keeps its view

URL state covers filters/order on back, but a remounted list also loses
its loaded pages and scroll height. The return contract on top of §2h:

- list pages remember their canonical search in session memory
  (`lib/listReturn.ts`, `rememberListSearch`); detail pages' back links
  (`/postings/:ref` → "All postings", `/companies/:key` → back) and
  detail-side list re-entries (hide) navigate to `listReturnHref(path)`
  carrying `{ listReturn: true }` state — never the bare path;
- the rendered list is snapshotted in session memory keyed by
  `profileEpoch|canonical-search` (`exploreListCache` /
  `companiesListCache`): a remount that is a **return** — POP, or a PUSH
  carrying the list-return state — restores items + cursor synchronously
  and skips the first fetch; any other navigation refetches page one as
  before. Any filter change refetches page one as before, and
  detail-side mutations keep the snapshot honest (hide drops the row,
  seen/saved patch it);
- `useMainScrollRestoration` journals `#main`'s scrollTop per
  `pathname+search`: POP restores it, a fresh PUSH starts at the top, a
  PUSH carrying `listReturn` restores it, REPLACE (filter patches, mount
  canonicalization) never moves it.

## 2k. Filter rails — one shell, one scroll owner

Every filter side panel renders the family `FilterRail` from
`@neuronection/assistant-ui/filters` — `/postings`, `/catalog`, `/companies`,
`/autopilot`, `/rankings` — with a `FilterSection` per collapsible group and
`FacetChip variant="inline"` for its values. Career keeps only
`FilterRailSearch` (`components/filters/FilterRailSearch.tsx`), the labelled
wrapper around the library `SearchInput`: the module owns no search field, so
career keeps exactly one.

- **Layout is explicit**: `layout={railLayout(band)}` — the `wide` page band
  renders the vertical rail, `medium`/`compact` the toolbar + sheet. The
  shared rail has no default layout and no dead `asideOpen` prop; career's
  `railLayout` is the one place the band mapping lives (`lib/filterFacets.ts`).
- **One shell**: title, live active count, a single `Clear all` action and
  the always-visible search field wherever the page's result set has a text
  query (`/postings`, `/catalog`, `/companies`, `/rankings`). The library
  omits the count badge for an `undefined` count, so career passes
  `undefined` (and no `onClear`) at zero active filters — never a `0` badge.
  `FilterRailSearch` composes the library `SearchInput` — one search style
  (tokens, focus ring, clear button) across the app. It is never hidden
  inside a collapsible section, and it is never duplicated above the results.
  Pages without a text-query contract (`/autopilot`) do not get a decorative
  search. The shell paints no card of its own: the app adds only
  `.ca-stats-rail` for sticky/scroll.
- **Scroll lives in one place**: `.ca-stats-rail` (or `.ca-rail-cols` for the
  two-column Rankings page) is sticky below the app header and scrolls
  independently above 64rem of PAGE width; below that the card stacks in
  normal page flow. Pages must not add `sticky`, `top-*`, `max-h-*` or
  `overflow-y-*` to the rail — nested scroll containers were what made
  `/catalog` behave differently from `/postings` and `/companies`.
- **Below 64rem the rail becomes a toolbar** (`/catalog`, `/postings`,
  `/companies`, `/autopilot`). A page that measures its own width band
  (`useContainerBand`, `hooks/`) passes `band` and the shared rail renders one
  row — the search field plus a **Filters (n)** button with
  `aria-haspopup="dialog"` — while the sections move into assistant-ui's
  `PanelModal` sheet (Escape closes it and returns focus to the trigger; the
  sheet body owns its scroll, so pages never nest another scroll container).
  The sheet's primary footer action closes it: `Show N jobs` where the page
  holds a real result total (`/postings`, `/catalog`), the library `Done`
  everywhere else (`/companies`, `/autopilot`). Career renders the former
  through `FilterSheetFooter` and the library's function `footer`, which
  hands over the sheet's own `close` — so focus returns to the trigger
  exactly like `Done`. A host footer replaces the library default whole, so
  it re-renders `Clear all`; a page size is never presented as a total, and a
  **stale** total (the last refetch failed) is no total: the page omits the
  footer and falls back to `Done` rather than describing a query that never
  ran. Only the **active** chips stay on the page (`FilterPills`; the row
  renders nothing while the list is unfiltered), and each chip removes
  exactly the value it names. `/catalog` still renders its active chips by
  hand (`CatalogTree.tsx`) without a `Remove {label}` name: that is a gap
  against this rule, not an exemption.
  Toggles keep writing the URL immediately, so a link stays shareable with
  the sheet open. The band is the page's own width (container), never `lg:`;
  jsdom never fires `ResizeObserver`, so the page exposes a `band` override
  for tests. Rankings stays inline on purpose: its rail carries the
  score-distribution chart and recent searches, which do not belong in a
  filter sheet.
- **Sections never force open**: an active section may stay collapsed
  (`aria-expanded` follows the actual state) — the dot and the rail count
  carry the state. `FilterSection.count` is a *facet* count (`0` renders,
  `≥N` when truncated) and it applies to every layout; career passes none
  until a facet total exists. The old local `Section.count` (active values)
  is gone: the rail header already counts them. The shared section has no
  `notice` slot and hides its children while collapsed, so a page-specific
  explanation that must survive collapsing (the companies rail's
  "counts aren't available") is rendered as a **sibling above** the section
  inside the rail — never as a section child, never dropped.
- **Tokens only**: the shell, sections and chips use `--as-*` tokens
  (the library's own); hard-coded `slate`/`primary` scales are drift.
- **A facet count counts what its page counts.** The unit is per page and
  must be stated where two pages differ: on `/catalog` a count is matching
  jobs, on `/companies` it is companies hiring, not open postings. A chip's
  count must equal the number of results clicking it produces — including a
  parent family, whose count covers its subtree because its filter does.
- **Counts are payload-only**: a chip's count comes from the response's facet
  map; a missing count renders no number — never `0`, never a fallback to an
  unfiltered or page-scoped total. A facet's real `0` renders `0`. The chip
  only renders numbers while they are trustworthy: career passes
  `countsState: 'loading'` while a (re)fetch is in flight (the chip withholds
  every number and sets `aria-busy`) and `'error'` when the last request
  failed (no numbers, no busy), `'ready'` otherwise —
  `lib/filterFacets.ts#countsState` is the one mapping from a request state
  to that union.
- **The badge counts facets only** (plan §2.5). One rule on every surface —
  `/postings`, `/catalog`, `/companies`, `/autopilot`, `/rankings`, the
  preset bar — through one helper (`activeFilterCount` in
  `lib/filterFacets.ts`): **one per included value, one per excluded value,
  one per bound or boolean filter**. Not counted: the text query (`q`, a
  description search), the `basis` population mode (`open`/`all` — the
  page's own chip, not a rail filter), `skill_mode` and the skill-expansion
  modifier, the sort, the view and the page/cursor. Include + exclude of the
  same value is **two** (one per value). A tri-state toggle (`remote_only`,
  `saved`, a company `min_open=0` "any" sentinel) passes `value !== null` /
  `> 0` so its off-state cannot count. Measured delta of the rule: a typed
  query `1 → 0` on `/postings` and `/catalog`, `basis=all` `1 → 0`, one skill
  in `any` mode `2 → 1`; `/companies` and `/autopilot` already ignored
  `q`/`sort` and now share the helper (no delta there). The applied-chip row
  is not the badge: it also carries the search text and the mode chip
  because they must stay removable (chips > badge), while a single range chip
  can stand for two bounds (badge > chips). A page's "is anything saved worth
  saving" gate is separate: the preset bar still offers **Save** for a
  query-only view.
- **A page size is never a corpus count**, in the rail footer or in a list
  header. `/companies` has no total in its payload (`CompaniesOut` carries
  rows + facets only), so its header says **`N shown`** (`companies.countShown`)
  — never `N companies`. A surface whose payload carries a real total says
  `showing N of M`; the page's own held rows may be fewer than that (the
  endpoint caps `limit`).
- **A collapsed section stays mounted**, hidden with the shared `hidden`
  attribute (0.93.0), not unmounted. Controlled children therefore keep
  their state across collapse (an in-progress picker, focus in a chip), and
  nothing may rely on collapse to reset a child — remount with a `key` if it
  must. Hidden content is out of the accessibility tree and the tab order, so
  anything that must keep announcing (a live region, a result count) sits
  outside the section.
- **A section header carries a facet count, never an active-value count.**
  Career passes no `count` to `FilterSection`: it has no per-axis facet
  totals for the section title (and a facet count there would be a number
  where a filter count belongs). The active **dot** marks state and the rail
  header carries the live active count; `FilterSection.count` stays reserved
  for a real facet total if a surface ever has one.
- **Rankings keeps its inline rail on purpose.** It has no container band and
  no collapsing sheet: `railLayout()` with no band resolves to `"rail"` at
  every width, because its rail is an analysis panel (score-distribution
  chart and recent searches) whose content does not belong in a filter
  sheet. Its count still comes from the shared `activeFilterCount`. If it
  ever gains a compact mode it must measure the page band like the other
  four.

## 2l. Bulk-selection mode — one contract

Every admin listing that can be batched runs ONE selection contract
(`features/selection/`: `useListSelection` + `SelectionEntry` /
`SelectionToolbar`, composed over the library `SelectionBar` and
`CheckIndicator` — never a page-local bar):

- **Entry**: one `Select` button, same variant and slot on every surface
  (the trailing end of the listing toolbar, after the primary action); it
  becomes `Done` while the mode is active. Never a hover reveal.
- **The bar always has a frame while the mode is on**: the library
  `SelectionBar` at `count > 0`, and a slim mode frame at 0 — the library
  bar renders nothing at zero, which is what hid select-all behind a first
  tick. It sits directly under the toolbar so filters stay usable.
- **Select all names its scope**: `matching` (search + filters, collapsed
  groups included), a named `partition` (proposed skills, the current
  locale, a status chip) and `loaded`. Never a server total — no queue has
  a bulk-by-query endpoint, and select-all must act only on rows the page
  holds.
- **Hidden selections are never silent**: the selection survives filter
  changes (cross-partition work is legitimate); the bar reports
  `N hidden by filters` with Show / Drop, action counts derive from the
  selection ∩ eligibility, and destructive confirms restate the hidden
  subset. Only ids missing from the reloaded data are pruned.
- **Rows and cards**: the checkbox appears only in select mode and is a
  sibling of the row button (a button never nests a button). In mode the
  row body toggles and an explicit trailing control opens the details
  drawer; group headers carry a tri-state `CheckIndicator` (`mixed`).
- **Keyboard**: `Esc` exits, `⌘/Ctrl+A` selects the matching set (ignored
  inside fields), `Shift`-click extends the range from the last toggled
  row in visible order. A polite live region announces the count.
- **Transport**: a batch endpoint where one exists (`/admin/skills/bulk`,
  `/admin/skill-relations/bulk`, `/admin/i18n/overlays/bulk`,
  `/admin/jobs/enrichment/bulk`), otherwise per-id calls merged into the
  same `BulkOutcome` report (`{affected, failed[{id, reason, key?}]}`) —
  in the API client where the loop is pure plumbing (overlay/path/proposal
  loops) or in the page where each row also updates local state (CV status
  flips, sources, profile entries). The component never invents the report
  shape. Testids: `{prefix}-select`, `{prefix}-bulk-bar` (present in both
  bar states; `barTestId` overrides it where a surface kept an older id),
  `-bulk-count`, `-bulk-mode`, `-bulk-bar-select-all`, `-bulk-scope` /
  `-bulk-scope-{key}`, `-bulk-hidden` / `-bulk-hidden-show` /
  `-bulk-hidden-drop`, `-bulk-{action}`; the library bar's clear control is
  queried by its accessible name (it takes no testid).

## 2d. Feature state (beta affordance)

`frontend/src/config/features.json` is the single feature-state table
(`key` = route prefix, `state` = `on` | `beta` | `hidden`, `since`,
`docs`). Navigation visibility (`config/nav.ts` via `isVisible`), the app
shell's beta banner, the demo tour (`scripts/ui-capture/scenes.mjs`) and
`backend/tests/test_docs_claims.py` all read it — they cannot disagree.
A route absent from the table is `on`.

- **Never hide a shipped page behind an easter egg.** `beta` means
  reachable with a visible chip; `hidden` is for a surface kept routable
  for deep links only. Changing a state is one registry edit plus the
  docs the gate names.
- The shell renders the chip + expectation line automatically
  (`components/BetaBanner.tsx`, testids `beta-banner` / `beta-chip`) for
  every `beta` route — pages never carry their own beta copy.
- The README feature-status table and `docs/user/<page>.md` follow the
  same registry; `test_docs_claims.py` fails when a claim drifts.

### 2m. The ops-console pattern

An **operations console** under Tools (`RetrievalManagementSection`,
`MappingManagementSection`) is one settings section with URL-synced inner
views (`?view=` derived state, `parse<View>` helpers, one canonicalizing
effect) composing: **StatTiles** with distribution bars and sparklines →
**funnel/state bars** → a filterable **queue table** → an
**EntityDetailsDrawer** trace → **SelectionToolbar** bulk actions with
bounded confirmations. Read-only run controls render the switch/badge
state with a link to the owning surface — never a duplicate action (the
mapping console links to Tools → Retrieval's index, it adds no second
reindex). Quality/gate badges are advisory: show pass/fail/no-data
states, never couple them to release walls. Every surface ships
`data-testid`s for tiles/gate/funnel bars/queue rows/trace
(`mappings-tile-*`, `mappings-state-filter`, `mappings-queue-row`,
`mappings-trace-*`).

## 3. Design tokens & styling rules

- Semantic `--as-*` tokens only (`--as-surface`, `--as-border`,
  `--as-muted`, `--as-muted-fg`, `--as-accent`, `--as-fg`,
  `--as-z-modal`…). Pairing matters: `--as-muted` is a **surface**;
  faint *text* is `--as-muted-fg`. No raw hex except data-driven accent
  swatches (theme dots, gallery dots).
- Tailwind opacity modifiers on token colors don't work in TW3 — use
  `color-mix(in srgb, var(--as-accent) 12%, transparent)` instead.
- Buttons are library variants (`default`/`secondary`/`outline`/
  `ghost`/`destructive`); `size="sm"` inside toolbars/panes,
  icon-only `size="icon"` for compact actions — every icon button needs
  `aria-label` + `title`.
- CSS import order is sacred: `styles.css → index.css → styles/motion.css
  → theme.css` (theme last). Never reorder.

## 4. Motion

All motion lives in `src/styles/motion.css`, CSS-only, reducible:
`cv-pane-enter` (fade + 4px rise, 180ms) for panes/tab bodies,
`cv-collapse` (`grid-template-rows: 0fr/1fr`) for accordions,
`cv-drop-slot` (drag target outline + 120ms fade), `cv-shimmer` for
loading skeletons, `cv-toast-in`, `cv-slideover-in`, and the `as-switch`
transition. Global `prefers-reduced-motion: reduce` kills all of it.
New motion = add a keyframe there, not ad-hoc `animate-*` classes.

## 5. Drag & drop

Native HTML5 DnD with best-practice feedback: on `dragstart` build a
**card-shaped ghost** (`setDragImage`, grab point preserved, Firefox
`text/plain` payload), dim the source card (`opacity-40`), outline the
drop target (`cv-drop-slot`), reset on `dragend`. See `SectionsPanel`.
Guard `event.dataTransfer?.setDragImage` — jsdom has no drag images.

## 6. Previews & sandboxes

Every template/CV preview renders via authenticated axios fetch →
`srcDoc` + `sandbox=""` (iframes can't carry the Bearer token; CSP
`frame-ancestors 'none'` is correct — never weaken it). Loading previews
show `cv-shimmer`, never spinners.

Listing thumbnails are the exception: `CvThumbnail` uses a plain
`<img src="/api/v1/cv/{id}/preview.png?v={updated_at}">` — the backend
prints the first page through the PDF engine once, downscales and
disk-caches it by render hash, so a listing never mounts N live
iframes. `?v=` busts the browser cache after edits; a missing engine
degrades to the placeholder (503 → error state), never a broken card.

## 7. Testability contract

- Feature surfaces expose stable `data-testid`s: `preview-frame`,
  `builder-toolbar`, `pane-*`, `inspector-tab-*`, `context-toggle-*`,
  `add-block-*`, `section-card-*`, `stepper-*`, `toggle-*`,
  `use-template-*`, `edit-template-*`, `preview-template-*`, …
- jsdom DnD note: RTL `fireEvent.dragStart` has no usable
  `dataTransfer` — handlers must guard.
- Component tests that patch state via API mocks: make the **preview
  mock honor the last `patchCv`/`setContext` call** (like the real
  backend) — a static mock resurrects stale state and looks like an app
  bug.

## 8. Copy & tone

Plain English, sentence case for labels, `…` for trailing actions
("Browse…"), no jargon in empty states — offer the next action ("No
sections yet — add one above").
