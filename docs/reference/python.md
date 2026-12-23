# Python API reference

Import the public API from `knowflake`. Paths passed to `Bundle.read` and
`Bundle.resolve` are relative to the selected bundle, not the current
working directory. Opening a bundle never creates it or rebuilds an index.

## Bundle lifecycle

| Method | Purpose |
| --- | --- |
| `Bundle(path, *, project_root=None)` | Open an existing bundle. The default project root is the bundle's parent. |
| `Bundle.init(path, *, language=None, search_languages=None, project_root=None)` | Explicitly initialize a bundle and return it. |
| `index()` | Rebuild generated directory and search indexes. |
| `refresh_search(*, backend, model=None)` | Build or replace the optional passage index; `backend` is `"sqlite"` or `"lancedb"`, each with its own index. `"lancedb"` needs the extra `knowflake[lancedb]`, or `knowflake[lancedb-hybrid]` with vectors. `model` names the local E5-small directory and adds vectors for [hybrid search](cli.md#hybrid-search); without it the new index is full text only, even if the previous one had vectors. Return a `SearchBuild` with `build_id`, `backend`, `modes` (`("text",)` or `("text", "hybrid")`), `analyzer`, `captures` and `targets`. A failed refresh keeps the previous index. The index holds source text and `retract` does not remove it; see the cleanup steps for [SQLite](cli.md#optional-sqlite-passage-search) and [LanceDB](cli.md#optional-lancedb-passage-search). |

## Read and inspect

| Method | Result or purpose |
| --- | --- |
| `read(path, *, personal=False)` | Return a `Document`, including body, hash, metadata, citations and sections. |
| `resolve(citation, *, personal=False, verify=False)` | Return `Evidence` for a bundle-relative path or anchored citation, or `PassageEvidence` for a `knowflake://` passage citation, with supplied `locations` (`pdf_page`, `printed_label`) and `original_status` (`not_archived`, `available`, `missing`, `damaged`). `verify=True` hashes the archived original now and sets `verified_now`; without it a changed archive is not detected. A figure passage also has `figure_status` (`available`, `missing`, `not_supplied` for a mapped figure whose image was not supplied, or after `verify=True` `damaged`). A table row has `row` (1-based logical data record after the header) and `table_passage_id` (its enclosing table); a table passage has its own ID there and no row. A supplied CSV table and its rows have `table_status` (`available`, `missing`, `damaged`); the CSV is hashed on each resolution and an unavailable one quotes nothing. A CSV table with rows not reliably mapped carries that limitation in `warnings`. |
| `context(citation, *, scope="section")` | Return a `PassageContext` from the same capture: `citation`, `text` (the unchanged quotation), `scope` and `context`: the section's or parent section's text for `section`/`parent`, or `{"before", "after"}` neighboring passages for `neighbors`; `None` where absent. |
| `cite(citation, *, from_page)` | Return the Markdown link to a `knowflake://` passage relative to the bundle page `from_page`, for example `[Manual A](../sources/manual/<capture>/capture.md "knowflake://...")`. The destination opens the reading copy in any Markdown reader; the quoted title keeps the exact identity. `read` lists that URI in `Document.citations`, and `impact` on the cited capture finds the page, even after another capture is promoted. |
| `search(query, *, limit=5, show_all=False, raw=False, personal=False, passages=False, source_id=None, capture_id=None, history=False, backend=None, mode=None, model=None)` | Return a `SearchResult`; a miss has an empty `hits` list. `source_id`, `capture_id` and `history` require `passages=True`. Passage search covers each source's preferred capture only, and every capture of a source without a preference; `history=True` includes all captures, `capture_id` targets one capture regardless of preference. Neither overrides `personal` or `show_all`. A structured passage hit has `preferred` and `warnings` (the capture's scope and coverage limits); a miss scoped to a source or capture has the searched captures' limits in `SearchResult.warnings`. `backend="sqlite"` or `backend="lancedb"` searches that index of `refresh_search` and returns a `PassageSearchResult`, which adds `backend`, `mode` and `analyzer`; it requires `passages=True`, rejects `raw=True`, covers structured captures only and raises `KnowflakeError` such as `stale_index` instead of falling back. With a backend, `mode` is `"text"` (default) or `"hybrid"`; `"hybrid"` requires `model`, the local E5-small directory, and an index built with it. See the [scope and error codes](cli.md#optional-sqlite-passage-search) and the [LanceDB differences](cli.md#optional-lancedb-passage-search). |
| `sources()`, `source(source_id)` | Return `SourceInfo` for every visible source, or one (`KnowflakeError` `unknown_source` otherwise). |
| `eval(cases)` | Evaluate ordinary page ranking for dictionaries containing `q` and `gold`. |
| `neighbors(path)`, `path(start, goal)` | Inspect directed edges or find the shortest path, traversing links in either direction. |
| `impact(path)`, `contradictions(path=None)` | Inspect dependent files and declared conflicts. |
| `lint(*, fix=False)`, `doctor()`, `orphans()`, `dedup(threshold=0.75)` | Inspect bundle health. Only `lint(fix=True)` writes generated indexes. |

