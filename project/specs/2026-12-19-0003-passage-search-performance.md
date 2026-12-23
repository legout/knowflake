# 0003 · Reduce passage search latency without changing evidence

**R1 · Approved by the owner on 2026-12-19.** The owner accepted this specification including the measurement gate before Plan 0002. See the [implementation plan](../plans/2026-12-19-0003-passage-search-performance.md). Execution and merge authorisation are separate.

## Outcome

A reader searching a large manual by source gets the same passages, in the same order, with the same evidence and limitations, without repeatedly validating a large capture for each result. The [profile](../research/2026-12-19-retrieval-profile.md) measured about 10.1 seconds for ten results and 0.7 seconds with two experimental changes. These observations are neither a latency guarantee nor evidence that the answers are relevant.

## Contract

1. **Filter before returning results.** Improve source-scoped passage search across regular matches, identifier and plain-word combinations, existence probes and partial-word fallback. The correlated source lookup in the profile is a candidate. Do not remove the filter, apply it after the result limit or change ranking. Preserve visibility, preferred edition, explicit capture, history and missing-file handling under [Spec 0001](2026-12-16-0001-document-ingest.md).
2. **Reuse validation within one search.** For an unchanged capture, reuse the successful structural check across preference validation and hit or miss preparation. Compute common warnings once per relevant capture, never once for all editions. Keep passage-specific table checks and their warnings separate. Do not skip validation of a preferred capture just because it has no matches. A broken preference still fails where required.
3. **Keep reads independent.** No reusable state beyond the current search. A subsequent call on the same bundle must observe a promotion or damaged record. Do not use validation of one revision to bless changed bytes. Preserve existing failures and warnings; no new snapshot or concurrent-write guarantees.
4. **Preserve public behaviour.** No new flags, API parameters, persistent cache, index rebuild requirement, format changes, dependencies or changes to ingestion, resolution, relevance policy or the converter. Existing indexes remain usable.

## Independent acceptance

Compare the baseline and candidate on identical inputs. Use independent expected citations, ordering, visibility and warnings for synthetic cases, not just agreement with the baseline. Compare complete Python search results and representative CLI JSON and exit status.

| Case | Expected observation |
| --- | --- |
| Source isolation | Two sources share identifiers and common words. Give the excluded source enough stronger matches to fill the limit. The requested source still supplies its own results. A missing source returns none. Exercise a partial word found exactly only outside the selected source. |
| Editions and access | Search before and after promotion, with history and by capture. Current results follow the preference; historical citations retain their targets. Hidden and removed material does not leak through the faster path. |
| Warnings | In one capture, include a reliable table, an uncertain table and ordinary text. Only the affected hit carries its table limitation. A scoped miss retains coverage warnings. |
| Integrity | After a successful call, damage a preferred record in a disposable copy. Repeat on the same bundle, including a query with no matches. Preserve the existing failure rather than serving cached results. |
| Work avoided | Trace a ten-hit query against one unchanged preferred capture. Show one successful structural validation for that capture across preference and hit processing. A second query validates afresh. Collect traces separately from timings. |

## Performance gate

Use installed baseline and candidate wheels on the same host, Python and SQLite versions, outside the checkout. Use the same already indexed, unchanged bundle. Time only the public Python search with ten requested hits; record first calls separately, then alternate baseline and candidate for five paired warm runs and report raw times and medians. No profiling during timings.

- Required portable case: reproduce the profile's 100,000 short passages across two equal sources, 20 matching paragraphs per source. Search each source for `1214C Arbeitsspeicher`. Require **at least 5× lower median latency** for each source and identical results. Report the absent-source case separately. Keep wall-clock thresholds out of unit tests.
- Where authorised and available, repeat on the local 25,662-passage M03 bundle with source `manual`. Report warm API and fresh-process CLI times separately. Do not redistribute the manual or require a download. Report missing evidence explicitly.
- Record small-bundle, unscoped, identifier, partial-word and no-hit comparisons to expose regressions. Investigate repeatable slowdowns before acceptance. The earlier 100 ms warm API aspiration is not a release gate.

Independent verification must report correctness and speed separately. A performance gain cannot compensate for a wrong citation or a missing warning.

Planning contract v1 (installed revision unknown). [Existing vocabulary](../../CONTEXT.md) applies. No new domain concept or ADR: query shape and request-local reuse are reversible implementation choices. Plan 0002 remains separate.
