# Research C2: SQLite with sqlite-vec or NumPy versus LanceDB

22 December 2026 · Research only. **One SQLite file can serve both lexical and dense retrieval.** On this manual, changing only the float32 vector engine did not change which labelled passages we found in the top ten. The decision depends more on whether a matrix stays resident, how much memory is available, how the lexical branch handles common words, and which native packages can run on a target machine.

## What changes the ranking?

The public Core baseline is from [Research B](2026-12-22-lexical-passage-retrieval.md). All experimental rows use list context. The SQLite-only row is a lexical control using 25 candidates here. The other experimental rows combine lexical and dense candidates. Columns 1/5/10 count queries with a labelled target out of 88; MRR is truncated at ten. Short/long counts top-ten hits out of 44 each. Gain/loss is paired at ten versus Core.

| Configuration | 1 | 5 | 10 | MRR | Short/long | Gain/loss |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Core API (B) | 39 | 61 | 66 | 0.5515 | 37/29 | 0/0 |
| SQLite + list | 41 | 63 | 67 | 0.5724 | 38/29 | 1/0 |
| SQLite + NumPy | 44 | 69 | 73 | 0.6326 | 39/34 | 7/0 |
| SQLite + vec0 float32 | 44 | 69 | 73 | 0.6326 | 39/34 | 7/0 |
| SQLite + vec0 INT8 | 44 | 69 | 73 | 0.6326 | 39/34 | 7/0 |
| SQLite + vec0 binary | 42 | 58 | 65 | 0.5610 | 38/27 | 1/2 |
| LanceDB DE | 49 | 70 | 75 | 0.6706 | 40/35 | 9/0 |
| FTS5 + Lance vectors¹ | 44 | 69 | 73 | 0.6326 | 39/34 | 7/0 |

¹ Offline control: substitute the **same SQLite FTS5** ranked candidates while holding the LanceDB dense results fixed. Not a second permanent database.

- All 96 lexical lists agreed in order with the respective Research C inputs. The LanceDB vector branch also reproduced C's 96 top-25 lists. Switching the lexical branch from FTS5 to German LanceDB FTS added the short diagnostic-buffer question and the natural-language OPC UA diagnostic-client question. This isolates the lexical branch, **not** stemming alone. The German terms, tokenization, fields and ranking can all differ.
- In the SQLite hybrids, INT8 changed two first-relevant ranks outside the top ten (14 → 15 and 12 → 11), with no top-ten loss. Both variants put the correct working-memory child first for the two 1214C queries and the correct `16#8382` row first. The four absent-code controls returned candidates before the rule and none afterwards in every hybrid. These are not general correctness guarantees.
- Of 2,400 dense top-25 positions across 96 queries, overlap by ID with the NumPy reference was 2,393 for vec0 float32, 2,392 for LanceDB, 2,366 for vec0 INT8 and only 142 for binary. Sorted similarity scores matched each representation's exhaustive reference within 0.000003, allowing equal-score IDs. The binary result is not just a cutoff artifact: dense-only with identifier handling hit 3/88 at ten, versus 71 for float32 and INT8. Do not select binary for this E5 setup.

## Performance and storage

On **all 96 manual inputs**, median warm vector-only CPU time was 3.24 ms for resident NumPy, 21.95 ms for vec0 float32, 26.04 ms for vec0 INT8, 2.15 ms for binary and 24.38 ms for LanceDB. For both branches together it was 11.09, 30.57, 33.60, 11.69 and 28.05 ms respectively. The broader question mix matters: the smaller panel below includes several expensive common-word queries.

The following table compares the **same 11 queries** at every size (zero-based case positions 0, 9, 25, 29, 32, 41, 57, 67, 74, 77, 86). One warm-up excluded from the panel; one observation per panel query. Vector scores verified again at both larger sizes for all 88 engine/size/query combinations against repeated-fixture exhaustive expectations. Binary was not scaled after the relevance result.