`resolve` without a fragment returns the whole document. Missing bundles,
files or indexes raise `FileNotFoundError`; invalid paths and missing or
ambiguous anchors raise `ValueError`. Passage citations, unsupported
`bundle.json` or companion versions and damaged structured captures raise
`KnowflakeError`, a `ValueError` with a stable `code`. Personal material requires explicit
opt-in for reads and search.

## Write

| Method | Purpose |
| --- | --- |
| `add(title, body, ...)`, `idea(text, ...)` | Write a dated note or draft insight. |
| `capture(title, body, *, source, ...)` | Write or reuse a source capture. |
| `ingest(path=None, *, text=None, reading_copy=None, metadata=None, title, source_id=None, address=None, new_source=False, scope=None, archive_original=True, assets=(), edition=None)` | Store supplied text, or an original file with its reading copy and optional JSON page mapping, as a structured capture searchable at once. A permitted original is archived once under `_raw/sha256/<digest>/`; `archive_original=False` keeps only its digest. `assets` explicitly authorizes individual local images, and CSV files named by a mapping `table` item, by path relative to the reading copy; each must be embedded in the reading copy, as its own block or inline within a paragraph, and is copied with the capture. Absolute paths, traversal, symlinks and URLs are rejected; Markdown references and mappings never authorize a read. `edition` records the publisher's version. A PDF or other binary without `reading_copy` raises `KnowflakeError` with code `reading_copy_required`. Returns an `IngestResult`: `created` or `reused` (even with coverage `warnings`), or `incomplete` when the write was interrupted; repeat the same call to finish it. Without `source_id`, a single exact repeat is reused, sources sharing the original or text hash or a known `address` return `needs_selection` with `candidates` (`source_id`, `title`) and nothing written, and no match creates a new source. Resubmit with a candidate's `source_id`, or `new_source=True` for a generated ID (`ValueError` with `source_id`). An existing `source_id` with a new `address` confirms a move: `source.json` marks it `current` and keeps earlier addresses with `current: false`; older captures keep their address, and unchanged content is reused rather than captured again. Candidate matching reads only visible `sources/` material. |
| `promote(capture_id)` | Persist the explicit preference of a finished capture for its own source and return its `CaptureInfo`, including retained `warnings`. Raises `KnowflakeError` with `incomplete_capture` for an interrupted intake and `unknown_capture` for a capture not in the bundle. |
| `page(kind, title, body, ...)` | Create a page; revisions require `expect_sha256` and `reason`. |
| `verify(path, *, by)` | Record an actual review. |
| `page_paths(pages)`, `preview_pages(pages)` | Plan or preview a linked draft batch without writes. |
| `apply_pages(pages, *, expect_preview)`, `resume_pages(job_id)` | Apply an approved preview or resume a named interrupted job. |
| `preview_repair(mapping=None)`, `write_mapping(target)`, `apply_repair(mapping)` | Plan and, with approval, migrate legacy captures. |

