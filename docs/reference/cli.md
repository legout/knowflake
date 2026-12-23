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
| `search QUERY --passages --remote TARGET [--publication ID]` | Search a [publication](#remote-search), read-only and without a local bundle. Needs `knowflake[s3,lancedb]`. |
| `eval` | Evaluate search ranking against a JSONL file of `q` and `gold` paths. |
| `add`, `idea` | Create a dated note or draft idea. |
| `capture` | Record a repeat-safe source snapshot. |
| `ingest FILE\|- --title T [--source-id ID \| --new-source] [--address A]` | Store an original file, or supplied text from stdin, as a structured capture, searchable at once. Without `--source-id`, a single exact repeat is reused; matching sources (same original or text hash, or a known address) are listed as candidates with exit 3 and nothing written; no match creates a new source. Repeat with a candidate's `--source-id` or with `--new-source` (a generated ID on every call; not combinable with `--source-id`). `--address` records the source address; an existing `--source-id` with a new address confirms a move: the source record marks it current and keeps earlier addresses as former (`current: false`), older captures keep their address, and unchanged content is reused rather than captured again. A PDF or other binary needs `--reading-copy TEXT`; `--metadata MAP` adds coverage and page locations; `--asset PATH` (repeatable) authorizes one local image relative to the reading copy; `--edition E` records the version; `--no-archive-original` keeps the digest, not the bytes. `--scope` defaults to the mapping, `full` for a text original, else `unknown`. `--json` emits the result. |
| `sources` | List each source with its title, number of captures and preferred capture. |
| `source ID` | Inspect one source: addresses, preferred capture, and each capture with edition, capture time, scope, archive state, preference and retained coverage warnings. |
| `promote CAPTURE_ID` | Make a finished capture the preferred one of its source and print it with its retained warnings. Saved citations keep their capture; an interrupted intake is rejected (`incomplete_capture`) until repeated. |
| `publish --to TARGET --selection FILE --preview` | List exactly what a [publication](#publication-preview) would disclose, offline and without writing. `--model DIR` states an index with vectors. |
| `publish --to TARGET --selection FILE --expect FINGERPRINT --operation-id UUID` | [Publish](#publish-to-s3) exactly the previewed selection with its own LanceDB index and make it current in one step. `--model DIR` as in the preview. Needs `knowflake[s3,lancedb]`. |
| `evidence` | Return capture metadata and sections as JSON, or the exact passage, `locations` and `original_status` for a `knowflake://` citation; `--verify` hashes the archived original and any figure image now (`figure_status`); a table row adds `row` and `table_passage_id`, and a supplied CSV table or row adds `table_status`. |
| `evidence CITATION --remote TARGET [--publication ID]` | Resolve a citation in a [publication](#remote-evidence), read-only and without a local bundle. `--verify` also hashes a published original and figure image. Needs `knowflake[s3]`. |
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
[Python result](python.md#preview-a-publication). To upload the approved listing,
see [Publish to S3](#publish-to-s3).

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
| `invalid_request` | The target is not supported, or `--preview` is combined with `--expect` or `--operation-id`. |
| `unreadable_input` | The selection file cannot be read. |
| `selection_invalid` | The selection is malformed, repeats an entry, names something that is not a capture of that source, omits a preferred capture, or names an original that no selected capture archived. |
| `incomplete_capture` | The intake of a selected capture did not finish. |
| `unreadable_source` | The `source.json` of a selected source cannot be read. |
| `damaged_capture` | A selected capture, its companion, or a required table or image is missing, altered, unreadable or a symlink. |
| `broken_preference` | As in the default passage search. |
| `original_unavailable` | The archive of an approved original is lost or altered, or the archive of any selected capture cannot be read. |
| `model_unavailable`, `model_mismatch` | A file of `--model` is missing or not the supported one. |

## Publish to S3

```sh
pip install "knowflake[s3,lancedb]"   # or knowflake[s3,lancedb-hybrid] with --model
export AWS_ACCESS_KEY_ID=... AWS_SECRET_ACCESS_KEY=... AWS_REGION=eu-central-1
knowflake publish --to "s3://example-bucket/manuals" --selection selection.json \
  --expect FINGERPRINT --operation-id "$(uuidgen | tr A-Z a-z)" --json
```

`--expect` is the fingerprint of the preview you approved, with the same target,
selection and `--model`. The operation ID is a lowercase UUID that you choose once
per publication. **Repeat it on every retry**: a committed operation is returned
as `reused` with its original publication ID, without uploading again, even after
local changes or a later publication, or if the selection file or model is gone.

The result has `status` (`created` or `reused`), `publication_id`, `bundle_id`,
`operation_id` and `fingerprint`; with `--json`, this `status` replaces `ok`.
The bundle is not changed. The command works on a private temporary copy, builds
the index from that copy, uploads it as a new version, reads every object back,
reopens the index from S3 and only then makes the version current. If the process
is killed, delete a leftover `knowflake-publish-*` folder from the temporary
directory. An interrupted upload stays in the bucket but is never current; nothing
is deleted automatically.

### Destination requirements

Use one trusted publisher, one bundle and one readership per prefix. Anyone who
can read the bucket can read every version, including interrupted uploads. The
store must honor `If-None-Match` and `If-Match` on single-object writes, return
ETags and show a replaced object at once. The credentials need `GetObject`,
`PutObject` and `ListBucket` for the prefix. Each file may have at most 256 MiB,
including index files, and is held in memory while it is sent. Path-style
addressing is used; without `endpoint` the host is `s3.REGION.amazonaws.com`.

**The first publication needs an empty prefix and permission to list it.** While
there is no `current.json`, the prefix may hold only interrupted uploads of the same
bundle and a zero-byte folder object for the prefix itself. Anything else, or more
than 100,000 objects, is a `destination_conflict`, and nothing is written.

### Credentials and environment

Credentials come only from `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and, if
needed, `AWS_SESSION_TOKEN`. Profiles, web identity and instance roles are not
used. The region is `AWS_REGION`, then `AWS_DEFAULT_REGION`, then `us-east-1`.
Certificates are always verified; `SSL_CERT_FILE` or `SSL_CERT_DIR` can name a
private CA.

These variables stop the command with `invalid_environment` before any request,
because they would change the approved connection (letter case is ignored):

| Variable | Refused |
| --- | --- |
| `AWS_ENDPOINT`, `AWS_ENDPOINT_URL`, `AWS_ENDPOINT_URL_S3` | If it is not the endpoint of the target; always for a target without one. |
| `AWS_SESSION_TOKEN` (empty), `AWS_TOKEN`, `SESSION_TOKEN`, `TOKEN` | Unless `AWS_SESSION_TOKEN` holds a token. |
| `AWS_SERVER_SIDE_ENCRYPTION`, `AWS_SSE_KMS_KEY_ID`, `AWS_SSE_BUCKET_KEY_ENABLED`, `AWS_SSE_CUSTOMER_KEY_BASE64` | Always. Set default encryption on the bucket instead. |
| `AWS_REQUEST_PAYER`, `AWS_CHECKSUM_ALGORITHM`, `AWS_DEFAULT_CONTENT_TYPE`, `AWS_USER_AGENT` | Always. |
| `AWS_PROXY_URL`, `AWS_PROXY_CA_CERTIFICATE`, `AWS_PROXY_EXCLUDES` | Always. `HTTPS_PROXY` works for an `https` endpoint. |
| `AWS_DISABLE_SYSTEM_CERTIFICATES`, `AWS_HTTP1_ONLY`, `AWS_HTTP2_ONLY`, `AWS_HTTP2_KEEP_ALIVE_INTERVAL`, `AWS_HTTP2_KEEP_ALIVE_TIMEOUT`, `AWS_HTTP2_KEEP_ALIVE_WHILE_IDLE`, `AWS_HTTP2_MAX_FRAME_SIZE`, `AWS_POOL_IDLE_TIMEOUT`, `AWS_POOL_MAX_IDLE_PER_HOST`, `AWS_RANDOMIZE_ADDRESSES` | Always. |
| All names in the three rows above without `AWS_`, such as `USER_AGENT` | Always; LanceDB reads them too. |
| `AWS_EC2_METADATA_SERVICE_ENDPOINT` | Always. |
| `OBJECT_STORE_CLIENT_*`, `LANCE_*` | Always. They change how LanceDB builds or reads the index. |
| `HTTP_PROXY`, `ALL_PROXY` | For an `http` endpoint, unless `NO_PROXY` lists its host; `*` does not count. |
| `AWS_ALLOW_HTTP`, `AZURE_STORAGE_ALLOW_HTTP`, `AZURE_STORAGE_USE_HTTP` | Unless `true` or `1` for an `http` endpoint, `false` or `0` for an `https` one. LanceDB reads all three for S3. |
| `AWS_REGION`, `AWS_DEFAULT_REGION` | If it is not a plain region name. |
| `AWS_PROFILE` (even empty) | If `AWS_REGION` and `AWS_DEFAULT_REGION` are both unset or empty. LanceDB could otherwise ask a metadata service for the region. Set `AWS_REGION`; a region in the profile is not enough. |

Settings for signing, addressing, certificate checks, conditional writes, bucket,
tagging and timeouts, such as `AWS_SKIP_SIGNATURE` or
`AWS_ALLOW_INVALID_CERTIFICATES`, have no effect. Neither do role and
container credentials, `AWS_OUTPUT` or `AWS_PAGER`. An `AWS_PROFILE` that is not refused
does not change the publication either: LanceDB reads the profile, but its region,
endpoints, keys, `credential_process`, SSO and role settings are not used.

### Publication errors

In addition to the preview's codes:

| Code | Meaning |
| --- | --- |
| `preview_changed` | The files, selection, target or index recipe no longer match `--expect`. Nothing was sent; review a new preview. |
| `operation_conflict` | This operation ID already published another fingerprint. |
| `destination_conflict` | The prefix belongs to another bundle, holds an unknown or damaged record, or is [not empty](#destination-requirements) before the first publication. |
| `publication_incomplete` | Not published, or it cannot be determined. Repeat with the same operation ID. |
| `publication_unavailable` | The store cannot be reached, the bucket does not exist, or an optional package is missing. |
| `access_denied` | The store refused the credentials. Without write permission this shows at the first upload. |
| `credentials_unavailable`, `invalid_environment` | See above. |
| `file_too_large` | A file exceeds 256 MiB. Nothing was sent. |
| `invalid_request` | Also: a malformed fingerprint or operation ID, or a file name that S3 cannot store below this prefix. |

## Remote evidence

```sh
pip install "knowflake[s3]"
export AWS_ACCESS_KEY_ID=... AWS_SECRET_ACCESS_KEY=... AWS_REGION=eu-central-1
knowflake evidence "knowflake://BUNDLE/CAPTURE/p000001" \
  --remote "s3://example-bucket/manuals" --verify --json
```

This prints the fields of local evidence plus `bundle_id` and `publication_id`. No
local bundle is needed, opened or searched for, and `--vault` is refused. The
target, credentials and refused environment variables are those of
[publishing](#credentials-and-environment). The search index is not used.

Each call reads the current publication afresh and stays within it. `--publication ID`
pins a committed one, so the evidence stays as it was then: `preferred` and
`warnings` are those of that publication. Pinning still needs `current.json`, whose
catalog proves that the ID was committed.

Records, reading copies and tables are always checked against their digests. An
altered table quotes nothing. `original_status` is:

| Value | Meaning |
| --- | --- |
| `not_archived` | No original was ever archived. |
| `withheld` | An original was archived, but not published. It is never requested. |
| `available` | The published original exists; with `--verify`, its bytes match. |
| `missing`, `damaged` | The published original is gone, or with `--verify` altered. If it was not published because the author's archive was already lost or altered, that state is reported. |

`verified_now` is true if `--verify` checked all published material of this evidence.
It is false if the original, image or table is missing, and never means that a
withheld original was checked.

### Read permissions

`GetObject` for the keys below the prefix is enough. Only `GET` and `HEAD` requests
for exact keys are sent. **Without `ListBucket`, S3 answers 403 for an object that does
not exist**, so a lost file or an empty prefix is reported as `access_denied`. Add
`ListBucket` for the prefix to tell the two apart.

A request ends after 14 seconds without data or 20 minutes in total; no further
request starts once a call has taken 20 minutes. Nothing is repeated automatically.
The needed files, but never the original, are held briefly in a private temporary
folder. If the process is killed, delete a leftover `knowflake-evidence-*` folder
from the temporary directory.

### Remote evidence errors

| Code | Meaning |
| --- | --- |
| `invalid_request` | The target, publication ID or option combination is not supported, or `--remote` is used without a `knowflake://` citation. |
| `invalid_citation`, `unknown_passage`, `damaged_capture` | As for local evidence. |
| `unknown_bundle` | The citation names another bundle than the destination. |
| `unknown_capture` | The capture is not in this publication. |
| `unknown_publication` | No committed publication has this ID. |
| `damaged_publication` | A record or required file is missing, altered or inconsistent. |
| `unsupported_publication` | The publication has another format version. |
| `publication_unavailable` | The store cannot be reached, holds no publication, or `knowflake[s3]` is not installed. |
| `access_denied` | The store refused a request. |
| `credentials_unavailable`, `invalid_environment` | As for publishing. The latter also reports an unusable temporary directory, such as one inside a bundle. |

## Remote search

```sh
pip install "knowflake[s3,lancedb]"   # or knowflake[s3,lancedb-hybrid] with --model
export AWS_ACCESS_KEY_ID=... AWS_SECRET_ACCESS_KEY=... AWS_REGION=eu-central-1
knowflake search "memory limit" --passages --remote "s3://example-bucket/manuals" --json
```

This searches the LanceDB table of the publication in place. Hits, order, snippets
and warnings are those of [`--backend lancedb`](#optional-lancedb-passage-search) over
a bundle with exactly the published captures and preferences. `--limit`, `--all`,
`--source-id`, `--capture-id`, `--history` and `--mode hybrid --model DIR` work as
there. The query is encoded locally; a model is never downloaded. A search never falls
back to another mode, publication or index.

No local bundle is needed, opened or searched for. `--vault`, `--fts`, `--personal` and
`--backend sqlite` are refused; `--backend lancedb` changes nothing. The target,
credentials and refused environment variables are those of
[publishing](#credentials-and-environment).

The result adds `bundle_id` and `publication_id`, also without a hit. Plain output
names the publication, and its paths are relative to the bundle. Each call selects the
current publication afresh, stays within it and keeps nothing for the next call.
**To repeat a search or resolve its hits as they were, pass its `publication_id` as
`--publication`** to `search` or [`evidence`](#remote-evidence).

### What a search checks

Records and the files behind each hit are checked against their digests, as for evidence.
For a hit on a table row, that includes its table. The index folder must hold exactly the
published objects with their published sizes, and the table must have the published number
of passages. Every hit must name a passage of a searched capture.

One listing of the publication folder also shows whether the source record and every file
of each preferred capture are there with their published size. If not, the search fails
with `broken_preference`, also without a match and before any index error. `--history` and
`--capture-id` skip this check, as in a local search. **A preferred capture altered
without changing its size is noticed only if the search reads the altered file**;
`evidence` always checks what it returns. Unknown objects outside the index folder are ignored.

**An index object altered without changing its size may go unnoticed.** It can then
hide a passage, or change the order, heading or snippet of a hit. A snippet is not
evidence: resolve the citation before you quote it.

### Search permissions and cost

A search needs `GetObject` and `ListBucket` for the prefix, nothing else. It sends only
`GET`, `HEAD` and, for the folder of the selected publication, list requests.

A search reads parts of the table, not all of it. Hybrid search is the exception: it
compares all eligible vectors, about 1.5 KB per passage. Example with 4000 passages
of 60 words from 8 captures and an index of 8 MB:

| Search | Requests | Transferred |
| --- | --- | --- |
| Full text, no match | 15 | 0.2 MB |
| Full text, 5 hits | 32 to 42 | 1 to 2 MB |
| Hybrid, 5 hits | 45 to 52 | 9 MB |

In this example the process needed about 200 MB of memory, or 800 MB with the model.

Each capture with a hit adds two requests for its files, and one for each table with a
hit on it or its rows. A miss limited with
`--source-id` or `--capture-id` fetches the searched captures for their warnings; any
other miss fetches none.

Listing takes one request per 1000 objects. If the folder holds more than 1000 unknown
objects, or a key that the client cannot name, only the index is listed and the files of
the preferred captures are downloaded instead.

Each index request can wait 14 seconds without data. LanceDB repeats a failed
request a few times. If it still fails, its listings are repeated
and the index objects are downloaded once, to tell denied access and damage from a network
failure. The
[time limits](#read-permissions) apply, except that a request for the index may still
start after 20 minutes. If the process is killed, delete a leftover
`knowflake-search-*` folder from the temporary directory.

### Remote search errors

The codes of [remote evidence](#remote-evidence-errors) that do not concern a citation, and:

| Code | Meaning |
| --- | --- |
| `invalid_request` | Also: a refused option combination, `--remote` without `--passages`, or a model without `--mode hybrid`. |
| `index_unavailable` | The index is missing, damaged or does not fit the publication, or has no vectors for a hybrid search. Known citations still resolve. |
| `broken_preference` | A file of a preferred capture is missing or altered. The author can publish again; `--history` or `--capture-id` may still find other captures. |
| `stale_index` | The index format, analyzer or vector recipe is not the one of this Knowflake version. The author must publish again. |
| `model_unavailable`, `model_mismatch` | As for local [hybrid search](#hybrid-search). |
| `access_denied` | Also: the store refused to list or read the index. |
| `publication_unavailable` | Also: reading the index failed although its objects are intact, or an optional package is missing. |

## Published objects

Schema version 1. All keys are below the prefix, all records are JSON.

| Key | Content |
| --- | --- |
| `current.json` | The only object that is ever replaced: `schema_version`, `bundle_id`, `publication_id` and `catalog_sha256`, the digest of that publication's catalog. |
| `publications/ID/catalog.json` | `schema_version`, `bundle_id` and `publications`: every committed publication up to and including this one, oldest first, each with `publication_id`, `operation_id`, `fingerprint` and `manifest_sha256`. |
| `publications/ID/manifest.json` | `schema_version`, `publication_id`, `operation_id`, all fields of the [preview](python.md#preview-a-publication), `objects` and `table`. |
| `publications/ID/files/PATH` | Unchanged bytes of each approved file and approved original at its bundle path. |
| `publications/ID/index/passages.lance/` | The LanceDB table with exactly the passages of the selected captures, one row each, with its full `citation`. |

In the manifest, `objects` lists `path` (relative to `publications/ID/`),
`sha256` and `bytes` of every file and index object. `table` has the `path` of the
table, `targets` (its row count) and `build`: `format`, `backend`, `analyzer`,
`bundle_id`, `vectors` if present, and `inputs`, the indexed captures by path. A
row's `capture` is the position of its path among the sorted `inputs`.

`manifest.json` is uploaded first and `catalog.json` last, so an interrupted upload
names its bundle. A version is published only if the catalog named by `current.json`
lists it, and the catalog holds each operation and publication ID once.
Neither a listing of the bucket nor the presence of a folder proves that.

## Sharing check

`lint --share` examines staged files, not Git history, secrets in prose or
distribution rights. It is not permission to share. For safeguards on
writes, linked drafts and migrations, follow the respective how-to guides.
