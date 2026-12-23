# Which part of Knowflake would LanceDB, Parquet or Vortex improve?

22 December 2026 · Research, not a decision or a benchmark result. No new corpus run, engine installation or format change. The question is whether a reader finds the right passage, in the right edition, and can still follow the citation after every index is deleted.

## Owner preference for the comparison · 22 December 2026

Option C: retain the standard-library Core with SQLite FTS5 as the default. For large collections, evaluate optional acceleration even without embeddings. If semantic search is added, prefer one database for lexical and vector retrieval in that mode, not a second permanent search service alongside SQLite. This is a preference for the evaluation, not adoption of a particular engine or a change to the portable evidence contract.

**Owner update:** retain LanceDB as an optional backend direction in its own right, especially for S3 object storage. Do not make it contingent solely on local collection size or beating SQLite on one relevance benchmark. [Research D](2026-12-22-cross-document-retrieval.md) compares both on a mixed collection and separately exercises a synthetic local S3 endpoint. No cloud access or implementation approved.

## What the current search does

[Core](../../docs/index.md) uses the Python standard library and SQLite FTS5. [Passage indexing](../../packages/knowflake/src/knowflake/common.py) uses `porter unicode61` over headings, bodies and aliases. [Search](../../packages/knowflake/src/knowflake/index.py) orders matches by `rank`, which [defaults to BM25](https://sqlite.org/fts5.html#sorting_by_auxiliary_function_results). It also prioritizes literal identifiers and can use a separate trigram fallback for unmatched words. The public [CLI](../../docs/reference/cli.md) accepts raw FTS5 syntax. A second BM25 implementation does not automatically preserve these behaviors.

Two questions precede a database change:

- **Does the text describe the right thing?** In the [manual pilot](2026-12-19-conversion-pilot.md) a row for CPU 1215C inherited a heading for 1214C. Fixing those headings removed that false match, but the ordinary top ten still missed the right answer. Separate extraction, section ownership, candidate recall and ranking. Do not embed a wrong heading and expect similarity to correct it.
- **What actually costs time?** In one [historical M03 profile](2026-12-19-retrieval-profile.md) with 25,662 passages, matching took 0.1021 s of 0.7118 s. Preference checking and a second structured validation together took 0.5186 s. These are not current timings or evidence that JSON decoding alone dominates. Measure matching, validation, citation resolution and total latency separately. A faster index cannot remove integrity checks.

[SQLite's Porter stemmer](https://sqlite.org/fts5.html#porter_tokenizer) targets English. For German manuals, compare `unicode61` without Porter against the current setup, then measure the separate effect of heading and table context. SQLite supports column weights in [BM25](https://sqlite.org/fts5.html#the_bm25_function). Keep quoted text and stored boundaries fixed throughout, as required by [ADR 0003](../adr/0003-stable-passage-identity-and-evidence-resolution.md).

## LanceDB as an optional retrieval index

LanceDB Embedded uses [Lance](https://docs.lancedb.com/oss/v0-42-1/basics/lance.md), its own columnar table format. Neither Parquet nor Vortex is required. Its [full-text index](https://docs.lancedb.com/oss/v0-42-1/search/full-text-search.md) can run without embeddings. The 0.42.1 docs describe English stemming, punctuation splitting, stop-word removal, a 40-character token limit and no token positions by default. German stemming is configurable. Test technical IDs, long codes and phrase queries explicitly; enabling positions does not implement SQLite's raw query language.

[Hybrid search](https://docs.lancedb.com/oss/v0-42-1/search/hybrid-search.md) combines text and vector lists by reciprocal rank fusion by default. This merges ranks, not raw BM25 and distance scores. [Exhaustive vector search](https://docs.lancedb.com/oss/v0-42-1/search/vector-search.md) gives a reference before approximating neighbors. It does not establish whether the embedding model understands the question.

One LanceDB table could serve both retrieval paths using separate full-text and vector indexes. As a benchmark control, compare that with keeping SQLite lexical hits and merging a vector list by stable passage identity. The latter preserves lexical behavior but has two indexes to keep current. Neither design should require a model for ordinary local search. Apply [scope filters before candidate limits](https://docs.lancedb.com/oss/v0-42-1/search/filtering.md) on both sides, including visibility, source, capture and edition policy. Verify eligibility against current bundle state; a promotion can change the answer without changing any passage bytes. Never resolve a citation by database row number. Record model revision and indexed representation for derived vectors.

## Where columnar files help

| Data | Recommendation | Reason |
|---|---|---|
| `source.json`, `capture.json`, reading copy and assets | Retain the current bundle contract | [ADR 0002](../adr/0002-portable-storage-and-rebuildable-indexes.md) requires readable, independently portable evidence. The companion binds passage identity, structure and locations. A binary replacement would require a reader, versioning and migration, not merely a cache rebuild. |
| `mapping.json` and `report.json` | Retain JSON | [Spec 0006 C5](../specs/2026-12-21-0006-cpu-pdf-conversion.md) distinguishes Core intake from converter diagnostics. Neither is the search index. |
| `extract --jsonl` | Keep as a pipe; derive files only from a validated stream | [Spec 0005 N2](../specs/2026-12-20-0005-native-pdf-text-extraction.md) delivers pages before the end and distinguishes a missing summary from a complete partial result. A file footer alone does not certify that every PDF page was emitted. |
| Many runs of query × passage × rank, page coverage or span geometry | Try Parquet first for reusable analysis | [Column chunks and row groups](https://parquet.apache.org/docs/file-format/) support reading selected fields, [nested columns](https://parquet.apache.org/docs/file-format/nestedencoding/) are possible and an [optional page index](https://parquet.apache.org/docs/file-format/pageindex/) can narrow reads. Keep hand-reviewed questions in a diffable format. |
| Repeated selective reads of large passage or span metadata | Compare Vortex with Parquet and existing SQLite only if this is costly | Vortex supports [projection, filters and row selection](https://docs.vortex.dev/api/python/io) and can [operate directly on some compressed arrays](https://docs.vortex.dev/concepts/arrays). A passage ID still needs a mapping to a row. Its [compatibility guarantee](https://docs.vortex.dev/specs/versioning) covers frozen wire formats; writers targeting older readers must choose compatible encodings. |

Neither columnar file alone supplies ranked full-text or nearest-neighbor retrieval. Do not maintain a second copy of the corpus just to feed LanceDB.

### Storage comparison

**Follow-up:** [Research A measurements](2026-12-22-passage-storage-benchmark.md) cover the real manual and scaling to 1M metadata rows. They do not measure text ranking or justify replacing the bundle format.

Compare JSON, JSONL, structured SQLite tables, Parquet, Vortex and Lance on the same passage metadata. Distinguish direct Lance dataset reads from reads through LanceDB. For the latter, fetch locators from the same table used for retrieval. Report storage and latency with any extra indexes identified separately. Test whether a separate columnar copy buys enough over that table to justify building and refreshing it. Compare metadata lookup with known passage IDs separately from the end-to-end search that discovers those IDs.

Use identical typed rows, validate round trips against the source, and measure bytes, write cost, peak memory, full scans, filtered scans and fetching the top ten locators including ID lookup. Include file opening and conversion to Python values. Keep private data local.

## First retrieval comparison

**Follow-up:** [Research B measurements](2026-12-22-lexical-passage-retrieval.md) compare the Core API, SQLite FTS5, LanceDB and DuckDB FTS on the same German manual. List context is a promising search-only experiment, not a change to stored evidence.

Use the [existing, independently checked manual examples](2026-12-19-conversion-pilot.md) as development cases, not a blind test. For `1214C Arbeitsspeicher`, M02 V4.5 p. 28 supports 100 kB. M03 V4.6 pp. 26 and 31 support 150 kB. M03 p. 28 has 100 KB for another property; p. 1270 has 200 kB for another controller. After promotion, check both ordinary retrieval and an old citation. Give credit for any independently verified equivalent support, not a particular generated passage number.

1. Fix the passages, eligible captures, result and context budgets. Label further questions directly from originals, reserving unseen cases by fact rather than paraphrase. Include identifiers, German prose, paraphrases, tables, repeated headings, edition changes and unsupported questions.
2. Compare current SQLite with controlled language and context variants, then LanceDB lexical search on the same passages. Separate engine differences from changes to the indexed text. Check the [existing filter and evidence guarantees](../specs/2026-12-19-0003-passage-search-performance.md) separately from relevance.
3. If lexical misses warrant it, compare exact vector search and both fusion choices with the same local model, candidate budget and fusion settings. Measure approximation only if exact search is too costly.
4. Report [Hit@1, Recall@5/10 and MRR@10](../handoff.md#evaluation-for-the-first-milestone) by question type. Count wrong editions, wrong entities and unsupported evidence separately. A nonempty list for an unanswerable question is not itself a false claim. Track cold/warm latency, index build and update time, disk and peak memory including model cost. Do not call a missing extraction a ranking failure.

The comparison should identify when an optional backend earns its installation and operating cost, not choose a mandatory replacement for SQLite. Report raw FTS5 compatibility separately: a user relying on `--fts` cannot assume a different query language behaves the same way.

[Research C measurements](2026-12-22-semantic-passage-retrieval.md) compare local embeddings, hybrid retrieval and reranking. One LanceDB table served both branches; retaining their combined candidates until after identifier handling recovered a status code missed by the native hybrid cutoff.

[Research C2](2026-12-22-sqlite-vec-retrieval.md) compares sqlite-vec, resident NumPy and LanceDB through one million rows. With the same FTS5 candidates, the float32 vector engines had identical top-ten hit outcomes on M03.

[Research C3](2026-12-22-german-fts5-retrieval.md) closes the two-query gap on this sample with a German FTS5 tokenizer. Explicit BM25 ordering is a separate performance candidate that does not require that tokenizer.
