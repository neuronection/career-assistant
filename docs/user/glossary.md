# Glossary

Plain-language definitions for the vocabulary Career Assistant uses in
its interface and guides. Each entry points to the guide where the
concept is explained in full.

## Catalog and taxonomy

- **Catalog** — the structured library of careers: job types, families,
  skills, relations and rich job attributes. Browse it in
  [Explore the job catalog](explore-the-catalog.md).
- **Job family** — a broad grouping of related roles in the catalog's
  tree.
- **Job type** — one normalized role (for example a data analyst) with
  attributes, skills and fit dimensions.
- **Skill** — a catalog skill with a stable key, page and relations;
  skills are what postings map onto.
- **Skill relation** — a typed, weighted edge between skills (such as
  related or prerequisite) that can widen search and matching.
- **Taxonomy** — the closed reference vocabulary (families, job types,
  skills, interests) referenced by stable keys, never display labels
  alone.
- **Seed pack** — a versioned, digest-pinned bundle of catalog or
  reference data applied by an administrator. See
  [Data providers](data-providers.md).
- **Data provider** — a configured source of seed packs (official
  repository, Git, index or uploaded pack) whose applied versions own
  catalog rows.

## You and your profile

- **Profile** — your structured career data: basics, objective,
  interests, skills, work style, values, languages, constraints,
  experience and education. See
  [Onboarding and your profile](onboarding-and-profile.md).
- **Account** — the signed-in user who owns profiles, documents,
  applications and settings.
- **Persona** — a configurable assistant personality and instruction set
  (system-bundled, personal or published by an admin) chosen per chat.
  See [Personas](personas.md).
- **Skill pack** — versioned, audited instructions used to steer an AI
  task.
- **Fit score** — the transparent 0–10 deterministic score computed from
  your profile dimensions, with a visible per-dimension breakdown.
- **Match score** — an AI-assessed 0–10 score with structured rationale
  for a specific job or posting, alongside your own score and interest
  status.
- **Ranking** — the filterable list combining AI scores, your scores and
  statuses. See [Matching and rankings](matching-and-rankings.md).

## Live jobs and applications

- **Posting** — one live job vacancy pulled from a source, with raw
  fields plus extracted data.
- **Connector** — the engine that reads one kind of source (job board,
  ATS API, RSS feed, CSV URL, JSON-LD page, paste-a-URL, or an imported
  extension).
- **Job source** — one configured instance of a connector; it owns its
  config, sync history and ingested postings. See
  [Add a job source](add-a-job-source.md).
- **Source run** — one sync attempt, recorded with status, duration,
  counts and errors.
- **Deep extraction** — the queued processing that turns a posting's
  text into evidence-quoted skills, salary, responsibilities and
  benefits. See [Postings and search](postings-and-search.md).
- **Organization** — a normalized company entity postings resolve onto,
  with aliases and merge review.
- **Job radar** — your saved search profile (keywords, location, work
  mode, salary floor) reused by sources and alerts. See
  [Job radar](job-radar.md).
- **Saved search** — a stored Explore filter you can re-run or schedule.
- **Capture** — adding one posting from any web page through a
  confirmation dialog and canonical URL. See
  [Capture a posting](capture.md).
- **Application tracker** — the board and timeline for roles you have
  applied to. See [Track your applications](applications.md).
- **Application kit** — the per-posting package: requirement report,
  CV variant, cover letter, screening answers, checklist and timeline.
  See [The application kit](application-kit.md).
- **Career Autopilot** — an agent that searches connected boards on a
  cadence within budgets and returns explainable shortlists. See
  [Career Autopilot](career-autopilot.md).
- **Market statistics** — the analytics workspace over the live postings
  corpus. See [Market intelligence](market-stats.md).

## CVs and the assistant

- **CV Studio** — the CV workspace: template, context, edits, design,
  preview, checks, versions and exports. See
  [CV Studio overview](cv-studio.md).
- **CV variant** — a saved, reusable item text that can be pinned onto
  CVs. See [Variant library](cv-variants.md).
- **Context** — the profile library selection and precedence that decides
  what may print on a CV. See
  [Context and precedence](cv-context-and-precedence.md).
- **Template** — a versioned CV layout and design token set. See
  [Templates and design](cv-design-and-templates.md).
- **Review card / proposal** — an assistant-proposed change shown for
  explicit approval with a preview and revert path. See
  [Chat and proposals](assistant-chat.md).
- **Approval card** — a two-step confirmation required before a
  destructive tool action runs. See
  [Chat tools, risk badges and approval](chat-tools-and-approval.md).

## AI, costs and extensions

- **AI provider** — the model endpoint you connect (preset or custom,
  personal or instance scope) with its key stored encrypted.
- **AI task** — a named kind of AI work (chat, extraction, matching, CV
  generation and so on) assigned a model and budget.
- **AI audit** — the ledger of every AI call. Usage and cost views live
  under [Usage and cost](usage-and-cost.md).
- **Price override** — a system-scoped, admin-managed price for a model
  used to value future AI calls.
- **Unpriced** — a call with no resolved price; its ledger cost is stored
  as null rather than zero.
- **Extension** — an installable bundle that adds a connector or
  mini-app, imported via git, zip or mounted folder. See
  [Import extensions](import-extensions-from-git.md).
- **Bundle** — the directory containing an extension's manifest, code or
  data and optional docs.
- **Extension source** — a configured origin plus subpath that offers one
  or more bundles.
- **Trust tier** — the declared execution posture of an extension:
  declarative data, sandboxed code or external process. See
  [Consent, explained](extension-consent.md).
- **Consent** — the explicit approval recorded for an exact extension
  digest; updates that change it require re-consent.
- **Digest** — the SHA-256 content fingerprint an install is pinned to.
- **MCP** — Model Context Protocol. Career can expose a managed MCP
  server to local clients and, when an admin enables it, call external
  MCP servers.
- **Calendar and RSS feed** — signed personal feeds for your deadlines,
  interviews and review days. See
  [Calendar & RSS feeds](calendar-feed.md).

## Related

- [FAQ](faq.md) — short answers to common questions
- [Feature catalog](features.md) — everything the app ships
- [Troubleshooting](troubleshooting.md) — common problems and fixes
