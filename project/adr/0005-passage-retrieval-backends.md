# Keep SQLite as the offline default and LanceDB as an independent option

**Decision confirmed by the owner · 2026-12-22 · [Spec 0007 R1](../specs/2026-12-22-0007-passage-retrieval-and-publication.md).** Keep ordinary Knowflake search on SQLite FTS5 with no additional runtime dependency. Allow an explicit choice of SQLite or LanceDB for passage retrieval, with optional local embeddings in either case. A hybrid search takes lexical and vector candidates from the same backend. Knowflake applies common eligibility and citation rules regardless of how candidates are ranked.

## Why keep both?

[The single-manual comparison](../research/2026-12-22-german-fts5-retrieval.md) and [the mixed collection](../research/2026-12-22-cross-document-retrieval.md) found similar top-ten retrieval quality with comparable language settings. Requiring LanceDB would add installation cost to offline use. Limiting retrieval to SQLite would give up LanceDB's direct object-storage path. The local S3 simulation demonstrated that path, not production readiness. Neither result supports switching engines automatically at a particular collection size.

Keeping SQLite for the lexical half of every LanceDB search would require two matching indexes just to answer one query. Conversely, handing the final result limit to the engine too early can [discard a literal technical match](../research/2026-12-22-semantic-passage-retrieval.md). Keep candidate fusion and identifier policy under Knowflake's control. Do not promise identical rankings or a portable raw FTS5 query language across engines.

## Boundaries

- The [portable bundle](0002-portable-storage-and-rebuildable-indexes.md) remains authoritative. Search context, model output and database row identifiers cannot change [what a citation names](0003-stable-passage-identity-and-evidence-resolution.md). Losing the search index must not lose evidence or preferences.
- [Core intake and retrieval](0004-independent-packages-in-one-uv-workspace.md) remain available offline. Installing an optional package or opening a bundle cannot authorize a remote request. An index can contain readable text and vectors; permission to read locally is not permission to publish either.
- A [bundle publication](0006-read-only-bundle-publications.md) serves a different audience and may describe an older state than the working bundle. Its own index is not a second engine for local searches.