| Rows | Backend | MB | Build s | Open ms | Vector ms | Text ms | Both ms | Wall ms | Read MiB | Add ms |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 25662 | vec0 float32 | 53.12 | 1.57 | 4 | 21.73 | 35.13 | 57.22 | 196.54 | 117.16 | 5.17 |
| 25662 | SQLite + NumPy | 64.02 | 0.77 | 172.3 | 3.31 | 35.41 | 38.8 | 40.74 | 133.38 | 2.74 |
| 25662 | LanceDB DE | 45.54 | 0.88 | 1728.71 | 24.38 | 3.59 | 28.28 | 97.74 | 434.04 | 65.66 |
| 25662 | vec0 INT8 | 22.41 | 1.35 | 4.08 | 25.79 | 36.43 | 62.12 | 267.82 | 115.57 | 5.55 |
| 25662 | vec0 binary | 13.46 | 1.16 | 5.08 | 2.61 | 36.84 | 38.6 | 38.66 | 116.53 | 5.52 |
| 100000 | vec0 float32 | 204 | 6.85 | 3.66 | 82.86 | 149.66 | 232.92 | 445.61 | 117.28 | 9.49 |
| 100000 | SQLite + NumPy | 251.84 | 3.28 | 915.75 | 17.11 | 201.64 | 221.88 | 426.96 | 240.78 | 4.99 |
| 100000 | LanceDB DE | 175.4 | 2.98 | 1659.04 | 84.16 | 4.19 | 89.37 | 98.37 | 482.94 | 62.79 |
| 100000 | vec0 INT8 | 88.25 | 5.55 | 4.01 | 98.72 | 149.5 | 249.18 | 873.03 | 115.94 | 6.3 |
| 1000000 | vec0 float32 | 2007.29 | 75.21 | 4.31 | 831.31 | 1772.05 | 2606 | 9981.18 | 114.97 | 8.58 |
| 1000000 | SQLite + NumPy | 2489.86 | 41.59 | 6780.5 | 124.38 | 1604.44 | 1728.82 | 7723.81 | 1570.52 | 4.71 |
| 1000000 | LanceDB DE | 1746.32 | 29.09 | 1805.95 | 980.44 | 9.95 | 994.44 | 3011.27 | 488.79 | 68.98 |
| 1000000 | vec0 INT8 | 853.27 | 63.76 | 4.51 | 988.33 | 1614.07 | 2602.4 | 9484.04 | 115.27 | 16.11 |

