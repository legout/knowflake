# Command-line reference

```text
knowflake [--version] [--vault PATH] COMMAND ...
```

`--vault` selects a bundle. If omitted, Knowflake uses `KNOWFLAKE_DIR`,
or `~/knowflake` when the variable is unset. The option is also accepted
after a command. Run `knowflake COMMAND --help` for full arguments, defaults
and constraints.

| Command | Purpose |
| --- | --- |
| `init` | Create a bundle; optionally set `--language` and `--search-languages`. |
| `index` | Rebuild Markdown directory indexes and the SQLite FTS5 index. `--backend sqlite` instead refreshes only the [optional passage index](#optional-sqlite-passage-search); `--json` needs `--backend`. |
| `search` | Search the index; `--passages` returns sections, `--source-id ID` (with `--passages`) restricts hits to one source, `--capture-id ID` targets one capture whether preferred or not, `--history` includes every capture rather than each source's preferred one, `--json` emits one result, `--personal` includes personal notes, `--fts` uses raw FTS5 syntax, `--backend sqlite` (with `--passages`) searches the [optional passage index](#optional-sqlite-passage-search). |
| `eval` | Evaluate search ranking against a JSONL file of `q` and `gold` paths. |
| `add`, `idea` | Create a dated note or draft idea. |
| `capture` | Record a repeat-safe source snapshot. |
| `ingest FILE\|- --title T [--source-id ID \| --new-source] [--address A]` | Store an original file, or supplied text from stdin, as a structured capture, searchable at once. Without `--source-id`, a single exact repeat is reused; matching sources (same original or text hash, or a known address) are listed as candidates with exit 3 and nothing written; no match creates a new source. Repeat with a candidate's `--source-id` or with `--new-source` (a generated ID on every call; not combinable with `--source-id`). `--address` records the source address; an existing `--source-id` with a new address confirms a move: the source record marks it current and keeps earlier addresses as former (`current: false`), older captures keep their address, and unchanged content is reused rather than captured again. A PDF or other binary needs `--reading-copy TEXT`; `--metadata MAP` adds coverage and page locations; `--asset PATH` (repeatable) authorizes one local image relative to the reading copy; `--edition E` records the version; `--no-archive-original` keeps the digest, not the bytes. `--scope` defaults to the mapping, `full` for a text original, else `unknown`. `--json` emits the result. |
| `sources` | List each source with its title, number of captures and preferred capture. |
| `source ID` | Inspect one source: addresses, preferred capture, and each capture with edition, capture time, scope, archive state, preference and retained coverage warnings. |
| `promote CAPTURE_ID` | Make a finished capture the preferred one of its source and print it with its retained warnings. Saved citations keep their capture; an interrupted intake is rejected (`incomplete_capture`) until repeated. |
| `evidence` | Return capture metadata and sections as JSON, or the exact passage, `locations` and `original_status` for a `knowflake://` citation; `--verify` hashes the archived original and any figure image now (`figure_status`); a table row adds `row` and `table_passage_id`, and a supplied CSV table or row adds `table_status`. |
| `context CITATION --scope section\|parent\|neighbors` | Print the passage's `citation`, unchanged `text`, `scope` and separate same-capture `context` as JSON. |
| `cite CITATION --from-page PAGE` | Print the Markdown link to a `knowflake://` passage relative to `PAGE`; with `--json` the link is `markdown`. |
| `page` | Create or revise one canonical page. |
| `pages` | Plan, preview, apply or resume a linked draft batch. |
| `verify` | Record a real review with `--by human:<id>` or `agent:<id>`. |
| `doctor` | Diagnose index drift, local sources and integration gaps without repairing. |
| `repair` | Preview or apply an owner-confirmed legacy capture migration. |
| `lint` | Check structure; `--fix` rebuilds generated indexes, `--share` checks the staged Git candidate. |
| `orphans` | Report files without inbound links. |
| `graph` | Inspect `neighbors`, `path`, `impact` or `contradictions`. |
| `dedup` | Find candidate near-duplicates; default threshold is 0.75. |
| `retract` | Preview removal of a value read from stdin or a hidden prompt; `--apply` writes changes. |
| `selftest` | Run round-trip checks in temporary bundles; do not pass `--vault`. |

With `--json`, `index --backend`, `ingest`, `search`, `sources`, `source`, `promote`, `evidence`, `context` and `cite` print one JSON object on
stdout: a result, or `{"status": "error", "code": ..., "message": ...}` with
exit 1. An empty hit list is a success (exit 0). An ingest with coverage
`warnings` (for example an unmapped passage or a missing page) is a success;
an interrupted write reports `incomplete` with exit 1 and is finished by
repeating the same command. An ingest that needs a source choice reports
`needs_selection` with `candidates` (`source_id` and `title` only) and exit 3,
without prompting or writing; not resubmitting cancels it.

The JSON results mirror the Python objects: `sources` prints
`{"status": "ok", "sources": [...]}`, `source` prints one source and `promote`
one capture, each with `"status": "ok"` added (see the
[Python reference](python.md#sources-and-editions) for the fields). A passage
hit carries `preferred` and `warnings`; a search miss scoped with
`--source-id` or `--capture-id` lists the searched captures' known coverage
limits in `warnings`, so a miss is not taken as absence from the source. The
plain `search` miss keeps exit 1 and prints those limits as
`searched capture limit:` lines; `--json` exits 0 with an empty `hits` list. A broken preference (missing,
unusable or unfinished preferred capture) is an error, not a miss: `--json`
exits 1 with code `broken_preference`. `source` and `sources` report the same error.

## Optional SQLite passage search

```sh
knowflake index --backend sqlite
knowflake search "memory limit" --passages --backend sqlite --source-id manual
```

The first command builds `search-sqlite.db` in the bundle from the completed
structured captures and prints the build ID, analyzer, and capture and passage
counts. The file is replaced only when the new build is complete. It contains
source text: keep it out of Git, as with `index.db`. Nothing else creates or
refreshes it.

`retract` neither updates nor removes this index, so it can still hold the
retracted text even if `retract` does not list it. If you built it with the
command above, delete `search-sqlite.db` yourself after `retract --apply`, and
`.index.db.sqlite.tmp` if an interrupted refresh left one. Do not rely on a
refresh for this: it keeps the previous index when a retracted capture no longer
matches its binding. Leave a file of that name alone if it is not your
Knowflake index.

The search accepts the same source, capture, history, limit and `--all`
options and adds `backend`, `mode` (`text`) and `analyzer` to the JSON result.
It covers structured captures only, never notes, pages, legacy captures or
personal material, even with `--personal`. It treats the query as plain words:
`--fts` is rejected, and there is no partial-word fallback. An identifier such as `102-IN-38`
matches only that exact spelling. Promotion takes effect without a refresh.
Every search compares the indexed captures with their files.

| Code | Meaning |
| --- | --- |
| `index_unavailable` | There is no readable index, its build metadata is damaged, or it could not be built. |
| `stale_index` | A capture was added, changed or removed, or the index is incompatible. Refresh it. |
| `damaged_capture` | A capture no longer matches its binding. Repair the capture; a refresh fails too and keeps the previous index. |
| `broken_preference` | As in the default passage search; a refresh does not help. |
| `invalid_request` | The options cannot be combined, for example `--backend` without `--passages`. |

Errors exit 1, without falling back to the default index.

## Sharing check

`lint --share` examines staged files, not Git history, secrets in prose or
distribution rights. It is not permission to share. For safeguards on
writes, linked drafts and migrations, follow the respective how-to guides.
