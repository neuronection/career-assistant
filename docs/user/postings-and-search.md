# Postings and search

Career Assistant connects to live job boards so the catalog meets the real
market. Postings flow through the same machinery as catalog jobs — seen,
saved, alerts — and your deterministic fit score carries over.

## Connectors

A connector SDK ships first-party engines for what is free and legal.

**Three real job boards work zero-config today** — add a source, sync,
done: **Arbeitnow** (German/European board), **Remotive** and
**Jobicy** (remote-jobs boards). All three are free public APIs that
need no account or key, cap themselves to polite request budgets, and
carry a link back to the original posting (the boards' terms ask for
exactly that credit). Two notes from reality: Arbeitnow's board rotates
fresh listings hourly, and Remotive's site-level robots policy means
some self-hosted setups need the admin's explicit go-ahead before that
board syncs — the app surfaces it as a clear, typed error rather than
fetching silently.

| Engine | What it reads |
|---|---|
| **Arbeitnow** | The live Arbeitnow job board (zero config) |
| **Remotive** | Remotive remote jobs (zero config) |
| **Jobicy** | Jobicy remote jobs, API v2 (zero config) |
| **ATS API** | Public applicant-tracking-system job APIs |
| **JSON-LD** | `schema.org/JobPosting` structured data |
| **RSS** | Job feeds |
| **CSV** | Comma-delimited CSV of postings served at a URL |
| **Paste-a-URL** | A single posting you point at |

More sources can be added as **extensions** — connectors imported from
git or registered as MCP script sources by an admin in
**Settings → Tools → Connectors**. External code never runs inside the
app: imported connectors are sandboxed or external processes, and each
source gets its own management page for configuration and syncs.

### How postings map to the catalog

Postings map onto the catalog by **literal skill-ID intersection** — never
label matching. They inherit your fit score with adjustments for freshness,
remote work and seniority, with **no per-posting AI** for the base mapping.
Every posting tracks your saved → applied funnel. **Track application**
on a posting's detail creates the pipeline row and opens the
[application tracker](applications.md), where the same application moves
through screening, interview and offer with a full event timeline and
configurable follow-up reminders.

## Deep extraction

A queued deep-extraction pipeline turns a posting into auditable data:

- **Skills** with a required level 1–10 and a priority, each backed by a
  **verbatim evidence quote**.
- **Skill labels are read verbatim first**, then resolved onto the catalog
  in a second step — exact keys, similar wording or meaning, and one
  batched AI verdict. [Skill taxonomy & relations](skills-taxonomy.md#how-extraction-resolves-skill-labels)
  explains the two passes and their guardrails.
- **Salary** (with the stated gross/net basis and an annualized range),
  **responsibilities** with time splits, and **seniority**.
- **Prerequisites** — the stated gates outside the skill axis (degree
  wording, certificates, licenses), each with its own evidence quote.
  Certificates and licenses are matched against your profile's
  certification entries in the fit score; unmatched ones show as "not
  evidenced", never silently ignored.
- **Extraction v2** adds contract type, work hours, schedule cues, travel
  demand, onsite policy and **typed benefits** — each with its own evidence.

Low-confidence fields are **suppressed for review, never guessed**.

### Lifestyle constraints gate postings

If a posting conflicts with your constraints (for example a schedule you
cannot work), it is **flagged on the card, never hidden**.

### Skill-level search and provenance

Search vacancies by "skill X at level ≥ N" and rank them by deterministic
coverage of your skills. Every card shows its provenance: raw → fast-mapped →
extracted. Skill chips on the cards (and on the posting detail page) are
clickable — they open a compact skill peek (summary, stats, level anchors
and related skills) with a link to the skill's full page. A mapped posting
also shows a compact **catalog type** chip; it links to the type page and,
for a retired type, to the recorded successor instead.

### Matching skills — exact, sub-skills or related

The Skills section of the filter rail carries a **match mode**:

- **Exact** — only the skills you picked match.
- **Sub-skills** (default) — also matches synonyms and the sub-skill
  tree, so filtering for "programming" finds postings tagged java or
  python.
- **Related** — additionally matches part-of and related-to skills.

**Hops** (1 or 2) bounds only the *learned* edges — the relation
proposals and imports. The curated sub-skill tree and synonyms always
count for **free**: they are not part of the hop budget. So the default
setting widens on its own as reviewed relations fill the tree, and the
hop knob is only needed for chains of learned edges (java → JVM
languages → programming at 2 hops). **Exact** is always one click away.
See
[Skill taxonomy & relations](skills-taxonomy.md) for how proposals are
reviewed before they ever widen a filter.

## The Explore page

**Postings** (`/postings`) — the page IS the search, and it filters
every structured field — including contract type, travel, schedule
cues, benefits and organization — with live facet counts. The filter rail
speaks the same language as the feed's. On a narrow window (or with the
chat dock open) the rail becomes a toolbar row — search plus a **Filters**
button counting your active filters — and the sections open in a filter
sheet; the filters you applied stay on the page as removable chips:

