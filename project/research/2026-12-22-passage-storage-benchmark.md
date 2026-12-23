# Research A: storing and looking up passage metadata

22 December 2026 · Local measurements for the [retrieval and storage comparison](2026-12-22-retrieval-and-columnar-storage.md). No product, dependency, format or migration decision. This measures **known locations**, not which passages answer a question.

## What to do next

- **Keep the portable bundle.** The current JSON companion carries more information than the measured locator rows. The [binding and recovery contract](../adr/0002-portable-storage-and-rebuildable-indexes.md) is not optional. None of the candidate lookups verifies that a quotation still agrees with the original.
- **Test SQLite first for an accelerated Core lookup.** At 1M rows, ten scattered lookups took 0.24 ms of CPU time. Even at that size, metadata lookup alone did not justify a dependency. A normalized schema with a page index cut the five-page filter to 0.25 ms. These are experimental tables, not today's FTS5 index.
- **Use Vortex as the comparison for scans and space.** At 1M rows its 8.50 MB file and 5.16 ms two-column scan beat the other tested layouts. Parquet is a useful exchange option, not the fastest random-access path in this test. For a single manual, Vortex also beat SQLite for a batch of 100 locations.
- **Evaluate LanceDB for combined retrieval, not as a prerequisite for metadata.** Direct Lance and LanceDB stored essentially the same bytes. If hybrid search earns its place, first try returning locators from the search table. This study does not justify a second permanent copy in Vortex or Parquet. Test ranking, language, identifiers, visibility and edition selection in Research B before deciding.

## Real input and integrity

The [M03 pilot](2026-12-19-conversion-pilot.md) produced a 1,456-page LiteParse reading copy, not the product of #51. On Core `617b395` (unchanged through `04b59a1`), [structured_capture](../../packages/knowflake/src/knowflake/common.py) accepted the actual companion and Markdown. It yielded 3,131,088 reading bytes, 2,521 sections, 19,478 top-level passages and 6,184 nested table rows. The 25,662 citable targets have dense IDs, one physical page each. This is not a check of the accuracy of the pilot's table assignments.

The actual JSON companion occupied 6,352,152 bytes; compacting it gave 3,040,158 bytes and gzip level 6 on the original gave 385,053 bytes. Compression is not random access. These variants retain sections and the full record, unlike the flat layouts below.

| Actual companion operation | Wall ms | CPU ms |
| --- | ---: | ---: |
| Read and hash companion only | 5.09 | 5.05 |
| Read and decode JSON with plain Python json.loads | 97.64 | 90.07 |
| Read Markdown and validate structured capture | 320.39 | 277.02 |
| Materialize all targets from an already validated capture | 9.38 | 9.38 |
| Read ten texts from the already materialized target list and body | 0.049 | 0.046 |

Independent measurements, not additive. Five trials, or 51 for cached text, medians. The last row excludes loading, validation and construction of the list. Do not equate faster lookups with faster end-to-end search. The [earlier profile](2026-12-19-retrieval-profile.md) also found substantial work outside matching. First measure whether one validated read can safely serve multiple hits in a single request; never skip integrity checks or assume files cannot change across requests.

## Comparable storage experiment

Each row holds the capture UUID, numeric passage ID, kind, section, physical page, UTF-8 start and end offsets, parent table ID and row number. Nulls are retained. Table rows inherit the table's section. No body text, section tree, assets, model, FTS or vector index. Compare the same nine logical fields, **not** the size of a complete bundle. The UUID is implicit in each JSON/JSONL filename; other base layouts have a UUID column.

The 1k and 10k cases are prefixes. M03 is the full real set. For 100k and 1M, repeat the measured rows under distinct deterministic UUIDs, truncating the last capture. The 1M case contains 39 captures, not a million independent documents. Repeated patterns favor compression. All data stayed local.

### Bytes on disk

Decimal MB, sum of file lengths before append, including format metadata and the SQLite primary key. Not allocated blocks.

| Format | 1k | 10k | M03 | 100k | 1M |
| --- | ---: | ---: | ---: | ---: | ---: |
| JSON | 0.097 | 1.01 | 2.67 | 10.4 | 104 |
| JSONL | 0.097 | 1.01 | 2.67 | 10.4 | 104 |
| SQLite | 0.078 | 0.75 | 1.92 | 7.47 | 73.2 |
| Parquet | 0.015 | 0.15 | 0.39 | 1.51 | 15.1 |
| Vortex | 0.015 | 0.081 | 0.21 | 0.96 | 8.50 |
| Lance | 0.012 | 0.097 | 0.25 | 0.95 | 9.49 |
| LanceDB | 0.012 | 0.097 | 0.25 | 0.95 | 9.49 |

### Time for ten targets by scale

Median process CPU ms. IDs are sampled without replacement, then sorted and grouped for locality. The input is a list of known targets, not a text query. No results cached in Python between requests; the file or database stays open where supported.

