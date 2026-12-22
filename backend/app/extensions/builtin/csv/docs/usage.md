# Usage

## Add the source

1. Export your postings as a **comma-delimited** CSV with a header row
   containing at least `external_id` and `title`.
2. Publish the file at a public HTTP(S) URL that the app can fetch (no
   login wall; the URL is capped at 1000 characters).
3. Open **Settings → Tools → Connectors → Add source → CSV file** and
   paste the **CSV URL**.
4. Save and sync.

There is no upload step and no configurable delimiter: the bundled parser
always reads commas even though the manifest declares an optional
`delimiter` property.

## What a sync does

- The URL is fetched through the polite runtime with its usual guards and
  a 10-requests-per-minute cap for this connector.
- A non-200 response lands as a `provider` error carrying the status code;
  the sync does not invent postings.
- Each row with `external_id` and `title` becomes a posting. Unknown
  columns ride along in `raw`; empty optional fields stay unset, and
  optional dates that do not parse stay unset. A malformed numeric salary
  aborts the parse (see Formatting details).
- The source is incremental: the first sync reads the whole file, later
  syncs send ETag / Last-Modified and an unchanged file answers **304 Not
  Modified**, finishing with zero items fetched.

## Formatting details

- **Dates** use ISO-8601 (`2026-01-31`, `2026-01-31T09:00:00Z`); values
  that do not parse stay unset.
- **Salaries** are plain numbers in `salary_min` / `salary_max` with a
  three-letter `salary_currency` (defaults to `USD`). Strip symbols such
  as `$` and thousands separators before export — a non-numeric value
  raises a parse error, which aborts that sync's parse: zero items land
  and the run records a `protocol` error.
- **`remote`** is true only for `1`, `true` or `yes` (any case).
- **`skills`** is one cell with pipe-separated names: `python|sql|dbt`.
- Keep `external_id` stable between exports so re-syncs update the same
  posting instead of creating a second identity.

## What to be careful at

- **Rows without identity are dropped.** A missing `external_id` or
  `title` skips that row without failing the sync.
- **Semicolon or tab exports look empty.** They are not split on comma, so
  the required headers never appear as columns.
- **Public files only.** Private, internal or credentialed URLs are out of
  scope; the fetch guard refuses reserved addresses.