Single writes return a `WriteResult` with the bundle-relative path and index
report; an existing capture may have no index report. See the [writing guide](../how-to/write.md)
for revision and evidence requirements. Consult the method signatures in
[reader.py](https://github.com/legout/knowflake/blob/main/packages/knowflake/src/knowflake/reader.py)
for the full keyword arguments.

## Sources and editions

`SourceInfo` has `source_id`, `title`, `path` (the `source.json`),
`addresses`, `preferred_capture_id` (`None` without a preference) and
`captures`, oldest first. Each `CaptureInfo` has `capture_id`, `source_id`,
`path`, `title`, `edition`, `captured_at`, `scope`, `coverage`,
`original_sha256` (captures sharing it transcribe the same original revision),
`original_status`, `preferred` and `warnings`. An ingest result is
`preferred` when it is the source's current capture.

The first capture whose scope is `full` and whose expected content is
accounted for becomes preferred automatically if the source has none. An
excerpt, a capture of unknown scope, one with coverage gaps or one whose
mapping is inconsistent (passages without locations, or text mapped to a page
reported blank or failed) becomes
preferred only through `promote`, and keeps its warnings afterwards. A later
edition, corrected reading copy or complete intake never changes an existing
preference. Promotion changes ordinary current lookup, never a saved
citation: `resolve` returns the cited capture with `preferred` false when it
is historical. Current passage search raises `KnowflakeError` with
`broken_preference` when a source's preferred capture is missing, unusable,
belongs to another source or did not finish intake; it never substitutes
another capture. `source()` and `sources()` raise the same error. `history=True`,
`capture_id=`, `index()` and `resolve` are unaffected.
`index()` regenerates each source's overview in
`sources/<source-id>/index.md`, linking every capture with its edition and
preference, from `source.json` and the captures.

## Preview a publication

`bundle.preview_publication(target, selection, model=None)` returns a
`PublicationPreview`: exactly what publishing this selection would disclose. It
reads only the selected material, writes nothing and uses no network. The
[CLI reference](cli.md#publication-preview) describes the target, selection
and error codes. `model` names the local E5-small directory and adds vectors to
the stated index recipe; its files are verified, not loaded.

```python
preview = bundle.preview_publication(
    "s3://example-bucket/manuals?endpoint=https://storage.example.org",
    {"sources": {"manual": [capture_id]}, "originals": []},
)
```

| Field | Content |
| --- | --- |
| `fingerprint` | SHA-256 over all other fields and their format version. It changes with any selected choice, file, preference, archive decision, index recipe or destination. It does not depend on the bundle's location or the model directory. |
| `destination` | `endpoint` (`None` for the provider's default), `bucket`, `prefix`. |
| `bundle_id` | The bundle UUID. |
| `index` | `backend`, `analyzer`, `modes` and `vectors` (the vector recipe, or `None`). |
| `sources` | By `source_id`: `title`, `addresses`, `preferred_capture_id`, `record` (the `source.json` file) and `captures`. |
| `captures` | By `capture_id`: `title`, `edition`, `captured_at`, `scope`, `coverage` and `warnings` as in `CaptureInfo`; `extraction` (supplied provenance or `None`); `files`; and `original` with its recorded `sha256` and `status`. |
| `files` | Each has `path`, `sha256`, `bytes` and `kind`: `reading_copy`, `companion`, `table` or `image` (`record` for `source.json`). |
| `originals` | Only the approved archived originals: `sha256`, `bytes` and every selected capture with this digest in `captures`. |

`original.status` is `included`, `withheld` (archived locally, not selected),
`not_retained` (this capture never archived it), or `missing` or `damaged` for a
lost or altered archive.

## Publish

`bundle.publish(target, selection, model=None, *, expect, operation_id)` uploads
the approved selection and makes it current in one step:

```python
operation_id = str(uuid.uuid4())  # Keep it: every retry must repeat it.
result = bundle.publish(target, selection, expect=preview.fingerprint, operation_id=operation_id)
```

It returns a `PublicationResult` with `status` (`"created"`, or `"reused"` if this
operation was already committed), `publication_id`, `bundle_id`, `operation_id`
and `fingerprint`. Failures raise `KnowflakeError`. It needs
`knowflake[s3,lancedb]`, or `knowflake[s3,lancedb-hybrid]` with `model`. The
first publication needs an empty prefix and permission to list it. The
[CLI reference](cli.md#publish-to-s3) describes the credentials, environment,
error codes and [published objects](cli.md#published-objects).

## Read a publication

`Publication(target, version=None)` names one S3 destination and sends no request.
`resolve(citation, verify=False)` returns the evidence of a `knowflake://` citation
without a local bundle or search index:

```python
from knowflake import Publication

evidence = Publication("s3://example-bucket/manuals").resolve(citation, verify=True)
pinned = Publication("s3://example-bucket/manuals", version=evidence.publication_id)
```

Without `version`, every call reads the current publication afresh; with it, that
committed publication. The result is a `PublishedEvidence`: all fields of
`PassageEvidence` with the same meaning, plus `bundle_id` and `publication_id`.
`original_status` can also be `withheld`. It needs only `knowflake[s3]` and
permission to read objects. Failures raise `KnowflakeError`. The
[CLI reference](cli.md#remote-evidence) describes the states, permissions, limits
and error codes.

`search(query, *, limit=5, show_all=False, source_id=None, capture_id=None,
history=False, mode="text", model=None)` finds passages in the publication:

```python
found = Publication("s3://example-bucket/manuals").search("memory limit", source_id="manual")
pinned = Publication("s3://example-bucket/manuals", version=found.publication_id)
evidence = [pinned.resolve(hit.citation) for hit in found.hits]
```

It returns a `PublishedSearchResult`: a `PassageSearchResult` with the same meaning as
for `Bundle.search(..., passages=True, backend="lancedb")`, plus `bundle_id` and
`publication_id`, also without a hit. It needs `knowflake[s3,lancedb]`, or
`knowflake[s3,lancedb-hybrid]` with a `model` directory and `mode="hybrid"`, and
permission to read and list. The [CLI reference](cli.md#remote-search) describes the
checks, cost and error codes, such as `broken_preference` when a preferred capture
is missing or altered.

## Sharing

`check_share(path, *, project_root=None)` checks the staged Git candidate.
It does not check Git history, secrets in prose or distribution rights.
