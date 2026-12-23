# Passage search latency: source filtering and capture validation

2026-12-19 · Local experiment, not a product change. See the [pilot](2026-12-19-conversion-pilot.md) for the M03 input and wheel. SQLite 3.47.1. Timings are elapsed seconds for `Bundle.search` on an open bundle, not cold disk measurements, CLI timings or separate citation resolution.

## Reproduction and controls

On the existing 25,662-passage M03 bundle, search `1214C Arbeitsspeicher` with `passages=True, source_id='manual', limit=10`. Time the original wheel, then substitute each change in process and finally both. Discard all memoized values after each search. Compare entire returned `SearchResult` values, including order, citations and warnings, with the original on unchanged inputs.

| Variant | Run 1 | Run 2 |
| --- | ---: | ---: |
| Original | 10.1121 | 10.1310 |
| Source SQL only | 3.0535 | 3.0424 |
| Capture reuse only | 7.7786 | 7.6786 |
| Both | 0.7387 | 0.6955 |

- Replace only the `SOURCE_FILTER` rowid `IN` subquery with `AND EXISTS (SELECT 1 FROM passage_targets t WHERE t.rowid=p.rowid AND t.source_id=?)`. Keep FTS ranking, visibility, history and identifier rules. In isolation, `passage_hits` returned the same 251 rows in 0.0981 rather than 7.0659 seconds. This does not measure other SQLite versions or highly selective filters on broad matches.
- Inside `capture_limits`, reuse successful validation results per capture path for this search: common warnings and tables by passage ID. Keep table-specific checks per hit. Do not retain data across calls. This does not eliminate the earlier preferred-capture check. In a separate 0.7118 s run, preference checking took 0.2710 s (including 0.2583 s structured validation), passage matching 0.1021 s and a second structured validation 0.2476 s. The proposed 100 ms warm API goal remains unmet.

## Additional comparisons

Single observations, original → combined, same limit. All 14 paired search cases returned equal results. This is equivalence to current behaviour, not a relevance benchmark.

| M03 query | Seconds | Result |
| --- | --- | --- |
| Arbeitsspeicher | 5.3774 → 0.5853 | 10 hits |
| 1214C | 6.0515 → 0.6841 | 10 hits |
| beitsspei | 11.2846 → 0.5928 | 10 hits |
| ZZZ999XYZ | 1.9494 → 0.7162 | no hits, one warning |

On the smaller two-edition LiteParse excerpts the original query returned nine hits with history enabled and six and three respectively when scoped by capture. Both variants agreed. The experiment did not change the capture-ID SQL filter.

For synthetic scaling, ingest one text capture per source with blank-line-separated, numbered paragraphs. Start the first 20 per source with the query terms, the others with `Normalbetrieb`. Check the actual indexed count. Query by source. At 100,000 passages use two equal sources, both matching. These short paragraphs are not equivalent to manual pages.

| Passages | Original | Combined |
| ---: | ---: | ---: |
| 100 | 0.0202 | 0.0051 |
| 1,000 | 0.1377 | 0.0149 |
| 10,000 | 1.3551 | 0.1223 |
| 100,000 · first source | 16.4856 | 0.8303 |
| 100,000 · second source | 10.4785 | 0.8202 |
| 100,000 · absent source | 0.6934 | 0.5861 |

Fixed order and small samples do not establish percentiles. Before shipping, check mixed visibility, broken preferences, changing files and differing table warnings within a capture. Investigate sharing validation across preference checks and hit preparation without bypassing integrity checks. No change to ranking, product files or indexes of the original bundles was needed.
