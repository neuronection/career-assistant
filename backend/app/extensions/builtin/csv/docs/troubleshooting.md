# Troubleshooting

Symptom → cause → fix for the CSV file connector.

| Symptom | Cause | Fix |
|---|---|---|
| Sync log shows a `provider` error with a status code | The URL answered non-200 — gated, moved or temporarily down | Open the URL in a browser; use the public final URL (the source does not send credentials) |
| Sync log shows a `protocol` error mentioning a parse error | The body is not valid CSV (broken quoting) or a salary field is not a number — parsing aborts and zero items land | Re-export valid comma-separated CSV; keep `salary_min` / `salary_max` as plain numbers |
| Sync succeeds with 0 postings but the file has rows | Rows lack the required `external_id` or `title`, or the file is semicolon/tab-separated | Add both required headers; export comma-separated — the connector ignores the manifest `delimiter` field |
| Sync finishes instantly with 0 postings | Usually correct: the file answered 304 Not Modified from the stored ETag/Last-Modified | Nothing to fix unless you expected a change; check the source file and run again |
| Values look shifted into the wrong columns | The file contains separator or quoting problems, or a comma inside an unquoted field | Quote fields that contain commas and use a standard CSV writer |
| `remote`, salary or skills are missing | The values used shapes the parser does not read (`remote` needs `1`/`true`/`yes`; skills are pipe-separated; invalid dates stay unset) | Fix the cell format and re-export |
| A posting stays after its CSV row is removed | Sync upserts rows only; rows missing from the CSV are not deleted | Leave it to expire via `expires_at` or the 45-day max age, or remove the source to delete its postings |
| Fetch is refused for a private or reserved address | The URL points at a local, private or reserved host or uses a non-HTTP(S) scheme | Serve the CSV from a public HTTP(S) URL |

Nothing here helps? The sync log's error code is the contract's closed
vocabulary —
[Extension troubleshooting](https://github.com/neuronection/career-assistant/blob/main/docs/user/extension-troubleshooting.md)
in the user guide explains what each code means and what it rules out.

## See also

- [Connector SDK overview](https://github.com/neuronection/career-assistant/blob/main/docs/dev/sdk/overview.md)
- [Career extensions on neuronection.com](https://neuronection.com/en/extensions/career/)
