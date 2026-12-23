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
| `index` | Rebuild Markdown directory indexes and the SQLite FTS5 index. `--backend sqlite` or `--backend lancedb` instead refreshes only that optional passage index ([SQLite](#optional-sqlite-passage-search), [LanceDB](#optional-lancedb-passage-search)), with `--model DIR` including vectors for [hybrid search](#hybrid-search); `--json` and `--model` need `--backend`. |
| `search` | Search the index; `--passages` returns sections, `--source-id ID` (with `--passages`) restricts hits to one source, `--capture-id ID` targets one capture whether preferred or not, `--history` includes every capture rather than each source's preferred one, `--json` emits one result, `--personal` includes personal notes, `--fts` uses raw FTS5 syntax, `--backend sqlite` or `--backend lancedb` (with `--passages`) searches that optional passage index ([SQLite](#optional-sqlite-passage-search), [LanceDB](#optional-lancedb-passage-search)), with `--mode hybrid --model DIR` also by [meaning](#hybrid-search). |
| `eval` | Evaluate search ranking against a JSONL file of `q` and `gold` paths. |
| `add`, `idea` | Create a dated note or draft idea. |
| `capture` | Record a repeat-safe source snapshot. |
| `ingest FILE\|- --title T [--source-id ID \| --new-source] [--address A]` | Store an original file, or supplied text from stdin, as a structured capture, searchable at once. Without `--source-id`, a single exact repeat is reused; matching sources (same original or text hash, or a known address) are listed as candidates with exit 3 and nothing written; no match creates a new source. Repeat with a candidate's `--source-id` or with `--new-source` (a generated ID on every call; not combinable with `--source-id`). `--address` records the source address; an existing `--source-id` with a new address confirms a move: the source record marks it current and keeps earlier addresses as former (`current: false`), older captures keep their address, and unchanged content is reused rather than captured again. A PDF or other binary needs `--reading-copy TEXT`; `--metadata MAP` adds coverage and page locations; `--asset PATH` (repeatable) authorizes one local image relative to the reading copy; `--edition E` records the version; `--no-archive-original` keeps the digest, not the bytes. `--scope` defaults to the mapping, `full` for a text original, else `unknown`. `--json` emits the result. |
| `sources` | List each source with its title, number of captures and preferred capture. |
| `source ID` | Inspect one source: addresses, preferred capture, and each capture with edition, capture time, scope, archive state, preference and retained coverage warnings. |
| `promote CAPTURE_ID` | Make a finished capture the preferred one of its source and print it with its retained warnings. Saved citations keep their capture; an interrupted intake is rejected (`incomplete_capture`) until repeated. |
| `publish --to TARGET --selection FILE --preview` | List exactly what a [publication](#publication-preview) would disclose, offline and without writing. `--model DIR` states an index with vectors. Uploading is not supported yet. |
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

With `--json`, `index --backend`, `ingest`, `search`, `sources`, `source`, `promote`, `publish`, `evidence`, `context` and `cite` print one JSON object on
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
options and adds `backend`, `mode` (`text` or `hybrid`) and `analyzer` to the JSON result.
It covers structured captures only, never notes, pages, legacy captures or
personal material, even with `--personal`. It treats the query as plain words:
`--fts` is rejected, and there is no partial-word fallback. An identifier such as `102-IN-38`
matches only that exact spelling. Promotion takes effect without a refresh.
Every search compares the indexed captures with their files.

| Code | Meaning |
| --- | --- |
| `index_unavailable` | There is no readable index, its build metadata is damaged, or it could not be built. For hybrid search also: the index has no vectors, or the packaged SQLite extension is missing or cannot be loaded. |
| `stale_index` | A capture was added, changed or removed, or the index or its vectors are incompatible. Refresh it. |
| `model_unavailable` | Hybrid only: no model directory was given, a model file is missing, the optional packages are not installed, or inference failed. |
| `model_mismatch` | Hybrid only: a model file is not the supported one. |
| `damaged_capture` | A capture no longer matches its binding. Repair the capture; a refresh fails too and keeps the previous index. |
| `broken_preference` | As in the default passage search; a refresh does not help. |
| `invalid_request` | The options cannot be combined, for example `--backend` without `--passages`. |

Errors exit 1, without falling back to the default index or to another mode.

### Hybrid search

```sh
pip install "knowflake[sqlite-hybrid]"
knowflake index --backend sqlite --model DIR
knowflake search "how warm may it get in storage" --passages --backend sqlite --mode hybrid --model DIR
```

Hybrid search combines the full-text ranking with the exact cosine similarity
of local multilingual E5-small embeddings. Both parts are in
`search-sqlite.db`. Knowflake never downloads the model. Supply these two files of
[`intfloat/multilingual-e5-small`](https://huggingface.co/intfloat/multilingual-e5-small/tree/614241f622f53c4eeff9890bdc4f31cfecc418b3)
at revision `614241f622f53c4eeff9890bdc4f31cfecc418b3` in `DIR`; their SHA-256 is checked
on every use:

- `tokenizer.json`
- `onnx/model_qint8_avx512_vnni.onnx`

The refresh encodes each passage on its own, so a large bundle takes a while.
Repeat `--model DIR` on every refresh: one without it builds a full-text-only
index. Only the first 192 tokens of a passage with its heading count for the
similarity. Searching without `--mode hybrid` needs neither the model nor the
optional packages, on either kind of index.

Knowflake turns off the telemetry of ONNX Runtime, which runs the model, unless
`ORT_DISABLE_TELEMETRY` is already set. A Python program that imports
`onnxruntime` before its first hybrid call must set `ORT_DISABLE_TELEMETRY=1`
itself before that import.

Each search takes the best 25 eligible passages by text and by similarity, or
as many as `--limit` if that is higher, and ranks them together. Passages that
literally contain a requested identifier come first. A query of identifiers
alone returns only those, and nothing if none is among the candidates; use the
default `text` mode for an exhaustive identifier lookup. Similar passages
appear for almost any other query, so a hit does not mean that the question
is answered.

## Optional LanceDB passage search

```sh
pip install "knowflake[lancedb]"
knowflake index --backend lancedb
knowflake search "memory limit" --passages --backend lancedb --source-id manual
```

This backend works like the [SQLite one](#optional-sqlite-passage-search): the
same options, coverage, freshness check, result fields and error codes. It has
its own index, `search-lancedb/` in the bundle, and never reads `index.db` or
`search-sqlite.db`. Without the package, every call reports `index_unavailable`.

For [hybrid search](#hybrid-search), install `knowflake[lancedb-hybrid]`, add
`--model DIR` to `index`, and `--mode hybrid --model DIR` to `search`. The same
table then answers both modes; full text still needs no model. Candidates are
combined by the same rules as with SQLite.

Hit order can differ from SQLite because the text ranking does. LanceDB splits
text at whitespace and punctuation, reduces words to their English stems and
ignores case and accents; the result's `analyzer` says so. It scores heading,
text and labels as one field. Snippets mark only whole words spelled as in the
query, not other forms that also matched.

A refresh builds a new table next to the current one and then switches to it,
so a failed or killed refresh leaves the previous build in use. The next refresh
deletes what a killed one left. Only builds listed in `current.json` are ever
deleted. If `search-lancedb` is something else, or `current.json` is damaged, both
commands report `index_unavailable` and change nothing: check it, then move or
delete it yourself.

The directory contains source text. It includes a `.gitignore` that keeps it out
of Git; do not force-add it. `retract` neither updates nor removes it, even if it
does not list it. If you built it with the command above, delete the whole
`search-lancedb` directory yourself after `retract --apply`, while no
refresh is running. Leave it alone if it is not your Knowflake index.

## Publication preview

```sh
knowflake publish --to "s3://example-bucket/manuals?endpoint=https://storage.example.org" \
  --selection selection.json --preview
```

The preview lists the destination, sources with addresses, captures with edition
and coverage, every file with size and SHA-256, archive decisions, the index
recipe and a fingerprint. It reads only the selected material, writes nothing and
makes no network request. `--json` prints the fields of the
[Python result](python.md#preview-a-publication). Without `--preview` the
command is an `invalid_request`.

The selection file names every source and capture. Nothing is added implicitly:

```json
{"sources": {"manual": ["CAPTURE_UUID"]}, "originals": ["SHA256"]}
```

If a source has a preferred capture, the selection must include it. Archived
originals are withheld unless their digest is in `originals`. A
digest covers every selected capture that has it. A reading copy may still contain
the full text of a withheld original. The preview is neither a rights clearance nor
a secret scan.

The target is `s3://BUCKET/PREFIX`, for an S3-compatible service with
`?endpoint=https://HOST[:PORT]`. `http` is accepted only for `localhost`,
`127.0.0.0/8` and `[::1]`. Bucket and prefix are taken literally, without
percent-decoding. Letter case, a default port and IPv6 notation in the endpoint
make no difference to the fingerprint; `localhost` and `127.0.0.1` are different
endpoints. Environment settings are never used.

A capture with a stored image name that contains a percent escape, such as
`a%20b.png`, is refused by the preview.

| Code | Meaning |
| --- | --- |
| `invalid_request` | The target is not supported, or `--preview` is missing. |
| `unreadable_input` | The selection file cannot be read. |
| `selection_invalid` | The selection is malformed, repeats an entry, names something that is not a capture of that source, omits a preferred capture, or names an original that no selected capture archived. |
| `incomplete_capture` | The intake of a selected capture did not finish. |
| `unreadable_source` | The `source.json` of a selected source cannot be read. |
| `damaged_capture` | A selected capture, its companion, or a required table or image is missing, altered, unreadable or a symlink. |
| `broken_preference` | As in the default passage search. |
| `original_unavailable` | The archive of an approved original is lost or altered, or the archive of any selected capture cannot be read. |
| `model_unavailable`, `model_mismatch` | A file of `--model` is missing or not the supported one. |

## Sharing check

`lint --share` examines staged files, not Git history, secrets in prose or
distribution rights. It is not permission to share. For safeguards on
writes, linked drafts and migrations, follow the respective how-to guides.
