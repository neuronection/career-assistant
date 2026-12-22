# Usage

## Add the source

1. Open the public page that carries the posting's JSON-LD in a browser's
   page source and confirm it has a `<script type="application/ld+json">`
   block with a `JobPosting` object.
2. Copy that page's URL.
3. Open **Settings → Tools → Connectors → Add source → schema.org
   JobPosting page** and paste the **Page URL**.
4. Save and sync.

The field is the page URL itself (max 1000 characters); no upload, token or
header configuration exists.

## What a sync does

- The configured URL is fetched through the bundled polite transport with
  conditional GET headers from the previous run.
- A non-200 response lands as a `provider` error carrying the status code.
- A 200 response is scanned for `application/ld+json` scripts. Each block is
  JSON-parsed independently; invalid JSON blocks are ignored. The parser
  walks nested objects, arrays and `@graph` containers for
  `@type: JobPosting`.
- Each matching node becomes a posting, using `identifier` or `url` or
  `title` as its external id. Nodes without any of those are skipped
  (`name` is a title fallback only, not identity).
- Unchanged pages answer **304 Not Modified** on later syncs and finish
  without re-parsing the page.

## What to be careful at

- **JavaScript-rendered JSON-LD is invisible.** The connector reads the HTML
  the server returns, not a browser-rendered DOM.
- **One page per source.** A listing page with many `JobPosting` nodes can
  yield several postings, but the connector never crawls links.
- **Identity can move.** Prefer nodes with an `identifier`; if a page has
  only `url` or `title`, a rewritten page can produce a different identity.
- **Fields are optional.** Only values present in the JSON-LD are filled;
  missing company, location, salary or skills stay blank rather than guessed.
- **Accept the page's truth.** Description text is capped at 8000
  characters and skills at 60 entries.