- every multi-value axis is **tri-state** — click a chip to include, click
  again to exclude (rendered struck in red), click once more to clear
  (right-click jumps straight to exclude). Every selected chip carries an
  **×** that clears it in one click, so you never have to cycle back out,
- **skills** use the type-ahead picker with the browse-catalog modal and a
  per-skill minimum level, plus a second picker for **excluded skills**
  (their chips render in the same excluded red as every other exclude),
- **organization** is picked from the companies catalog (search popup)
  with its own exclude list (same excluded chip styling),
- **sources** are include/exclude chips with live counts,
- **opportunity type** (internship, placement year, apprenticeship,
  graduate scheme, insight programme, part-time, full-time, contract) and
  **work authorization** (cannot sponsor / sponsors / case-by-case /
  citizens only) are include/exclude facets with live counts; a posting
  extracted before v6 falls back to its employment type for the
  opportunity axis rather than disappearing,
- **closing** filters to saved-or-any postings whose application deadline
  falls within 7, 30 or 90 days; postings without a deadline are never
  invented into the window,
- **state toggles** sit under the facets: deep-extracted only, saved
  only and **Hide seen** — reviewed postings drop out of the list without
  touching the other filters,
- **hide** on a card curates the feed: hidden postings stay out of
  **Postings** entirely — the same rule as every other posting list —
  so a dismissed vacancy never resurfaces in later searches.

### Filter straight from the cards

The card itself is a filter control. **Click or right-click** a skill
chip or the company name, and **right-click** a spec value (work mode,
seniority, contract type) — a menu opens with that exact value:

- **Include** / **Exclude** — the same tri-state filter language as the
  rail; an active value gains a **Remove from filters** entry,
- **Skill details** — the skill peek (level, your coverage, related
  skills), and **Open skill page** / **Open company page** for the full
  taxonomy or company view. On the company name, Ctrl/Cmd-click (or
  middle-click) still opens the company page in a new browser tab.

Excluding refetches the list — the excluded card folds away and an
**Undo** strip lets you take it back for a few seconds. The filter rail
always shows what the menu changed; chips on the remaining cards tint
with the same include/exclude styling.

### Sorting results

The results header sorts the list without changing the filters: **Best
fit** (the default), **Newest** (posted date), **Highest salary**
(annualized range; unknown salary sorts last), **Smart** and — once you
type a search query — **Relevance**, which fuses the lexical match with
the semantic ranking. Changing the sort restarts the list at page one;
the fit score stays on every card whichever order you pick.

**Smart** is the one-click "rank for me" order. It blends your
deterministic fit score with an interest-affinity signal — how close a
posting's embedded content sits to your profile's embedded interests,
skills and experience (0.65 × fit + 0.35 × affinity, where the affinity
runs 0–10). Postings you have already seen sink by a fixed penalty (they
stay visible), and the first page shows at most two postings per
employer so one company cannot occupy the whole screen. The smart sort
is deterministic — no AI runs per request; the interest signal is a
similarity between your indexed profile document and the posting's
document, refreshed by the retrieval index when your profile changes. When
interest data is missing (an empty profile, a profile the index has not
reached yet, or an install without a retrieval space) the affinity part
simply sits at its neutral value and the ranking degrades to the fit order;
the request never fails. Cards carry a small **Smart** chip while the sort is active. One
honest quirk at this scale: an employer-capped posting that would have
appeared on page one does not reappear on page two — paging continues
below the page-one cutoff.

An admin opening a posting's own page sees one honest line under its facts:
whether that posting is **Indexed**, **Indexed · text changed since**,
**Not indexed**, **Index incomplete** or **Semantic index is off**, with the
space facts and record count behind it. It is information, never a gate:
indexing only ever adds the semantic ranking signal, and a posting without
an index entry is still fully served and ranked by the lexical path. The
line links straight to `Tools → Retrieval`; a failed status
read says “status unavailable” instead of disappearing or pretending the
posting is indexed.


### Filter by a catalog job

A catalog job's **"N open roles →"** link opens `/postings?job=<code>` — the
Explore page already narrowed to the live postings mapped to that catalog
job. The **Job** section in the filter rail lists the mapped types by title
(the code stays the tooltip/fallback) with their posting counts, allows
multi-select include-only, and excludes retired types from the facet. The
axis is an ordinary URL parameter, so the view is shareable and survives a
reload.


### Smart search — describe it instead of filtering

Next to the sort control sits the **smart search box**. Type what you are
looking for in plain language — *"remote junior python roles"* — and
press **Search** (submit only, never per keystroke). One small AI call
translates the sentence into the same filters the rail uses, and the
feed reruns with live facet counts. The mapping is cached and shared:
the same phrasing asked by anyone costs nothing the second time. The
mapping is never personalized — it maps *your sentence*, not *you*.