- Time is **process CPU** except the Wall column (elapsed for both searches). Both is the median of per-query sums, not the sum of column medians. Searches return up to 25 IDs per branch; exclude model work, fusion, guard and evidence checks. Heavy competing load inflated elapsed times. The numbers are not installed Core API or CLI timings.
- MB is decimal file length before appending, summed across files for LanceDB. Build covers insertion, vector serialization or quantization and FTS finalization/commit from prepared blocks, not opening, inference or fixture generation. Separate processes built, read and appended. Open includes backend-specific loading and NumPy matrix materialization, not interpreter startup, common harness imports or a first query. Read MiB is whole read-process peak RSS including harness and source fixture, not incremental engine memory or OS page cache.
- **NumPy** was fastest for resident vector comparisons. At one million rows, materializing the matrix from individual SQLite BLOBs took 6.78 CPU seconds and the process peaked at 1,571 MiB. [Core opens SQLite per search](../../packages/knowflake/src/knowflake/index.py#L480); a long-lived matrix is not free or present today. A different BLOB layout or memory mapping was not tested.
- **sqlite-vec** avoided that resident copy. INT8 reduced the total manual file from 53.12 to 22.41 MB and the million-row file from 2,007 to 853 MB but did not make scans faster. Prefer float32 as the unquantized reference; INT8 is a space option to validate on new material.
- **LanceDB** delivered the lowest median combined CPU cost on the 11-query scale panel, despite slower million-row vector scans than vec0 float32. The large difference was the lexical branch. This is a reason to test realistic term distributions before changing backends, not evidence for a fixed migration threshold. There is no ANN index in this comparison.
- Add is one **96-row** synthetic append to both branches, excluding model work, readback and subsequent maintenance. New lexical and dense matches were visible immediately and after reopening, and excluded by the old-edition filter. NumPy's simple concatenation additionally took 1.29 CPU seconds at 1M and raised append-process peak to 3,045 MiB. LanceDB's indexed FTS count remained 1M until an explicit optimize raised it to 1,000,096. That maintenance run took 8.29 CPU seconds and the directory grew by 1,793 MB including retained files. This is not a mandatory per-append cost. SQLite committed both branches together.

## Editions, corrections and dependencies

- In a separate fixture with 181 rows from two actual editions, all five configurations returned the requested edition sets for preferred, explicit old, explicit new and history, in **both branches**. The lexical lists had 6, 3, 6 and 9 results and the dense lists 25 each. The fixture supplied the preferred capture ID; it did not test selection logic or authorization. NumPy selected eligible vectors before scoring; vec0 used metadata predicates and LanceDB used prefilters.
- On that fixture plus 96 synthetic rows, replacing one text and vector under an unchanged ID removed the old lexical match and changed the nearest neighbour, including after reopening. SQLite rollback preserved the old state in the probes. The float32 vec0 column accepted an SQL UPDATE. In **this build**, direct UPDATE with `vec_int8(?)` or `vec_bit(?)` failed with a float32 type error even though the constructors separately returned the correct types. A transactional delete and insert of the same ID passed rollback, commit and reopen checks. LanceDB used a matched merge. These are small checks, not crash or concurrency tests.
- A fresh standard SQLite connection could read FTS5 in the same file without loading vec0, but querying the vector table failed with `no such module: vec0`. The [sqlite-vec extension](https://alexgarcia.xyz/sqlite-vec/features/knn.html) is native code. The isolated test enabled loading only for the packaged module and disabled it immediately. Support and permission to load it are environment-dependent. This is not a test of every Core action without the extension.
- Clean-target, wheel-only uv dry runs against the local Python 3.12 cache resolved one distribution for sqlite-vec, one for NumPy and 16 for LanceDB alone. The E5 stack (ONNX Runtime + Tokenizers) already resolved NumPy: 20 distributions with NumPy, 21 with sqlite-vec, 32 with LanceDB. Counts are specific to these pins and platform. No macOS, Windows, other Python build or distribution packaging test. No new runtime requirement for Core. Read-only SQLite connections also reproduced the original top 25 for the first query with the old-edition predicate in all three vec0 formats after the append.

## Measurement boundary

- Same frozen cases and inputs as [Research C](2026-12-22-semantic-passage-retrieval.md). The regenerated inputs pass the original checksums. Historical M03 pilot only, **not** the integrated PDF converter. Same headings, bodies and 310 search-only list parents. Same pinned E5-small INT8 ONNX weights and tokenizer, 192-token budget, document batches and normalized 384-dimensional outputs. Queries encoded individually. Model weight precision and index vector precision are separate choices.
- The real case has 25,662 addressable targets. Keep the 44 × 2 answerable queries, four queries without a single supporting target and four absent-code controls separate. Evaluate known locations, not answer correctness or exhaustive relevance. Use the same literal guard on original text and the same lexical-first reciprocal rank fusion as C. Keep both top-25 lists until **after** fusion and identifier processing. No cross-encoder, automatic size cutover or approximate index.
- SQLite: one file per experiment, FTS5 Porter unicode61 over two fields with Core's quoted OR query and equal weights. One integer key per passage. Either a vec0 table with integer edition metadata, or ordinary float32 BLOBs read into an ID-ordered NumPy matrix on open. The latter is a warm in-process copy, not a second persistent database. NumPy uses dot product and partial selection. LanceDB: German stemming without stop-word removal, one text field, exact cosine scan and both branches in one table. The different lexical analyzers matter; compare the fixed-FTS control before attributing a difference to vector search.
- vec0 float32 and signed INT8 use cosine distance. For INT8, independently scale each document and query by 127 divided by its maximum absolute coordinate and round to nearest. Binary packs strictly positive coordinates and uses Hamming distance. No training or float32 rescoring. Duplicates and equal distances may give different IDs at the cutoff. The oracle compares sorted scores as well as ID overlap.
- The 100k and 1M scale fixtures repeat the same text and vector sequence with fresh integer IDs, truncating the last block. Repetition creates ties and atypical term frequencies. Scale runs measure cost, **not** relevance or a million distinct facts. Every build includes text, one edition field, keys and vectors; no evidence files, embedding inference, Core fallback indexes or validation. The synthetic rows all share one edition. Edition scope is tested separately.
- Isolated Linux ARM64, Python 3.12.8, SQLite 3.47.1, sqlite-vec 0.1.9, NumPy 2.5.5, LanceDB Embedded 0.42.1, PyArrow 27.0.0, ONNX Runtime 1.32.0, Tokenizers 0.22.2. Read-only source, network disabled for all document processing. Retrieval benchmarks run sequentially at low priority on one pinned CPU. No page-cache flush. Elapsed time varies on this shared host; no service-level latency claim.

**Recommendation:** keep the dependency-free default. For an optional short-lived SQLite path, take vec0 float32 and INT8 into validation on unseen data; for a resident application, keep NumPy as a real alternative. Retain LanceDB as the combined-search comparison. Test fresh-process cost with the actual model, realistic source filters and distinct documents before any backend decision. No product implementation, release or change to the evidence contract.

[Research C3](2026-12-22-german-fts5-retrieval.md) closes the two-query gap on this sample with a German FTS5 tokenizer. Explicit BM25 ordering is a separate performance candidate that does not require that tokenizer.