| Format | 1k | 10k | M03 | 100k | 1M |
| --- | ---: | ---: | ---: | ---: | ---: |
| JSON | 2.35 | 22.5 | 62.5 | 234 | 544 |
| JSONL | 0.35 | 2.49 | 6.27 | 18.1 | 31.0 |
| SQLite | 0.16 | 0.20 | 0.21 | 0.22 | 0.24 |
| Parquet | 0.49 | 2.17 | 4.33 | 8.63 | 10.0 |
| Vortex | 0.59 | 0.73 | 0.65 | 1.30 | 2.86 |
| Lance | 0.51 | 0.63 | 0.98 | 1.49 | 1.92 |
| LanceDB | 1.62 | 1.97 | 1.95 | 3.38 | 3.57 |

### Full manual: 25,662 locators

Process CPU ms. The first three columns fetch 1, 10 or 100 targets with all fields converted to Python. The five-page filter returns 79 rows. Scan computes the sum of all range lengths, including nested rows, not unique text coverage. Build and append are single measurements.

| Format | 1 | 10 | 100 | 5 pages | Scan | Build | Append |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| JSON | 61.9 | 62.5 | 63.7 | 68.1 | 83.6 | 92.1 | 4.25 |
| JSONL | 3.19 | 6.27 | 7.17 | 157 | 174 | 230 | 9.01 |
| SQLite | 0.025 | 0.21 | 2.27 | 7.15 | 5.89 | 130 | 6.35 |
| Parquet | 1.45 | 4.33 | 5.17 | 3.24 | 0.78 | 33.1 | 2.49 |
| Vortex | 0.57 | 0.65 | 0.66 | 0.92 | 0.31 | 48.3 | 13.1 |
| Lance | 0.70 | 0.98 | 1.01 | 2.98 | 1.22 | 23.3 | 11.8 |
| LanceDB | 1.81 | 1.95 | 2.41 | 3.00 | 4.34 | 62.0 | 12.0 |

### One million locators

Same CPU ms; five-page filter returns 55 rows. The filter selects a single capture around the middle row; the scan covers every capture.

| Format | 1 | 10 | 100 | 5 pages | Scan | Build | Append |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| JSON | 57.8 | 544 | 2057 | 64.9 | 2929 | 3531 | 3.92 |
| JSONL | 3.24 | 31.0 | 156 | 159 | 6913 | 9180 | 9.02 |
| SQLite | 0.034 | 0.24 | 2.83 | 7.27 | 251 | 5348 | 6.48 |
| Parquet | 1.26 | 10.0 | 72.3 | 30.5 | 28.6 | 1170 | 2.61 |
| Vortex | 1.10 | 2.86 | 12.7 | 3.35 | 5.16 | 1250 | 9.52 |
| Lance | 0.79 | 1.92 | 8.06 | 34.5 | 18.4 | 787 | 4.19 |
| LanceDB | 2.03 | 3.57 | 11.6 | 35.8 | 109 | 832 | 14.8 |

**How addresses were found matters.** Dense IDs and known capture lengths let the harness map an ID to a position without a separate lookup table. This is favorable to columnar files. SQLite used a bound composite-key query per target, not a physical position. The JSON reader decoded each touched capture once per request; JSONL walked lines in order and decoded only requested records. The projection scan decoded all records for those two formats. No persistent JSON offset index. Parquet read the affected row groups once per batch. Vortex scanned sorted indices; Lance used `take`, LanceDB `take_offsets`. Stable citations must not be stored as offsets into these tables.

As a separate check, looking up **one** target at 1M by UUID and passage number as a predicate, without knowing its physical position, cost 0.09 ms in SQLite, 3.55 ms in Vortex, 25.10 ms in Parquet, 35.23 ms in Lance and 38.14 ms in LanceDB. SQLite used a range with equal bounds here rather than the direct equality used above. Parquet's predicate path also opened the dataset per query. Do not project the fast positional numbers onto filtered retrieval.

### Open, elapsed time and memory at 1M

Wall ms except the last two columns, which are process peak RSS in MiB through the first batch and through the separate build. Fresh reader, no forced OS cache eviction. Opening and first lookup exclude interpreter and import time; for JSON the actual file open is inside lookup. Warm values are medians. **Shared machine:** unrelated CPU load varied substantially, so the CPU tables above are more useful for comparing work than these elapsed times. Neither is a latency guarantee.

| Format | Open + first 10 | Warm 10 | Warm 100 | Scan | Build | RSS first | RSS build |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| JSON | 587 | 1675 | 2100 | 3136 | 4442 | 50.6 | 166 |
| JSONL | 26.4 | 31.5 | 160 | 7500 | 19689 | 20.7 | 167 |
| SQLite | 0.82 | 0.24 | 2.85 | 262 | 6675 | 21.3 | 153 |
| Parquet | 23.7 | 10.0 | 76.3 | 29.4 | 1242 | 102 | 407 |
| Vortex | 19.6 | 2.86 | 12.7 | 5.16 | 1336 | 164 | 434 |
| Lance | 9.95 | 1.94 | 8.36 | 18.4 | 921 | 157 | 455 |
| LanceDB | 9.28 | 3.60 | 16.0 | 137 | 1047 | 224 | 522 |