Under the box an **"Interpreted as …"** row shows exactly what the
sentence mapped onto (one chip per applied filter, one click to remove
any of them). Skill names resolve against the skill taxonomy
(exact names and known aliases); a label the taxonomy does not know is
dropped and honestly echoed in the interpretation. Unknown filter
vocabulary is rejected outright — the filter set is data, not free
text. If AI is not configured yet the box says so instead of guessing.

**Every filter and the sort live in the URL** — the address bar carries
the whole search (`/postings?sort=salary&seniority=mid&seen_exclude=true`,
skills as `skills=programming:4`, organizations as repeated `org=` values).
A reload, the browser's back button and a shared or bookmarked link all
open the same filtered view; unknown or malformed values are dropped and
the page falls back to its defaults.

**Opening a posting doesn't cost you the list.** Whether you come back
with the browser's back button or the **All postings** link on the
posting page, the list returns with the same filters, the same sort, the
pages you had already scrolled through and the same scroll position.
An action taken on the posting keeps the list honest: hiding it drops the
card, and read/saved state updates in place. A fresh visit from the
navigation starts at the top, with a fresh list; the remembered view
lives for the current session.

### Presets — save a view, not a query

Above the results sits the **preset bar**. *Save current view* turns the
whole search — text, every facet, the state toggles, the sort — into a
named preset chip:

- **Click a chip** to re-apply it; the active preset is highlighted.
- **`⋯` on a chip** shows exactly what the preset holds (search, skills
  with levels, included/excluded facets, salary floor, toggles, sort) and
  offers **Update with current filters**, **Rename** and **Delete**
  (confirmed; the postings stay).
- When the current view *is* a preset, the save button becomes
  **Update <name>** instead of creating a duplicate; names are unique
  per user. Presets are saved searches, so they can also be scheduled
  from [Notifications and scheduler](notifications-and-scheduler.md).

You can also:

- **Scroll** — results load infinitely: the next page fetches
  automatically as you approach the end (cursor pagination under the
  hood).

### Trust signals and duplicates

A card carries factual trust chips: **Reposted ×N** when the source
re-listed the role after it had expired, and **Verified <date>** for the
last successful detail fetch. The same role can appear on several boards;
the duplicate scan merges only high-confidence pairs (same canonical URL,
or same organisation with a near-identical title, a compatible location
and an overlapping salary band) and leaves weaker pairs as proposals for
the admin console. **Hide likely duplicates** in the filter rail
keeps merged rows out of the list and off the facet counts. Clearing a
merge restores the posting; nothing here is a scam verdict.

### Roles for your degree

Explore can suggest job families from your programme and focus subjects
(deterministic keyword mapping with a bounded one-level catalog family
expansion: the matched family, its parent and sibling families). The optional
**Roles for your degree** banner lists the families and a localized reason;
**Filter these families** adds them through the ordinary `mapped_family`
filter (keeping any manual family filters), and **Clear degree filter**
removes only the degree-derived families. Suggestions never exclude postings.

### Check before applying

The posting detail page shows a **Check before applying** card when the
deterministic text scan finds one of six factual signals: a requested fee,
a personal email domain, a messaging-app contact, a vague organisation, pay
far above the catalog band, or a shortened/personal link. Each row carries the
quote or factual value that triggered it, and the card says plainly that this is not a
verdict. No signal means the scan found none of these patterns, never that the
posting is safe; you should still never send money or identity documents.

### Seen, at a glance

A posting is marked seen when you open it or send an application, and
the **"Mark as seen"** action in an unseen card's status line marks it
seen without opening anything — one click, no menu, and the same slot
then shows the quiet double-check. Seen cards stay fully readable
(nothing is dimmed): that double-check and a **neutral bar down the
card's left edge** identify them, so a long results list separates fresh
openings from ones you already reviewed. Marking is one-way.

## Opening a posting

Clicking a posting card opens the posting **inside the app** at
`/postings/:ref` — nothing is lost to a third-party tab. The page shows
everything the system knows about the role:

- the full **description** captured from the source,
- **key facts**: location, work mode (remote / hybrid / on-site with
  office days), employment and contract type, seniority, work hours with
  the weekly range, travel demand, education, languages, and the salary
  range with its annualized figure,
- a **timeline** — posted, first seen, last updated and expiry, each as
  "3 days ago" with the exact date beside it,
