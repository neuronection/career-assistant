# CSV file

Job postings from a comma-delimited CSV file served at a URL. It is the
right bundled engine when your openings already live in a spreadsheet
export that a web server can serve publicly.

- **A URL, not an upload.** The source config is one required `url` field
  (up to 1000 characters); the app fetches that CSV on each sync. There is
  no file-upload field and no credential slot.
- **Comma-delimited only.** The current parser reads comma-separated
  values (`csv.DictReader` defaults). The manifest carries an optional
  `delimiter` field, but the bundled connector does not apply it.
- **Identity is the row's.** `external_id` is the posting's identity
  within the source; the title is required too. Rows missing either are
  skipped, not guessed.
- **Incremental conditional GETs.** Unchanged files cost one cheap 304:
  the polite transport sends the stored ETag/Last-Modified back as
  validators.

## Columns

Required columns:

| Column | Meaning |
|---|---|
| `external_id` | Stable posting id within this source (max 300 chars) |
| `title` | Posting title (max 300 chars) |

Optional columns the parser maps (unknown columns are kept in the posting's
`raw` payload):

| Column | Meaning |
|---|---|
| `org` | Hiring organization name |
| `city`, `country` | Location fields |
| `remote` | Truthy when `1`, `true` or `yes` (case-insensitive) |
| `url` | Link to the original posting |
| `posted_at`, `expires_at` | ISO-8601 timestamps (`Z` accepted) |
| `salary_min`, `salary_max` | Plain numbers; `salary_currency` defaults to `USD` |
| `seniority`, `employment_type`, `onsite_policy` | Posting classifications |
| `skills` | Pipe-separated skill names (`python\|sql`) |

## When to use it

You already export or generate a spreadsheet of postings, can publish it
as a CSV file at a public HTTP(S) URL, and want the app to re-read that
file on sync.

## When NOT to use it

An upload workflow (this connector takes a URL), a feed that is not CSV
(use the RSS / Atom feed connector or the schema.org JobPosting page
connector), or a live ATS board where the public API connector gives
richer structured records. Semicolon- or tab-separated files are not read
correctly — export as comma-separated CSV.

## See also

- [Connector SDK overview](https://github.com/neuronection/career-assistant/blob/main/docs/dev/sdk/overview.md)
- [Career extensions on neuronection.com](https://neuronection.com/en/extensions/career/)