Builds start with all input tuples resident. Peak RSS includes the interpreter, native libraries, the input and conversion to Arrow when needed. These are not streaming writer minima. Reader and writer ran in separate processes.

### Changes, append and full readback

Append in the earlier tables adds one new 1,000-row capture. Each of the 35 format/size combinations passed a reopened, ordered, field-by-field comparison against the input after append (7,991,634 checked rows across runs). Sampled lookups, filter outputs and scan totals were also checked. The last column below includes Python row conversion and comparison after append; it is **not** the projected scan.

The first two columns are CPU ms for one experimental change to the derived section field of target 12,500 in the first capture on independent copies after append. The changed target was read back. This is a storage operation, not permission to change a stored quotation. Growth is the net difference in retained file lengths, **not** bytes written.

| Format | M03 change | 1M change | 1M growth (bytes) | 1M + 1k check (s) |
| --- | ---: | ---: | ---: | ---: |
| JSON | 108 | 118 | -3 | 3.70 |
| JSONL | 360 | 347 | -3 | 8.00 |
| SQLite | 2.95 | 16.9 | 0 | 3.31 |
| Parquet | 64.7 | 906 | 4 | 2.36 |
| Vortex | 57.2 | 629 | 64 | 2.41 |
| Lance | 46.1 | 57.6 | 3339 | 2.21 |
| LanceDB | 43.2 | 50.5 | 3339 | 1.75 |

JSON and JSONL rewrote one capture, Parquet and Vortex rewrote the original data file via a temporary file and rename, SQLite committed an update and Lance/LanceDB used versioned updates. Columnar rewrite included converting the section column through Python. Appends created another file for JSON, JSONL, Parquet and Vortex, committed a transaction for SQLite, or added a dataset version for Lance and LanceDB. No compaction, concurrency, crash tests or equalized fsync policy. A different sharding policy would change the results.

## Index controls

- **SQLite:** An integer reference to a capture table instead of repeating UUIDs reduced 1M from 73.17 to 34.61 MB. A secondary index on capture number and page brought it to 46.54 MB and reduced the five-page query from 5.82 to 0.25 ms CPU. Ten IDs including the UUID join took 0.25 ms. Building that extra index took 1.05 s CPU. On M03 the corresponding sizes were 1.92 → 0.88 → 1.16 MB and the filter went from 5.80 to 0.33 ms. The second schema passed its full row comparison at both sizes.
- **LanceDB:** On a separate 1,001,000-row copy after append, three scalar B-trees (UUID, passage number, page) increased the dataset from 9.50 to 17.29 MB. A single UUID + ID equality query went from 35.84 to 4.72 ms CPU and the five-page query from 35.91 to 3.02 ms. Medians of three, with the same predicates before and after. All three indexes reported full coverage. These are not BM25 or ANN indexes.

## Environment and repeatability

Linux aarch64, CPython 3.12.8, SQLite 3.47.1. One CPU affinity, nice +5, single-thread settings, private scratch and OS network isolation during measurement. Source mounted read-only. Independent wheel-only environments gave the following logical installed sizes, including dependencies, excluding Python, virtualenv binaries and models. Hardlinks can reduce physical cost; **do not sum** overlapping environments.

| Client | Version | Distributions | Installed MB |
| --- | --- | ---: | ---: |
| Python JSON, JSONL, SQLite | stdlib | 0 extra | 0 extra |
| PyArrow (Parquet) | 27.0.0 | 1 | 170.5 |
| vortex-data | 0.98.0 | 7 | 306.3 |
| pylance | 15.0.0 | 12 | 401.3 |
| lancedb | 0.42.1 | 16 | 429.1 |
| DuckDB (footprint only) | 2.0.1 | 1 | 64.0 |

- Compact JSON arrays of named records and JSONL per capture. SQLite `WITHOUT ROWID` primary key on UUID + passage number, default journal settings. Arrow strings for UUID and kind, nullable int32 otherwise. Parquet Zstandard, 8,192 rows per group. Vortex default writer and native scan into Arrow, typed int32 predicates. Lance and LanceDB defaults in separate datasets. No inference, downloads during evaluation or product dependency changes.
- Use Python random seed 14,423 + row count, sample ten for first read, then sample batches of 1, 10 and 100 in that order. Five batches each up to 100k, three at 1M. Three scans. Measure both monotonic elapsed and process CPU time. Build includes conversion from prepared tuples, not extraction. Output verification is outside lookup timings.
- First 1k Vortex predicate used an incompatible int64 literal. Only that reader was repeated with explicit int32 literals; later sizes used the corrected probe. The LanceDB scalar-index convenience call emitted a deprecation warning; use the current BTree configuration API for a future implementation.
- No tests of semantic ranking, language processing, embeddings, end-to-end application latency, multi-user access, other hardware or real heterogeneous million-row corpora. There is no measured universal switch point.