- the **catalog job type** — the canonical occupation this posting maps to
  (title, family, open-role count, a link to `/jobs/:code`) with a short
  **similar catalog job types** row; an unmapped posting says so and links
  to the catalog and (for admins) the proposal queue. This is the canonical
  match, never the ingest candidate trace — plus your interest tags and the
  typed benefits, and the skill requirements with level, priority and their
  verbatim evidence quotes. An admin can **re-propose** a failed job
  proposal from the mapping triage row; it queues the existing
  refresh-redecision path for that posting rather than creating a second
  proposal ledger,
- your per-posting **match score** with the per-dimension breakdown,
  source attribution and similar openings.

The posting detail always shows your **canonical** match score. When an
[autopilot goal](career-autopilot.md) turns a profile input off, that
run's ranking scores the disabled dimension at a neutral 7/10 with a
visible "disabled for this goal" note instead of a penalty — scores stay
comparable across goals. Prerequisites merge over the inputs still in
play, so switching one off can only raise or keep the merged
prerequisite score, never lower it, and postings still awaiting deep
extraction (estimates) ignore the toggles entirely.

"Open on the original board" (the top button) jumps to the listing in a
new tab and records the click; beside it sit the cover-letter draft, the
practice interview and the [application tracker](applications.md) entry.

### What's missing — the gap report

Below the match card sits the **"What's missing"** report: every skill the
posting asks for, grouped **must have → nice to have → bonus**, one row
per requirement with four columns — **requirement** (the posting's own
verbatim wording), **asks** (the required level 1–10), **you** (your
level and a `met / partial / missing` status) and **evidence**. A
requirement whose wording never resolved onto the skill taxonomy still
gets its row, marked "not in your skill taxonomy" — it is never dropped
silently.

The report is **deterministic** — the same computation that builds the
tailor coverage, applied fresh on every read — and **evidence-backed**:
each row cites the posting's verbatim quote (capped, expandable and
copyable) plus the evidence-ledger entries behind your level, or says
plainly "no quote, no evidence". It is deliberately **not a match
score**: there is no percentage and no 0–10 number here — the match
card stays the only place scores live. A posting that has not been
deep-extracted yet (or whose extraction found no skills) says so
instead of showing an empty table.

### Eligibility & logistics

Below the gap report, the **Eligibility & logistics** card shows what the
posting says about the things that decide whether an application is even
possible: **work authorization** (cannot sponsor / sponsors / case-by-case
/ citizens only), **language requirements** with their level, an academic
**grade cutoff** (scale-scoped — a UK class, a GPA, a German Note and a
percentage are never treated as interchangeable), the **opportunity type**
(internship, placement year, apprenticeship, graduate scheme, insight
programme, part-time, full-time, contract) and an explicit **application
deadline**. Each extracted fact carries the posting's verbatim quote
where the source states one (a date or a programme type may not have a
separate quote).

When a requirement conflicts with your profile — you need sponsorship and
the posting cannot sponsor, a required language is not on your profile at
the stated level, or your grade is below a same-scale cutoff — the card
shows a **gate**. Gates are warnings, not verdicts: the original posting
is one click away, and **Apply anyway** records a per-posting override
(undoable) without changing the cached match score. A missing signal on
either side never gates.

## Semantic search

Postings embed into a portable vector store (pgvector optional; plain
Postgres and SQLite are fully supported). Explore's relevance search fuses
lexical and semantic rankings — semantic is a **ranking signal, never a
filter gate**, so your hard filters always hold.

Task-steering AI instructions ship as versioned, audited **skill packs**.

## Organizations are entities

Postings resolve onto a normalized **organization** through a layered
matcher: a quality gate rejects junk labels ("Confidential", staffing
agencies), exact keys match slug / alias / initialism / company domain
(so `P&G` and `Procter & Gamble` land on one company), and only strong
fuzzy scores link without asking. Learned name variants persist as
reviewable alias rows, per-pair "never link" exclusions keep
similar-but-different employers apart, and near-misses queue for the AI
arbiter — a confident match links, a confident "different" creates the
new company, anything unsettled becomes a merge suggestion. Filter by company with the `company` chip or the **no company** audit
filter, and open any card's company name to see all of that employer's
postings on `/companies/:key`.

## Market pulse rail

The Explore page carries a **market pulse rail** on its right edge:
new-posting counts for the last 24 hours / 7 days / 30 days, a 14-day
volume sparkline, the currently rising skills and the most productive
sources. Every chip that has a matching filter applies it to the feed —
click `New in 7 days` to filter by posted-within, a rising skill to
require it, a source to restrict the feed to it. The full picture lives
on the [market statistics](market-stats.md) page.

## Related

- [Career Autopilot](career-autopilot.md) — let an agent search for you
- [Matching and rankings](matching-and-rankings.md) — the fit score postings inherit
- [Feature catalog](features.md#postings--live-search) — the full pipeline
- [Connector SDK overview](../dev/sdk/overview.md) — the connector contract for new engines
- [Career extensions on neuronection.com](https://neuronection.com/en/extensions/career/) — the extensions hub
