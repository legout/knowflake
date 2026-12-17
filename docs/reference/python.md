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

## Read and inspect

| Method | Result or purpose |
| --- | --- |
| `read(path, *, personal=False)` | Return a `Document`, including body, hash, metadata, citations and sections. |
| `resolve(citation, *, personal=False)` | Return `Evidence` for a bundle-relative path or anchored citation, or `PassageEvidence` for a `knowflake://` passage citation. |
| `search(query, *, limit=5, show_all=False, raw=False, personal=False, passages=False, source_id=None)` | Return a `SearchResult`; a miss has an empty `hits` list. `source_id` requires `passages=True`. |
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
| `ingest(*, text, title, source_id, scope="unknown")` | Store supplied text as a structured capture; returns an `IngestResult` (`created` or `reused`) that is searchable at once. |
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

## Sharing

`check_share(path, *, project_root=None)` checks the staged Git candidate.
It does not check Git history, secrets in prose or distribution rights.
