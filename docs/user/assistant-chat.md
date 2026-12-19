# Chat and proposals

The assistant is grounded in your own catalog, profile and postings through
tool-calling. It can search jobs, pull job details, look up your matches and
answer questions — and it can help you *change* things, carefully.

Open it at `/chat`.

## Grounded answers

The chatbot searches jobs, pulls job details and looks up your matches through
tool-calling over your own data. Answers cite what they used, and long AI runs
show a progress trace you can read (the notes and timeline behind a reply).

It also reads your own activity: the application pipeline and one
application's timeline, upcoming application and university-admission
deadlines, your saved searches, recorded market history for a job family or
role, and the dimensions behind a single fit score. When there is nothing to
read it says **nothing tracked yet** and points at the page that creates it —
it never fills the gap with an invented summary.

## Proposals, never auto-apply

When you ask the assistant to change your profile, it does not just do it. It
proposes the change as a **proposal card**:

- The assistant **opens the item's full content before editing** (a
  server-enforced read-before-edit gate), so it edits what is actually there.
- Edits are **anchored and granular** — unique-anchor replacements, additive
  appends, per-item skill/achievement add/remove — never full-blob rewrites.
- Cards show a rendered **before/after preview** with the changed span
  highlighted.
- After you approve, you can **revert in one click**. Every change stays a
  signed review card.

Nothing is applied without your approval.

## Contextual "Ask AI" buttons

Throughout the UI, one-click **Ask AI** buttons open quick-assist actions
grounded in the surface you are on (a job, a posting, a CV section), so you
do not have to re-explain the context.

## The builder copilot

The main chat takes CVs as **per-message reference attachments** and hands off
to the builder copilot on build intent. The copilot:

- Applies templates, restyles tokens, edits sections and rewrites items as
  **validated operations** on one audited path shared with the UI buttons.
- **Sees the rendered output** — template previews and page screenshots are
  attached to its context, with a self-review critique round.
- Compiles an **automatic restorable snapshot per turn**, so every change is
  recoverable.

See [CV Studio overview](cv-studio.md) for the workspace it operates.

## Opening the assistant

The assistant opens as a **floating launcher** (bottom-right); the side panel
is an explicit choice from the view switcher and is remembered once you pick
it. No page opens with a docked panel taking width by default. `/chat` is the
full-page surface, and the same conversation moves between the launcher, the
side panel and the page.

## Dictation

The composer's mic turns speech into draft text. It appears unless the
effective `transcribe` assignment is explicitly unconfigured; in that case
the composer shows a full-width **Dictation unavailable** notice above the
input with a direct link to Settings → AI → Tasks. The notice can be
dismissed and stays dismissed for that user until the assignment is
configured again. If the configuration cannot be read, the mic stays visible
rather than locking the feature out on a guess.

## Postings in chat

Every posting has a short **ref id** the chatbot understands. You can ask for
open roles by board and recency, open a posting by reference, and get "Open in
Explore" deep-links straight from chat replies.

## MCP access

Your career data is drivable from external MCP clients (Claude Desktop, IDE
agents):

- The MCP server speaks **Streamable HTTP at `/api/v1/mcp-server`** (the
  local-only `/mcp` alias stays available), authenticated by a bearer
  **token** bound to you. Manage clients in **Settings → Tools → Connected
  clients**: pair a local harness with a one-time code (the browser never
  exchanges it) or create a one-time token (shown exactly once), label it,
  review its closed `career.read` / `career.propose` scopes, **rotate** it
  (the predecessor dies immediately) or revoke it with a confirm step.
  Copy-ready local setup snippets live next to the endpoint URL; pairing
  codes are bounded, rate-limited and single-use. Machine bearer tokens are
  accepted only on the MCP server routes (browser cookies/session tokens on
  those routes are rejected), and desktop app sign-in uses its own one-time
  shell bootstrap code — no token is ever placed in a URL or browser
  storage. Remote MCP and hosted OAuth stay off by default and are not
  advertised.
- The tool surface is an explicit closed allowlist of safe read tools plus
  **proposal-only** `profile_update` (Class-B approval card — never a direct
  write) when the admin proposal switch is on; mutation, inference, budget,
  destructive/approval and CV-generation tools are never exposed. Every call
  is recorded with redacted audited arguments (ids/counts/enums/digests only).
- **Resources** give a client read-first entry points:
  `career://profile` (privacy-minimized digest), `career://applications`
  (pipeline rows), `career://saved-searches` and `career://cv/{id}` (that
  CV's items and bullets). They are scoped to the token's owner; a token
  not bound to a user sees no user-data resources. Legacy migrated tokens
  remain local-only and are rejected on remote/OAuth paths or when remote
  MCP is enabled.
- **Prompts** package the common flows — `tailor_cv_to_posting`,
  `prepare_interview_plan`, `summarize_my_fit`. They carry references
  (ids) and instructions, never your data.
- **Every call is audited** (`mcp_tool_call`, visible in the recent-call
  list) and rate-limited per client host.
- **Writes are approval cards, never direct changes.** While an admin has
  the proposal switch on, a `career.propose` token sees proposal-only
  `profile_update`; `application_transition`, `cv_ops`, `run_autopilot` and
  `my_notifications` are never exposed over MCP. Each call creates a pending
  card in Connected clients (with its token label and request id as origin);
  approving it applies the change through the same service the app's forms
  use. Read-only tokens never see these tools. Migrated legacy tokens stay
  local-only and appear in the deprecated legacy panel for rotate/revoke.
- Admins can also register **external MCP servers** in Tools → MCP (the
  separate external client bridge) — tools are namespaced, disabled by
  default, enabled per tool, and every invocation is audited and budgeted.

## Bring your own LLM

Any OpenAI-compatible endpoint works (OpenAI, OpenRouter, Ollama, LM Studio).
Providers, models and per-task assignments live in **Settings → AI
Configuration** — stored in the database, encrypted at rest, with no AI
environment variables at all.

For offline development, the built-in **mock provider** is opt-in via
`CAREER_MOCK_AI=1` (or `./scripts/run-dev.sh --mock-ai`); production refuses to serve
mock results regardless.

## Related

- [Interview prep](interviews.md) — practice from the chat
- [Onboarding and your profile](onboarding-and-profile.md) — the data proposals edit
- [Feature catalog](features.md#the-assistant-chat) — the full assistant surface
